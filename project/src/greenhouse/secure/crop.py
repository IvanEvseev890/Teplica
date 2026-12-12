"""Фиксированная игровая смена. Её правила не применяются к учебным fixtures."""
from copy import deepcopy
from uuid import uuid4
from ..common.care import valid_number

TOTAL_TURNS = 24
STRESS_TEXT = {'dry':'Сухая почва','wet':'Переувлажнение','cold':'Холодно','hot':'Жарко'}


class CropMission:
    def __init__(self):
        self.state = {'mission_id':uuid4().hex,'turns':0,'total_turns':TOTAL_TURNS,
            'health':100,'growth':0,'status':'running','reason':None,'yield_units':0,'score':0,
            'good_turns':0,'consumed_l':0,'refilled_l':0,'refused_doses':0,'fan_turns':0,
            'stress':[],'history':[],'last_tick':None}

    @classmethod
    def restore(cls, saved):
        mission=cls()
        if not isinstance(saved,dict):return mission
        try:
            if (not isinstance(saved['mission_id'],str) or not saved['mission_id']
                or saved['total_turns']!=TOTAL_TURNS or type(saved['turns']) is not int or not 0<=saved['turns']<=TOTAL_TURNS
                or saved['status'] not in ('running','won','lost')
                or not all(valid_number(saved[k]) and 0<=saved[k]<=100 for k in ('health','growth'))
                or not all(valid_number(saved[k]) and saved[k]>=0 for k in ('good_turns','consumed_l','refilled_l','refused_doses','fan_turns','score','yield_units'))
                or not isinstance(saved['stress'],list) or any(s not in STRESS_TEXT for s in saved['stress'])
                or not isinstance(saved['history'],list) or len(saved['history'])>TOTAL_TURNS
                or (saved['last_tick'] is not None and (type(saved['last_tick']) is not int or saved['last_tick']<0))):return mission
            if saved['status']=='running' and (saved['health']==0 or saved['turns']==TOTAL_TURNS):return mission
            if saved['status']=='won' and (saved['turns']!=TOTAL_TURNS or saved['growth']<100 or saved['health']<50):return mission
            for row in saved['history']:
                if (not isinstance(row,dict) or type(row.get('turn')) is not int or not 1<=row['turn']<=TOTAL_TURNS
                    or not all(valid_number(row.get(k)) for k in ('tick','soil_pct','temp_c','health','growth'))
                    or not isinstance(row.get('stress'),list) or any(s not in STRESS_TEXT for s in row['stress'])):return mission
            mission.state={**mission.state,**deepcopy(saved)}
        except (KeyError,TypeError,ValueError):pass
        return mission

    @property
    def finished(self):return self.state['status']!='running'

    def advance(self, tick, world, actions):
        state=self.state
        if self.finished or (state['last_tick'] is not None and tick<=state['last_tick']):return False
        soil,temp=world['soil_pct'],world['temp_c']
        stress=[];damage=0
        if soil<20:stress.append('dry');damage+=12 if soil<10 else 5
        elif soil>65:stress.append('wet');damage+=12 if soil>85 else 5
        if temp<18:stress.append('cold');damage+=12 if temp<12 else 5
        elif temp>32:stress.append('hot');damage+=12 if temp>38 else 5
        state['turns']+=1;state['last_tick']=tick;state['stress']=stress
        state['health']=max(0,min(100,state['health']-damage if damage else state['health']+2))
        state['growth']=min(100,state['growth']+(5 if not stress else 2 if damage<12 else 0))
        state['good_turns']+=int(not stress);state['fan_turns']+=int(world['fan_on'])
        for action in actions:
            if action.get('action')=='water_dose':
                state['consumed_l']+=action.get('actual_litres',0)
                state['refused_doses']+=int(not action.get('accepted'))
        state['history'].append({'turn':state['turns'],'tick':tick,'soil_pct':soil,'temp_c':round(temp,1),
                                 'health':state['health'],'growth':state['growth'],'stress':stress[:]})
        if state['health']==0:
            state['status']='lost';state['reason']='plants_lost'
        elif state['turns']==TOTAL_TURNS:
            if state['growth']>=100 and state['health']>=50:
                state['status']='won';state['reason']='harvest_ready'
                state['yield_units']=round(12*state['health']/100)
            else:
                state['status']='lost';state['reason']='not_mature' if state['growth']<100 else 'low_health'
        state['score']=round(state['growth']*(4 if state['status']=='won' else 2)+state['health']*(4 if state['status']=='won' else 2)
                             +(200*state['good_turns']/TOTAL_TURNS if state['status']=='won' else 0))
        return True

    def snapshot(self):
        result=deepcopy(self.state)
        growth=result['growth']
        result['stage']='withered' if result['health']==0 else 'ripe' if growth>=100 else 'flowering' if growth>=65 else 'growing' if growth>=30 else 'sprout'
        result['quality']='Отличный' if result['health']>=90 else 'Хороший' if result['health']>=70 else 'Удовлетворительный' if result['health']>=50 else 'Низкий'
        return result
