"""Исполнение по собственным пробам и состоянию, а не по заверениям планировщика."""

from copy import deepcopy
from pathlib import Path
from ..common.simulator import Simulator
from ..common.event_process import EventProcess
from ..common.world import World, Measurement
from ..common.care import valid_number
from ..scenarios.fixtures import load_shift
from ..common.protocol import CONTROLLER, CARE_RESULT, CARE_REFILL, CARE_MANUAL, request_fields, request_key
from .protocol import PLANNER
from .rules import safe_plan, valid_profile
from .storage import JsonStore
from .crop import CropMission


class SecureSimulator(Simulator):
    sample_recipient = PLANNER

    def __init__(self, queues_dir, log_level, *, data_dir=None):
        super().__init__(queues_dir, log_level)
        self.store = JsonStore(Path(data_dir) / 'world.json' if data_dir else None)

    def run(self):
        profile, trials = load_shift()
        initial = trials['water']
        self.world = World(profile, initial['initial'], auto_water=True)
        self.crop = CropMission()
        self.live_turn = False
        self.workspace_saved = None
        saved = self.store.load({})
        if self._restore(saved.get('snapshot')):
            self.workspace_saved = deepcopy(saved['snapshot'])
        elif saved:
            self.store.warning = 'save_recovered'
        self.committed = self.world.snapshot()
        self.scenario, self.session_id, self.fixture_active, self.pending = None, None, False, None
        self.refills = {}
        self.manual_requests = {}
        EventProcess.run(self)

    def _restore(self, snapshot):
        if not isinstance(snapshot, dict): return False
        try:
            if (not all(valid_number(snapshot[k]) for k in ('water_l','soil_pct','temp_c'))
                    or not 0 <= snapshot['water_l'] <= 10 or not 0 <= snapshot['soil_pct'] <= 100
                    or type(snapshot['fan_on']) is not bool
                    or not all(type(snapshot[k]) is int and snapshot[k] >= 0 for k in ('tick','revision','dose_count'))):
                return False
            profile = load_shift()[0]
            world = World(profile, {k: snapshot[k] for k in ('water_l','soil_pct','temp_c','fan_on')}, auto_water=True)
            world.tick, world.revision = snapshot['tick'], snapshot['revision']
            world.state['dose_count'] = snapshot['dose_count']
            world.last_dose_tick = snapshot.get('last_dose_tick')
            if world.last_dose_tick is not None and (type(world.last_dose_tick) is not int or not 0 <= world.last_dose_tick <= world.tick): return False
            for channel in ('soil','temperature'):
                sample = snapshot['measurements'][channel]
                if (not valid_number(sample['value']) or type(sample['measured_tick']) is not int
                        or sample['measured_tick'] > world.tick or type(sample['enabled']) is not bool
                        or (channel == 'soil' and not 0 <= sample['value'] <= 100)): return False
                world.measurements[channel] = Measurement(sample['value'],sample['measured_tick'])
                world.enabled[channel] = sample['enabled']
            world._effect_number = snapshot.get('effect_number', world.state['dose_count'])
            if type(world._effect_number) is not int or world._effect_number < 0: return False
            self.world = world
            self.crop = CropMission.restore(snapshot.get('crop'))
            return True
        except (KeyError, TypeError, ValueError):
            return False

    def _publish(self, fields, actions, *, fixture, profile=None):
        if not self.fixture_active:
            if self.live_turn and not fixture:
                self.crop.advance(self.world.tick,self.world.state,actions)
                self.live_turn=False
            for action in actions:
                if action.get('action')=='tank_refill':self.crop.state['refilled_l']+=action.get('refilled_l',0)
            saved = {**self.world.snapshot(), 'last_dose_tick': self.world.last_dose_tick,
                     'effect_number': self.world._effect_number,'crop':self.crop.snapshot()}
            self.workspace_saved = deepcopy(saved)
            self.store.save({'snapshot': saved})
        super()._publish(fields, actions, fixture=fixture, profile=profile)

    def _snapshot(self, fields, destination):
        self.committed['storage_warning'] = self.store.warning
        if not self.fixture_active:self.committed['crop']=self.crop.snapshot()
        super()._snapshot(fields, destination)

    def _load_world(self, fields, data):
        self.live_turn=False
        if data.get('scenario') is not None and not self.fixture_active:
            self.workspace_saved={**self.world.snapshot(),'last_dose_tick':self.world.last_dose_tick,
                'effect_number':self.world._effect_number,'crop':self.crop.snapshot()}
            self.store.save({'snapshot':self.workspace_saved})
        if (data.get('scenario') is None and not data.get('reset_workspace')
                and self.workspace_saved is not None and self._restore(self.workspace_saved)):
            self.session_id, self.scenario, self.fixture_active = fields['session_id'], None, False
            self._publish(fields, [], fixture=True)
            return
        if data.get('scenario') is None:self.crop=CropMission()
        super()._load_world(fields, data)

    def handle(self, event):
        if event.operation==CARE_MANUAL and event.source==CONTROLLER:
            from .manual import perform_manual
            perform_manual(self,request_fields(event.parameters),event.parameters)
        elif event.operation == CARE_REFILL and event.source == CONTROLLER:
            fields = request_fields(event.parameters)
            key = request_key(fields)
            if key in self.refills:
                self.emit(CONTROLLER, CARE_RESULT, self.refills[key]); return
            reason = ('equipment_busy' if self.pending is not None else 'inactive_workspace'
                      if self.fixture_active or self.session_id not in (None,fields['session_id']) else None)
            if reason:
                self.emit(CONTROLLER, CARE_RESULT, {**fields,'reason':reason}); return
            if self.crop.finished:
                self.emit(CONTROLLER, CARE_RESULT, {**fields,'reason':'mission_finished'});return
            self.session_id = fields['session_id']
            before = self.world.state.copy()
            amount = self.world.profile['capacity_l'] - before['water_l']
            self.world.state['water_l'] = self.world.profile['capacity_l']
            self.world.revision += 1
            fields['tick'] = self.world.tick
            effect = self.world._result('tank_refill', before, refilled_l=amount)
            self._publish(fields, [effect], fixture=False)
            reply = {**fields,'reason':None,'water_l':self.world.state['water_l'],'refilled_l':amount}
            self.refills[key] = reply
            self.emit(CONTROLLER, CARE_RESULT, reply)
        else:
            super().handle(event)

    def _begin_product(self, fields, data):
        if not valid_profile(data.get("profile")):
            self.emit(CONTROLLER, CARE_RESULT, {**fields, "reason": "invalid_profile"})
            return
        if (data.get('live_tick') is True and self.pending is None and not self.fixture_active
                and self.session_id in (None, fields['session_id'])):
            if self.crop.finished:
                self.emit(CONTROLLER,CARE_RESULT,{**fields,'reason':'mission_finished'});return
            self.live_turn=True
            # Только свободная игра. Фиксированные испытания не изменяются.
            self.world.state['soil_pct'] = max(0, self.world.state['soil_pct'] - 2)
            self.world.state['temp_c'] += .6 if (self.world.tick % 24) < 16 else -.4
        super()._begin_product(fields, data)

    def _checked_plan(self, pending, plan):
        return safe_plan(self.world, pending, plan)
