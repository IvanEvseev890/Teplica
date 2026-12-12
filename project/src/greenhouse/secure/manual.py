"""Реальные ручные действия в свободной теплице, без автополива и автоклимата."""
from copy import deepcopy
from ..common.protocol import CONTROLLER,CARE_RESULT,request_key
from .rules import water_instruction


def perform_manual(simulator,fields,data):
    key=request_key(fields);action=data.get('action')
    mark=action if isinstance(action,str) else None
    previous=simulator.manual_requests.get(key)
    if previous is not None:
        old_mark,reply=previous
        simulator.emit(CONTROLLER,CARE_RESULT,reply if mark==old_mark else {**fields,'reason':'request_id_reused'})
        return
    reason=('invalid_action' if mark not in ('water','wait','fan_on','fan_off')
            else 'equipment_busy' if simulator.pending is not None
            else 'inactive_workspace' if simulator.fixture_active or simulator.session_id not in (None,fields['session_id'])
            else 'mission_finished' if simulator.crop.finished else None)
    if reason:
        reply={**fields,'reason':reason}
    else:
        world=simulator.world;simulator.session_id=fields['session_id'];actions=[];consumed=0
        if action in ('water','wait'):
            world.state['soil_pct']=max(0,world.state['soil_pct']-2)
            world.state['temp_c']+=.6 if world.tick%24<16 else -.4
            world.begin_step(world.tick+1,{})
            fields={**fields,'tick':world.tick}
            plan=[]
            if action=='water':
                instruction=water_instruction({**fields,'profile':world.profile,'measurements':world.snapshot()['measurements'],
                    'fan_on':world.state['fan_on'],'last_dose_tick':world.last_dose_tick,
                    'manual_litres':world.profile['dose_l'],'auto_water':False})
                plan=[instruction]
            results=world.finish_step(fields['request_id'],plan)
            actions=[row['action'] for row in results if row['action'] is not None]
            consumed=sum(row.get('actual_litres',0) for row in actions)
            reason=results[0]['reason'] if action=='water' else None
            simulator.live_turn=True
        else:
            fields={**fields,'tick':world.tick}
            target=action=='fan_on'
            if world.state['fan_on']!=target:
                before=world.state.copy();world.state['fan_on']=target;world.revision+=1
                actions=[world._result('fan_set',before)]
        simulator._publish(fields,actions,fixture=False)
        reply={**fields,'reason':reason,'action':action,'water_l':world.state['water_l'],
            'temp_c':world.state['temp_c'],'fan_on':world.state['fan_on'],'consumed_l':consumed}
    simulator.manual_requests[key]=(mark,deepcopy(reply))
    simulator.emit(CONTROLLER,CARE_RESULT,reply)
