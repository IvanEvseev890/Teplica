"""Пользовательские операции, сохранения и восстановление после перезапуска."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
import unittest
import subprocess
import sys
from unittest.mock import patch

from src.system.event_types import Event
from src.greenhouse.common.assembly import open_assembly
from src.greenhouse.common.protocol import *
from src.greenhouse.common.profiles import ProfileBook
from src.greenhouse.common.world import World
from src.greenhouse.scenarios.fixtures import load_shift
from src.greenhouse.secure.storage import JsonStore
from src.greenhouse.ui.game_session import GameSession
from src.greenhouse.secure.app_lock import application_lock

BASE = load_shift()[0]


def ask(client, operation, answer, **parameters):
    req = client.send(operation, **parameters)
    deadline = monotonic()+10
    while monotonic()<deadline:
        event = client.receive(max(0,deadline-monotonic()))
        if event is not None and (event.parameters.get('session_id'),event.parameters.get('request_id'),event.operation)==(client.session_id,req,answer):
            return event.parameters
    raise TimeoutError(operation)


class StorageTests(unittest.TestCase):
    def test_second_instance_cannot_write_same_save_directory(self):
        with TemporaryDirectory() as folder:
            code="from src.greenhouse.secure.app_lock import application_lock, AlreadyRunning\nimport sys\ntry:\n with application_lock(sys.argv[1]): pass\nexcept AlreadyRunning: sys.exit(2)"
            with application_lock(folder):
                result=subprocess.run([sys.executable,'-c',code,folder],capture_output=True,timeout=10)
                self.assertEqual(result.returncode,2,result.stderr)
            result=subprocess.run([sys.executable,'-c',code,folder],capture_output=True,timeout=10)
            self.assertEqual(result.returncode,0,result.stderr)
    def test_atomic_save_and_corrupt_recovery_backup(self):
        with TemporaryDirectory() as folder:
            path=Path(folder)/'save.json'; store=JsonStore(path)
            self.assertTrue(store.save({'value':42}))
            self.assertEqual(store.load({})['value'],42)
            path.write_text('{bad json',encoding='utf-8')
            self.assertEqual(store.load({'safe':True}),{'safe':True})
            self.assertEqual(store.warning,'save_recovered')
            self.assertEqual(len(list(Path(folder).glob('*.bak'))),1)

    def test_failed_replace_preserves_previous_save(self):
        with TemporaryDirectory() as folder:
            path=Path(folder)/'save.json'; store=JsonStore(path);store.save({'value':1})
            before=path.read_bytes()
            with patch('src.greenhouse.secure.storage.os.replace',side_effect=PermissionError):
                self.assertFalse(store.save({'value':2}))
            self.assertEqual(path.read_bytes(),before)
            self.assertEqual(store.warning,'storage_unavailable')


class ProductGameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.assembly=open_assembly('secure');cls.client=cls.assembly.__enter__()
    @classmethod
    def tearDownClass(cls):cls.assembly.__exit__(None,None,None)
    def setUp(self):
        self.client.new_session();ask(self.client,WORKSPACE_START,SCENARIO_STATUS,reset_workspace=True)

    def test_delete_one_passport_repeat_and_keep_other(self):
        first=ask(self.client,CYCLE_START,PRODUCT_REPLY,name='Рассада')
        second=ask(self.client,CYCLE_START,PRODUCT_REPLY,name='Рассада')
        before=ask(self.client,ARCHIVE_LIST,ARCHIVE_REPLY)['passports']
        params={'passport_session_id':first['passport']['session_id'],'cycle_id':first['cycle_id'],'request_id':'delete-fixed'}
        deletion=ask(self.client,ARCHIVE_DELETE,ARCHIVE_REPLY,**params)
        self.assertTrue(deletion['accepted'])
        self.assertEqual(len(deletion['passports']),len(before)-1)
        self.assertTrue(any(p['cycle_id']==second['cycle_id'] for p in deletion['passports']))
        replay=ask(self.client,ARCHIVE_DELETE,ARCHIVE_REPLY,**params)
        self.assertTrue(replay['accepted']);self.assertEqual(replay['passports'],deletion['passports'])
        passport=first['passport']
        self.client._monitor_queue.put(Event(CONTROLLER,ARCHIVE,ARCHIVE_PUT,{
            'session_id':passport['session_id'],'request_id':passport['cycle_id'],'cycle_id':passport['cycle_id'],
            'tick':passport['finished_tick'],'passport':passport}))
        remaining=ask(self.client,ARCHIVE_LIST,ARCHIVE_REPLY)['passports']
        self.assertFalse(any(p['cycle_id']==passport['cycle_id'] for p in remaining))
        missing=ask(self.client,ARCHIVE_DELETE,ARCHIVE_REPLY,passport_session_id='wrong',cycle_id=second['cycle_id'])
        self.assertFalse(missing['accepted']);self.assertEqual(missing['passports'],deletion['passports'])

    def test_edit_profile_and_invalid_edit_rollback(self):
        name='Редактор';values=dict(name=name,ordered_steps=['climate','irrigation'],dry_below_pct=30,fan_on_c=28,fan_off_c=25)
        self.assertTrue(ask(self.client,PROFILE_ADD,PRODUCT_REPLY,**values)['accepted'])
        invalid=ask(self.client,PROFILE_UPDATE,PRODUCT_REPLY,original_name=name,**{**values,'fan_off_c':30})
        self.assertEqual(invalid['reason'],'invalid_thresholds')
        listed=ask(self.client,PROFILE_LIST,PRODUCT_REPLY)['profiles']
        self.assertEqual(next(p for p in listed if p['name']==name)['fan_off_c'],25)
        edited=ask(self.client,PROFILE_UPDATE,PRODUCT_REPLY,original_name=name,**{**values,'name':'Изменённый','dry_below_pct':40})
        self.assertTrue(edited['accepted'])
        self.assertFalse(any(p['name']==name for p in edited['profiles']))
        ask(self.client,PROFILE_REMOVE,PRODUCT_REPLY,name='Изменённый')

    def test_refill_replay_has_no_second_effect(self):
        first=ask(self.client,TANK_REFILL,PRODUCT_REPLY,request_id='refill-fixed')
        self.assertTrue(first['accepted']);self.assertEqual(first['water_l'],10)
        snapshot=ask(self.client,SNAPSHOT_REQUEST,STATE_SNAPSHOT)
        second=ask(self.client,TANK_REFILL,PRODUCT_REPLY,request_id='refill-fixed')
        after=ask(self.client,SNAPSHOT_REQUEST,STATE_SNAPSHOT)
        self.assertEqual(first,second);self.assertEqual(snapshot['revision'],after['revision'])

    def test_live_soil_dries_and_fixture_stays_unchanged(self):
        result=ask(self.client,CYCLE_START,PRODUCT_REPLY,name='Рассада',live_tick=True)
        self.assertTrue(result['accepted'])
        state=ask(self.client,SNAPSHOT_REQUEST,STATE_SNAPSHOT)
        self.assertEqual(state['soil_pct'],34)
        self.assertAlmostEqual(state['temp_c'],24.6)
        self.client.new_session();ask(self.client,SCENARIO_START,SCENARIO_STATUS,scenario='water')
        ask(self.client,SCENARIO_STEP,SCENARIO_STATUS,tick=1)
        state=ask(self.client,SNAPSHOT_REQUEST,STATE_SNAPSHOT)
        self.assertEqual((state['soil_pct'],state['temp_c'],state['water_l']),(36,24,3))
        denied=ask(self.client,TANK_REFILL,PRODUCT_REPLY)
        self.assertEqual(denied['reason'],'inactive_workspace')

    def test_delete_invalid_identifier_does_not_crash_archive(self):
        reply=ask(self.client,ARCHIVE_DELETE,ARCHIVE_REPLY,passport_session_id=[],cycle_id={})
        self.assertFalse(reply['accepted']);self.assertEqual(reply['reason'],'invalid_passport')
        self.assertIn('passports',ask(self.client,ARCHIVE_LIST,ARCHIVE_REPLY))


class PersistenceTests(unittest.TestCase):
    def test_profiles_world_archive_deletion_survive_restart(self):
        with TemporaryDirectory() as folder:
            with open_assembly('secure',data_dir=folder) as client:
                ask(client,WORKSPACE_START,SCENARIO_STATUS)
                ask(client,PROFILE_ADD,PRODUCT_REPLY,name='Сохранённый',ordered_steps=['climate','irrigation'],dry_below_pct=35,fan_on_c=28,fan_off_c=25)
                cycle=ask(client,CYCLE_START,PRODUCT_REPLY,name='Сохранённый')
                self.assertTrue(cycle['accepted'])
                kept=ask(client,CYCLE_START,PRODUCT_REPLY,name='Сохранённый')
                self.assertTrue(kept['accepted'])
                ask(client,ARCHIVE_DELETE,ARCHIVE_REPLY,passport_session_id=client.session_id,cycle_id=cycle['cycle_id'])
                ask(client,TANK_REFILL,PRODUCT_REPLY)
                before=ask(client,SNAPSHOT_REQUEST,STATE_SNAPSHOT)
            with open_assembly('secure',data_dir=folder) as client:
                restored=ask(client,SNAPSHOT_REQUEST,STATE_SNAPSHOT)
                self.assertEqual((restored['water_l'],restored['tick']),(before['water_l'],before['tick']))
                self.assertTrue(any(p['name']=='Сохранённый' for p in ask(client,PROFILE_LIST,PRODUCT_REPLY)['profiles']))
                passports=ask(client,ARCHIVE_LIST,ARCHIVE_REPLY)['passports']
                self.assertEqual(len(passports),1)
                self.assertEqual(passports[0]['cycle_id'],kept['cycle_id'])
                ask(client,WORKSPACE_START,SCENARIO_STATUS)
                self.assertEqual(ask(client,SNAPSHOT_REQUEST,STATE_SNAPSHOT)['water_l'],10)
                client.new_session();ask(client,WORKSPACE_START,SCENARIO_STATUS,reset_workspace=True)
                reset=ask(client,SNAPSHOT_REQUEST,STATE_SNAPSHOT)
                self.assertEqual((reset['water_l'],reset['tick']),(5,0))
            saved=json.loads((Path(folder)/'archive.json').read_text(encoding='utf-8'))
            self.assertEqual(len(saved['deleted']),1)

    def test_corrupt_saves_do_not_prevent_startup(self):
        with TemporaryDirectory() as folder:
            for name in ('profiles','archive','world'):(Path(folder)/f'{name}.json').write_text('broken',encoding='utf-8')
            with open_assembly('secure',data_dir=folder) as client:
                result=ask(client,PROFILE_LIST,PRODUCT_REPLY)
                self.assertTrue(result['profiles']);self.assertEqual(result['storage_warning'],'save_recovered')
                self.assertEqual(ask(client,SNAPSHOT_REQUEST,STATE_SNAPSHOT)['water_l'],5)
                self.assertEqual(ask(client,ARCHIVE_LIST,ARCHIVE_REPLY)['passports'],[])
            self.assertEqual(len(list(Path(folder).glob('*.bak'))),3)


class FakeClient:
    def __init__(self):self.session_id='ui-test';self.calls=[];self.product_reply_sources={'profiles','controller'}
    def send(self, operation, **params):
        req=params.get('request_id') or f'req-{len(self.calls)}';self.calls.append((operation,{**params,'request_id':req}));return req
    def new_session(self):self.session_id+='-next'


class InterfaceTests(unittest.TestCase):
    def ready(self):
        client=FakeClient();session=GameSession(client,'secure')
        world=World(BASE,{'water_l':5,'soil_pct':24,'temp_c':24,'fan_on':False},auto_water=True)
        for operation,params in list(client.calls):
            fields={'session_id':client.session_id,'request_id':params['request_id'],'tick':0}
            if operation==SNAPSHOT_REQUEST: e=Event(SIMULATOR,UI,STATE_SNAPSHOT,{**fields,**world.snapshot()})
            else:e=Event('profiles',UI,PRODUCT_REPLY,{**fields,'command':PROFILE_LIST,'accepted':True,'reason':None,'profiles':ProfileBook(BASE).list(),'default_profile':BASE})
            session.receive(e,monotonic())
        return client,session

    def test_delete_requires_confirmation_and_targets_composite_id(self):
        client,session=self.ready();session.passports=[{'session_id':'old-session','cycle_id':'old-cycle','profile_name':'Тест','finished_tick':1}];session.selected_passport=0
        before=len(client.calls);session.delete_passport();self.assertEqual(len(client.calls),before)
        session.confirm_dialog();op,params=client.calls[-1]
        self.assertEqual(op,ARCHIVE_DELETE);self.assertEqual((params['passport_session_id'],params['cycle_id']),('old-session','old-cycle'))

    def test_cancel_does_not_delete_or_reset(self):
        client,session=self.ready();session.confirm_new_shift();before=len(client.calls);session.dialog=None
        self.assertEqual(len(client.calls),before);self.assertEqual(session.view.snapshot['water_l'],5)

    def test_profile_form_sends_update_with_original_name(self):
        client,session=self.ready();session.start_profile_form(edit=True);session.form['name']='Переименован';session.submit_profile()
        self.assertEqual(client.calls[-1][0],PROFILE_UPDATE);self.assertEqual(client.calls[-1][1]['original_name'],'Рассада')

    def test_timeout_retry_preserves_request_id_and_parameters(self):
        client,session=self.ready();session.request(TANK_REFILL)
        before=deepcopy(client.calls[-1]);session.advance(monotonic()+13)
        self.assertTrue(session.connection_problem);session.retry_pending();self.assertEqual(client.calls[-1],before)

    def test_archive_delete_response_clears_stale_selection(self):
        client,session=self.ready();session.passports=[{'session_id':'s','cycle_id':'c','profile_name':'Тест','finished_tick':1}];session.selected_passport=0
        session.delete_passport();session.confirm_dialog();req=session.pending[ARCHIVE_DELETE]
        session.receive(Event(ARCHIVE,UI,ARCHIVE_REPLY,{'session_id':client.session_id,'request_id':req,'tick':0,'passports':[],
            'accepted':True,'reason':None,'archive_revision':1}),monotonic())
        self.assertEqual(session.passports,[]);self.assertIsNone(session.selected_passport)

    def test_export_writes_only_selected_passport(self):
        _,session=self.ready();session.passports=[{'session_id':'../unsafe','cycle_id':'cycle','profile_name':'Тест','finished_tick':1}];session.selected_passport=0
        with TemporaryDirectory() as folder:
            session.export_dir=Path(folder);session.export_passport();files=list(Path(folder).glob('passport-*.json'))
            self.assertEqual(len(files),1);self.assertEqual(json.loads(files[0].read_text(encoding='utf-8'))['passport']['cycle_id'],'cycle')

    def test_progress_and_selected_profile_saved(self):
        _,session=self.ready()
        with TemporaryDirectory() as folder:
            session.store=JsonStore(Path(folder)/'player.json');session.selected_profile='Экономный';session.speed_index=2;session.save_player()
            session.passed_trials={'water':{'scenario':'water','passed':True,'mismatches':[],
                'facts':[{'water_l':5,'soil_pct':24},{'water_l':3,'soil_pct':36,'dose_count':1}]}}
            session.save_player()
            loaded=GameSession(FakeClient(),'secure',data_dir=folder)
            self.assertEqual(loaded.selected_profile,'Экономный');self.assertEqual(loaded.speed_index,2)
            self.assertIn('water',loaded.passed_trials)


if __name__=='__main__':unittest.main()
