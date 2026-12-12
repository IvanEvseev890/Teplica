"""Ручная игра изменяет физический мир, не включает автоматику и даёт урожай."""
from copy import deepcopy
from tempfile import TemporaryDirectory
from time import monotonic
import unittest
import pygame
from test_game import ask,FakeClient,BASE
from src.greenhouse.common.assembly import open_assembly
from src.greenhouse.common.protocol import *
from src.greenhouse.common.world import World
from src.greenhouse.secure.crop import CropMission
from src.greenhouse.ui.manual_session import ManualSession
from src.greenhouse.ui.pygame_app import _click,_key,buttons


def action(client,name,**extra):return ask(client,GAME_ACTION,PRODUCT_REPLY,action=name,**extra)


class ManualProcessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.context=open_assembly('secure');cls.client=cls.context.__enter__()
    @classmethod
    def tearDownClass(cls):cls.context.__exit__(None,None,None)
    def setUp(self):
        self.client.new_session();ask(self.client,WORKSPACE_START,SCENARIO_STATUS,reset_workspace=True)
    def state(self):return ask(self.client,SNAPSHOT_REQUEST,STATE_SNAPSHOT)

    def test_wait_never_waters_or_switches_fan(self):
        self.assertTrue(action(self.client,'wait')['accepted'])
        state=self.state();self.assertEqual((state['water_l'],state['soil_pct'],state['dose_count'],state['fan_on']),(5,22,0,False))
        self.assertAlmostEqual(state['temp_c'],24.6);self.assertEqual(state['crop']['turns'],1)

    def test_manual_water_never_starts_automatic_climate(self):
        ask(self.client,TANK_REFILL,PRODUCT_REPLY)
        for index in range(7):action(self.client,'water' if index in (0,5) else 'wait')
        before=self.state();self.assertGreaterEqual(before['temp_c'],28)
        action(self.client,'water');after=self.state()
        self.assertFalse(after['fan_on']);self.assertEqual(after['dose_count'],before['dose_count']+1)

    def test_fan_switch_is_free_and_changes_next_interval(self):
        before=self.state();action(self.client,'fan_on');on=self.state()
        self.assertTrue(on['fan_on']);self.assertEqual((on['tick'],on['crop'],on['water_l']),(before['tick'],before['crop'],before['water_l']))
        action(self.client,'wait');cooled=self.state();self.assertAlmostEqual(cooled['temp_c'],23.6)
        action(self.client,'fan_off');action(self.client,'wait');warm=self.state()
        self.assertAlmostEqual(warm['temp_c'],24.2);self.assertFalse(warm['fan_on'])

    def test_overwatering_can_damage_crop(self):
        for _ in range(5):
            ask(self.client,TANK_REFILL,PRODUCT_REPLY);action(self.client,'water')
        state=self.state();self.assertEqual(state['soil_pct'],74)
        self.assertIn('wet',state['crop']['stress']);self.assertLess(state['crop']['health'],100)

    def test_reserve_refusal_uses_turn_but_keeps_reserve(self):
        action(self.client,'water');action(self.client,'water');denied=action(self.client,'water');state=self.state()
        self.assertEqual(denied['reason'],'reserve');self.assertEqual((state['water_l'],state['dose_count'],state['crop']['turns']),(1,2,3))

    def test_replay_and_conflicting_action_have_no_extra_effect(self):
        first=action(self.client,'water',request_id='manual-fixed');before=self.state()
        self.assertEqual(action(self.client,'water',request_id='manual-fixed'),first)
        self.assertEqual(action(self.client,'wait',request_id='manual-fixed')['reason'],'request_id_reused')
        after=self.state();self.assertEqual((after['crop'],after['water_l'],after['dose_count']),(before['crop'],before['water_l'],before['dose_count']))

    def test_invalid_action_and_forbidden_direct_route_have_no_effect(self):
        before=self.state()
        self.assertEqual(action(self.client,'unknown')['reason'],'invalid_action')
        self.assertEqual(ask(self.client,CARE_MANUAL,DIAGNOSTIC,action='water')['reason'],'route_denied')
        after=self.state();self.assertEqual((after['tick'],after['crop'],after['water_l']),(before['tick'],before['crop'],before['water_l']))

    def test_complete_manual_shift_and_stop_at_end(self):
        for _ in range(24):
            state=self.state()
            if state['temp_c']>=28 and not state['fan_on']:action(self.client,'fan_on')
            elif state['temp_c']<=25 and state['fan_on']:action(self.client,'fan_off')
            if state['water_l']<4:ask(self.client,TANK_REFILL,PRODUCT_REPLY)
            reply=action(self.client,'water' if state['soil_pct']<30 else 'wait')
            self.assertTrue(reply['accepted'],reply)
        end=self.state();self.assertEqual((end['crop']['status'],end['crop']['yield_units'],end['crop']['score']),('won',12,1000))
        for command in ('wait','water','fan_on','fan_off'):
            self.assertEqual(action(self.client,command)['reason'],'mission_finished')
        self.assertEqual(self.state()['crop'],end['crop'])
        self.assertEqual(ask(self.client,ARCHIVE_LIST,ARCHIVE_REPLY)['passports'],[])


class ManualPersistenceTests(unittest.TestCase):
    def test_manual_state_survives_restart_and_practice(self):
        with TemporaryDirectory() as folder:
            with open_assembly('secure',data_dir=folder) as client:
                action(client,'water');action(client,'fan_on');action(client,'wait')
                before=ask(client,SNAPSHOT_REQUEST,STATE_SNAPSHOT)
                client.new_session();ask(client,SCENARIO_START,SCENARIO_STATUS,scenario='heat')
                client.new_session();ask(client,WORKSPACE_START,SCENARIO_STATUS)
                self.assertEqual(ask(client,SNAPSHOT_REQUEST,STATE_SNAPSHOT)['crop'],before['crop'])
            with open_assembly('secure',data_dir=folder) as client:
                after=ask(client,SNAPSHOT_REQUEST,STATE_SNAPSHOT)
                for key in ('crop','fan_on','water_l','soil_pct','temp_c','tick'):self.assertEqual(after[key],before[key],key)


class ManualInterfaceTests(unittest.TestCase):
    def ready(self):
        client=FakeClient();session=ManualSession(client,'secure');session.pending.clear();session.request_records.clear()
        world=World(BASE,{'water_l':5,'soil_pct':24,'temp_c':24,'fan_on':False},auto_water=True)
        session.view.snapshot={**world.snapshot(),'crop':CropMission().snapshot()}
        session.selected_profile=None
        return client,session

    def test_ui_buttons_send_real_game_actions_and_disable_pending(self):
        client,session=self.ready();_click(session,(900,480),monotonic())
        self.assertEqual((client.calls[-1][0],client.calls[-1][1]['action']),(GAME_ACTION,'wait'))
        count=len(client.calls);_click(session,(900,530),monotonic())
        self.assertEqual(len(client.calls),count);self.assertTrue(session.waiting)

    def test_manual_command_stops_auto_and_works_without_profiles(self):
        client,session=self.ready();session.workspace_auto=True;session.care(IRRIGATION_REQUEST)
        self.assertFalse(session.workspace_auto);self.assertEqual(client.calls[-1][1]['action'],'water')
        self.assertIsNone(session.selected_profile)

    def test_real_mouse_and_keyboard_control_each_equipment(self):
        client,session=self.ready()
        for point,expected in (((900,530),'water'),((900,575),'fan_on')):
            session.pending.clear();_click(session,point,monotonic());self.assertEqual(client.calls[-1][1]['action'],expected)
        session.pending.clear();session.view.snapshot['fan_on']=True
        _key(session,pygame.K_v,monotonic());self.assertEqual(client.calls[-1][1]['action'],'fan_off')
        session.pending.clear();_key(session,pygame.K_F3,monotonic());self.assertEqual(client.calls[-1][1]['action'],'wait')
        session.pending.clear();_click(session,(1100,530),monotonic());self.assertEqual(client.calls[-1][0],TANK_REFILL)
        main_actions=[button.action for button in buttons(session)]
        self.assertNotIn(CYCLE_START,main_actions)


if __name__=='__main__':unittest.main()
