"""Полная смена, обучение и восстановление реальных дочерних процессов."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic,sleep
import unittest
from unittest.mock import patch

from src.greenhouse.common.protocol import *
from src.greenhouse.common.assembly import open_assembly
from src.greenhouse.secure.crop import CropMission
from src.greenhouse.secure.equipment import SecureSimulator
from src.greenhouse.secure.runtime import ResilientClient
from src.greenhouse.ui.mission_session import MissionSession
from test_game import ask,FakeClient


class HungSimulator(SecureSimulator):
    def handle(self,event):
        if event.operation==SNAPSHOT_REQUEST:
            while True:sleep(.05)
        super().handle(event)


class CropTests(unittest.TestCase):
    def advance(self,crop,tick,soil=35,temp=24):
        return crop.advance(tick,{'soil_pct':soil,'temp_c':temp,'fan_on':False},[])

    def test_healthy_full_shift_has_harvest_and_maximum_score(self):
        crop=CropMission()
        for tick in range(1,25):self.advance(crop,tick)
        result=crop.snapshot()
        self.assertEqual((result['status'],result['growth'],result['health'],result['yield_units'],result['score']),('won',100,100,12,1000))
        self.assertEqual(result['stage'],'ripe');self.assertEqual(len(result['history']),24)

    def test_extreme_dry_heat_and_wet_cause_early_loss(self):
        for soil,temp in ((0,24),(35,40),(95,24)):
            with self.subTest(soil=soil,temp=temp):
                crop=CropMission()
                for tick in range(1,25):self.advance(crop,tick,soil,temp)
                self.assertEqual(crop.state['status'],'lost');self.assertEqual(crop.state['reason'],'plants_lost')
                self.assertLess(crop.state['turns'],24);self.assertEqual(crop.snapshot()['stage'],'withered')

    def test_mild_stress_can_leave_crop_unripe(self):
        crop=CropMission()
        for tick in range(1,25):self.advance(crop,tick,19 if tick%2 else 35)
        self.assertEqual(crop.state['reason'],'not_mature');self.assertEqual(crop.state['yield_units'],0)

    def test_repeat_tick_and_terminal_state_do_not_change_crop(self):
        crop=CropMission();self.advance(crop,1)
        before=crop.snapshot();self.assertFalse(self.advance(crop,1,0,45));self.assertEqual(before,crop.snapshot())
        for tick in range(2,25):self.advance(crop,tick)
        before=crop.snapshot();self.assertFalse(self.advance(crop,25,0,45));self.assertEqual(before,crop.snapshot())

    def test_restore_progress_and_reject_invalid_state(self):
        crop=CropMission();self.advance(crop,1)
        restored=CropMission.restore(crop.snapshot());self.assertEqual(restored.snapshot(),crop.snapshot())
        invalid=crop.snapshot();invalid['turns']=99
        self.assertEqual(CropMission.restore(invalid).state['turns'],0)
        self.assertEqual(CropMission.restore(None).state['growth'],0)

    def test_visual_stages_and_health_recovery(self):
        crop=CropMission();self.advance(crop,1,19);self.assertEqual(crop.state['health'],95)
        self.advance(crop,2);self.assertEqual(crop.state['health'],97)
        for tick in range(3,15):self.advance(crop,tick)
        self.assertEqual(crop.snapshot()['stage'],'flowering')


class MissionProcessTests(unittest.TestCase):
    def test_complete_real_shift_restore_and_reset(self):
        with TemporaryDirectory() as folder:
            with open_assembly('secure',data_dir=folder) as client:
                ask(client,WORKSPACE_START,SCENARIO_STATUS,reset_workspace=True)
                for turn in range(24):
                    state=ask(client,SNAPSHOT_REQUEST,STATE_SNAPSHOT)
                    if state['water_l']<4:ask(client,TANK_REFILL,PRODUCT_REPLY)
                    reply=ask(client,CYCLE_START,PRODUCT_REPLY,name='Рассада',live_tick=True)
                    self.assertTrue(reply['accepted'],reply)
                end=ask(client,SNAPSHOT_REQUEST,STATE_SNAPSHOT)
                self.assertEqual((end['crop']['status'],end['crop']['turns']),('won',24))
                self.assertGreater(end['crop']['yield_units'],0)
                denied=ask(client,CYCLE_START,PRODUCT_REPLY,name='Рассада',live_tick=True)
                self.assertEqual(denied['reason'],'mission_finished')
                self.assertEqual(ask(client,TANK_REFILL,PRODUCT_REPLY)['reason'],'mission_finished')
                after=ask(client,SNAPSHOT_REQUEST,STATE_SNAPSHOT)
                self.assertEqual((end['dose_count'],end['crop']),(after['dose_count'],after['crop']))
                ask(client,SCENARIO_START,SCENARIO_STATUS,scenario='water')
                ask(client,WORKSPACE_START,SCENARIO_STATUS)
                self.assertEqual(ask(client,SNAPSHOT_REQUEST,STATE_SNAPSHOT)['crop'],end['crop'])
            with open_assembly('secure',data_dir=folder) as client:
                self.assertEqual(ask(client,SNAPSHOT_REQUEST,STATE_SNAPSHOT)['crop'],end['crop'])
                ask(client,WORKSPACE_START,SCENARIO_STATUS,reset_workspace=True)
                fresh=ask(client,SNAPSHOT_REQUEST,STATE_SNAPSHOT)['crop']
                self.assertEqual(fresh['turns'],0);self.assertNotEqual(fresh['mission_id'],end['crop']['mission_id'])

    def test_old_world_save_migrates_without_losing_water(self):
        from src.greenhouse.secure.storage import JsonStore
        with TemporaryDirectory() as folder:
            with open_assembly('secure',data_dir=folder) as client:
                ask(client,CYCLE_START,PRODUCT_REPLY,name='Рассада')
            store=JsonStore(Path(folder)/'world.json');saved=store.load({});saved['snapshot'].pop('crop');store.save(saved)
            with open_assembly('secure',data_dir=folder) as client:
                state=ask(client,SNAPSHOT_REQUEST,STATE_SNAPSHOT)
                self.assertEqual(state['water_l'],3);self.assertEqual(state['crop']['turns'],0)


class TutorialTests(unittest.TestCase):
    def test_first_run_skip_and_reopen_persist_without_resetting_game(self):
        with TemporaryDirectory() as folder:
            client=FakeClient();session=MissionSession(client,'secure',data_dir=folder)
            self.assertTrue(session.tutorial_visible);session.finish_tutorial()
            loaded=MissionSession(FakeClient(),'secure',data_dir=folder)
            self.assertFalse(loaded.tutorial_visible);self.assertTrue(loaded.tutorial_completed)
            loaded.pending.clear();before=len(loaded.client.calls);loaded.start_tutorial()
            self.assertTrue(loaded.tutorial_visible);self.assertEqual(len(loaded.client.calls),before)

    def test_manual_care_advances_time_and_finished_mission_disables_care(self):
        session=MissionSession(FakeClient(),'secure');session.pending.clear();session.view.snapshot={'tick':0,'dose_l':2,'crop':CropMission().snapshot()}
        session.care(IRRIGATION_REQUEST)
        self.assertTrue(session.client.calls[-1][1]['live_tick'])
        session.pending.clear();session.view.snapshot['crop']['status']='won'
        before=len(session.client.calls);session.care(IRRIGATION_REQUEST)
        self.assertEqual(len(session.client.calls),before)

    def test_tutorial_waits_for_confirmed_snapshot(self):
        session=MissionSession(FakeClient(),'secure');session.tutorial_visible=True
        before=len(session.client.calls);session.tutorial_action()
        self.assertEqual(session.tutorial_step,0);self.assertEqual(len(session.client.calls),before)


class RecoveryTests(unittest.TestCase):
    def test_crashed_worker_restores_confirmed_crop_water_and_archive(self):
        with TemporaryDirectory() as folder:
            with ResilientClient(data_dir=folder) as client:
                ask(client,WORKSPACE_START,SCENARIO_STATUS,reset_workspace=True)
                ask(client,CYCLE_START,PRODUCT_REPLY,name='Рассада',live_tick=True)
                before=ask(client,SNAPSHOT_REQUEST,STATE_SNAPSHOT);old_session=client.session_id
                worker=next(p for p in client.components if p.__class__.__name__=='CycleCoordinator')
                worker.terminate();worker.join(2);client.last_check=0;client.receive()
                self.assertEqual(client.runtime_generation,1);self.assertNotEqual(old_session,client.session_id)
                restored=ask(client,SNAPSHOT_REQUEST,STATE_SNAPSHOT)
                self.assertEqual((restored['water_l'],restored['dose_count'],restored['crop']),(before['water_l'],before['dose_count'],before['crop']))
                self.assertEqual(len(ask(client,ARCHIVE_LIST,ARCHIVE_REPLY)['passports']),1)

    def test_unanswered_mutation_is_not_replayed_after_timeout(self):
        with TemporaryDirectory() as folder:
            with ResilientClient(data_dir=folder) as client:
                client.send(CYCLE_START,name='Рассада',live_tick=True)
                # Не читаем UI-ответ: исход команды для родителя остаётся неизвестным.
                deadline=monotonic()+10
                while monotonic()<deadline:
                    path=Path(folder)/'world.json'
                    if path.exists():
                        from src.greenhouse.secure.storage import JsonStore
                        if JsonStore(path).load({}).get('snapshot',{}).get('dose_count')==1:break
                    sleep(.02)
                else:self.fail('physical dose not committed')
                for row in client.pending.values():row['started']-=13
                client.last_check=0;client.receive()
                state=ask(client,SNAPSHOT_REQUEST,STATE_SNAPSHOT)
                self.assertEqual((state['water_l'],state['dose_count'],state['crop']['turns']),(3,1,1))
                self.assertEqual(client.runtime_generation,1)

    def test_hung_worker_is_terminated_and_services_answer_again(self):
        with TemporaryDirectory() as folder:
            with patch('src.greenhouse.secure.assembly.SecureSimulator',HungSimulator):
                client=ResilientClient(data_dir=folder,request_timeout=.3);client.__enter__()
            try:
                worker=next(p for p in client.components if isinstance(p,HungSimulator))
                client.send(SNAPSHOT_REQUEST);sleep(.5)
                started=monotonic();client.last_check=0;client.receive()
                self.assertFalse(worker.is_alive());self.assertLess(monotonic()-started,8)
                self.assertEqual(client.runtime_generation,1)
                self.assertEqual(ask(client,SNAPSHOT_REQUEST,STATE_SNAPSHOT)['water_l'],5)
            finally:client.__exit__(None,None,None)

    def test_restart_storm_stops_and_manual_restore_resumes(self):
        client=ResilientClient();client.failed_session='old'
        client.restarts.extend([monotonic()]*3)
        self.assertFalse(client.recover());self.assertEqual(client.runtime_status,'failed')
        with patch.object(client,'_start',side_effect=lambda:setattr(client,'runtime_status','ready')):
            self.assertTrue(client.recover(manual=True));self.assertEqual(len(client.restarts),1)


if __name__=='__main__':unittest.main()
