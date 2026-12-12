"""Проверки действий игрока, зачёта и изоляции урожая от учебного стенда."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
import unittest

from test_game import ask,FakeClient
from src.greenhouse.common.assembly import open_assembly
from src.greenhouse.common.protocol import *
from src.greenhouse.ui.practice_session import PracticeSession
from src.greenhouse.secure.storage import JsonStore

SOLUTIONS={
    'water':[('water',False),('watering_not_needed',False)],
    'heat':[('watering_not_needed',True)]*4+[('watering_not_needed',False)],
    'reserve':[('reserve',True)],'sensor':[('stale',True),('stale',True),('water',True)],
    'manual_stale':[('stale',False)],'repeat_sample':[('water',False),('sample_already_used',False)]}


def drain(session):
    deadline=monotonic()+10
    while monotonic()<deadline:
        event=session.client.receive(.02)
        if event is not None:session.receive(event,monotonic())
        if not session.pending and session.view.snapshot is not None:return
    raise TimeoutError(session.pending)


def answer(session,water,fan):
    session.choose('water',water);session.choose('fan',fan);session.apply_decision();drain(session)


class PracticeProcessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.context=open_assembly('secure');cls.client=cls.context.__enter__()
    @classmethod
    def tearDownClass(cls):cls.context.__exit__(None,None,None)
    def setUp(self):
        self.client.new_session();ask(self.client,WORKSPACE_START,SCENARIO_STATUS,reset_workspace=True)
        self.session=PracticeSession(self.client,'secure');drain(self.session)

    def test_click_or_autoplay_without_choices_cannot_complete_task(self):
        session=self.session;session.select_scene('reserve');drain(session)
        for _ in range(5):
            session.step(manual=True);session.apply_decision();session.toggle_pause(monotonic());session.advance(monotonic()+60)
        self.assertEqual(session.status['tick'],0);self.assertIsNone(session.verdict)
        session.choose('water','reserve');session.apply_decision()
        self.assertEqual(session.status['tick'],0);self.assertFalse(session.can_step())

    def test_wrong_decision_fails_even_when_controller_passes(self):
        session=self.session;session.select_scene('reserve');drain(session)
        answer(session,'water',True)
        self.assertTrue(session.verdict['system_passed']);self.assertFalse(session.verdict['passed'])
        self.assertNotIn('reserve',session.passed_trials);self.assertEqual(session.view.snapshot['water_l'],2)
        self.assertEqual(session.practice_feedback['actual']['water'],'reserve')

    def test_correct_water_but_wrong_climate_fails(self):
        session=self.session;session.select_scene('reserve');drain(session)
        answer(session,'reserve',False)
        self.assertFalse(session.verdict['passed']);self.assertTrue(session.verdict['system_passed'])
        self.assertTrue(session.view.snapshot['fan_on'])

    def test_wrong_refusal_reason_does_not_get_credit(self):
        session=self.session;session.select_scene('manual_stale');drain(session)
        answer(session,'reserve',False)
        self.assertFalse(session.verdict['passed']);self.assertEqual(session.practice_feedback['actual']['water'],'stale')

    def test_all_six_tasks_require_correct_decisions_each_turn(self):
        session=self.session
        for scenario,answers in SOLUTIONS.items():
            with self.subTest(scenario=scenario):
                session.select_scene(scenario);drain(session)
                for index,(water,fan) in enumerate(answers):
                    answer(session,water,fan)
                    self.assertTrue(session.practice_feedback['correct'])
                    before=session.status['tick'];session.apply_decision()
                    self.assertEqual(session.status['tick'],before)
                    if index<len(answers)-1:session.acknowledge()
                self.assertTrue(session.verdict['passed']);self.assertIn(scenario,session.passed_trials)
        self.assertEqual(len(session.passed_trials),6)

    def test_preview_accounts_for_frozen_probe_and_next_interval(self):
        session=self.session;session.select_scene('sensor');drain(session)
        preview=session.preview();self.assertEqual((preview['sample_age'],preview['soil_enabled']),(3,False))
        answer(session,'stale',True);session.acknowledge()
        preview=session.preview();self.assertEqual((preview['sample_age'],preview['temp_c']),(4,28))
        answer(session,'stale',True);session.acknowledge()
        preview=session.preview();self.assertEqual((preview['sample_age'],preview['soil_enabled']),(0,True))

    def test_every_round_trip_preserves_exact_crop_water_and_time_without_disk(self):
        session=self.session
        initial=deepcopy(session.mission)
        session.select_scene('water');drain(session);session.select_scene(None);drain(session)
        self.assertEqual(session.mission,initial)
        for _ in range(3):session.care(CYCLE_START);drain(session)
        keys=('crop','water_l','soil_pct','temp_c','tick','revision','dose_count','measurements')
        before={key:deepcopy(session.view.snapshot[key]) for key in keys}
        for scenario in SOLUTIONS:
            session.select_scene(scenario);drain(session)
            water,fan=SOLUTIONS[scenario][0];answer(session,water,fan)
            session.select_scene(None);drain(session)
            self.assertEqual({key:session.view.snapshot[key] for key in keys},before,scenario)

    def test_new_crop_preserves_practice_credit(self):
        session=self.session;session.select_scene('reserve');drain(session);answer(session,'reserve',True)
        session.select_scene(None);drain(session);mission_id=session.mission['mission_id']
        session.new_shift();drain(session)
        self.assertIn('reserve',session.passed_trials);self.assertNotEqual(session.mission['mission_id'],mission_id)


class PracticePersistenceTests(unittest.TestCase):
    def test_legacy_automatic_pass_is_not_player_credit_but_new_credit_restores(self):
        with TemporaryDirectory() as folder:
            legacy={'scenario':'water','passed':True,'mismatches':[],
                'facts':[{'water_l':5,'soil_pct':24},{'water_l':3,'soil_pct':36,'dose_count':1}]}
            store=JsonStore(Path(folder)/'player.json');store.save({'passed_trials':{'water':legacy},'tutorial_completed':True})
            session=PracticeSession(FakeClient(),'secure',data_dir=folder)
            self.assertFalse(session.passed_trials)
            legacy.update(practice_version=1,practice_answers=[{'correct':True}])
            session.passed_trials={'water':legacy};session.save_player()
            loaded=PracticeSession(FakeClient(),'secure',data_dir=folder)
            self.assertIn('water',loaded.passed_trials);self.assertTrue(loaded.tutorial_completed)

    def test_quitting_inside_practice_restores_the_original_garden(self):
        with TemporaryDirectory() as folder:
            with open_assembly('secure',data_dir=folder) as client:
                ask(client,CYCLE_START,PRODUCT_REPLY,name='Рассада',live_tick=True)
                before=ask(client,SNAPSHOT_REQUEST,STATE_SNAPSHOT)
                client.new_session();ask(client,SCENARIO_START,SCENARIO_STATUS,scenario='sensor')
                ask(client,SCENARIO_STEP,SCENARIO_STATUS,tick=1)
            with open_assembly('secure',data_dir=folder) as client:
                after=ask(client,SNAPSHOT_REQUEST,STATE_SNAPSHOT)
                for key in ('crop','water_l','soil_pct','temp_c','tick','revision','dose_count','measurements'):
                    self.assertEqual(after[key],before[key],key)


if __name__=='__main__':unittest.main()
