"""Решения игрока оцениваются отдельно от автоматической проверки контроллера."""
from copy import deepcopy
from .mission_session import MissionSession
from .window_state import TRIALS
from ..common.protocol import SCENARIO_STEP,SCENARIO_MANUAL_WATER

WATER_CHOICES={
    'water':'Выдать порцию 2 л',
    'watering_not_needed':'Пропустить: почва влажная',
    'reserve':'Отказать: резерв воды',
    'stale':'Отказать: проба устарела',
    'sample_already_used':'Отказать: проба использована',
}
EXPLANATIONS={
    'water':'Проба свежая и ещё не использована. Порция 2 л сохраняет резерв не менее 1 л.',
    'watering_not_needed':'В автоматическом уходе при влажности от 30 % полив не нужен.',
    'reserve':'После порции осталось бы меньше 1 л. Резерв нельзя нарушать даже вручную.',
    'stale':'Возраст пробы превышает 2 такта. Ручной режим не отменяет проверку свежести.',
    'sample_already_used':'Проба снята до предыдущей выдачи. Для следующей порции нужно более позднее измерение.',
}


class PracticeSession(MissionSession):
    def __init__(self,*args,**kwargs):
        self.practice_choice={'water':None,'fan':None}
        self.practice_submission=None;self.practice_answers=[];self.practice_feedback=None
        self.practice_actions={};self.practice_last_dose=None;self.loading_player=True
        super().__init__(*args,**kwargs)
        # Старые листки означали PASS автотеста, а не решение пользователя.
        self.passed_trials={key:value for key,value in self.passed_trials.items()
                            if value.get('practice_version')==1 and value.get('practice_answers')}
        self.loading_player=False

    def save_player(self):
        if self.loading_player:return
        if not self.store.save({'passed_trials':self.passed_trials,'selected_profile':self.selected_profile,
                'speed_index':self.speed_index,'tutorial_completed':self.tutorial_completed,
                'mission_records':dict(list(self.mission_records.items())[-30:]),'practice_version':1}):
            self._warning('storage_unavailable')

    def select_scene(self,scene,*,new_shift=False):
        if not self.can_change_scene():return
        self.practice_choice={'water':None,'fan':None};self.practice_submission=None
        self.practice_answers=[];self.practice_feedback=None;self.practice_actions={};self.practice_last_dose=None
        super().select_scene(scene,new_shift=new_shift)

    def new_shift(self):
        if not self.can_change_scene():return
        completed=deepcopy(self.passed_trials)
        super().new_shift()
        self.passed_trials=completed;self.save_player()

    def confirm_new_shift(self):
        if not self.waiting:
            self.dialog={'title':'Начать новую посадку?',
                'message':'Сбросятся растения, бак и время урожайной смены. Профили, паспорта и результаты практики сохранятся.',
                'action':'new_shift','payload':{}}

    def choose(self,kind,value):
        if (self.scene is not None and self.status and not self.status['finished']
                and not self.waiting and self.practice_feedback is None):
            if kind=='water' and value in WATER_CHOICES:self.practice_choice[kind]=value
            elif kind=='fan' and type(value) is bool:self.practice_choice[kind]=value

    def can_step(self):
        return (super().can_step() and self.practice_feedback is None
                and self.practice_choice['water'] in WATER_CHOICES and type(self.practice_choice['fan']) is bool)

    def step(self,*,manual=False):
        if self.can_step() and manual==self.manual_required():
            self.practice_submission=deepcopy(self.practice_choice)
            super().step(manual=manual)

    def apply_decision(self):self.step(manual=self.manual_required())

    def acknowledge(self):
        if self.waiting:return
        self.practice_feedback=None;self.practice_choice={'water':None,'fan':None}

    def toggle_pause(self,now):
        # В практике каждый такт требует нового самостоятельного решения.
        self.next_step_at=None

    def preview(self):
        if not self.scene or not self.status or self.status['finished'] or self.view.snapshot is None:return None
        snapshot=self.view.snapshot;tick=self.status['tick']+1
        conditions=TRIALS[self.scene]['steps'][tick-1]
        sample=snapshot['measurements']['soil']
        enabled=conditions.get('sensor_updates',{}).get('soil',sample['enabled'])
        measured_tick=tick if enabled else sample['measured_tick']
        return {'tick':tick,'soil_enabled':enabled,'sample_age':tick-measured_tick,
                'soil_value':snapshot['soil_pct'] if enabled else sample['value'],
                'temp_c':round(snapshot['temp_c']-int(snapshot['fan_on'])+conditions.get('temp_delta_c',0),1),
                'last_dose_tick':self.practice_last_dose,'manual':conditions['do']=='manual_water'}

    def _record_action(self,data):
        if self.scene is not None and data['action']=='water_dose':
            self.practice_actions[data['tick']]=deepcopy(data)
            if data['accepted'] and data['actual_litres']>0:self.practice_last_dose=data['tick']
        super()._record_action(data)

    def _record_status(self,command,data,now):
        if command in (SCENARIO_STEP,SCENARIO_MANUAL_WATER) and data['accepted']:
            tick=data['tick'];action=self.practice_actions.get(tick)
            water=('water' if action and action['actual_litres']>0 else action['reason'] if action else 'watering_not_needed')
            fan=self.view.snapshot['fan_on']
            chosen=deepcopy(self.practice_submission or {'water':None,'fan':None})
            correct=chosen=={'water':water,'fan':fan}
            text=EXPLANATIONS.get(water,'Решение проверено по подтверждённому состоянию оборудования.')
            text+=' Вентилятор '+('включён' if fan else 'выключен')+': включение от 28 °C, выключение до 25 °C включительно, между ними сохраняется режим.'
            answer={'tick':tick,'chosen':chosen,'actual':{'water':water,'fan':fan},'correct':correct,'explanation':text}
            self.practice_answers.append(answer);self.practice_feedback=answer;self.practice_submission=None
            self._log(tick,'Решение оператора '+('верное.' if correct else 'неверное. Зачёт за задачу не начисляется.'),data['request_id'],'practice')
        super()._record_status(command,data,now)
        self.next_step_at=None

    def _record_verdict(self,data):
        result=deepcopy(data);result['system_passed']=data['passed']
        result['practice_answers']=deepcopy(self.practice_answers);result['practice_version']=1
        for answer in self.practice_answers:
            if not answer['correct']:
                expected=WATER_CHOICES.get(answer['actual']['water'],'—')+'; вентилятор '+('вкл.' if answer['actual']['fan'] else 'выкл.')
                fan=answer['chosen']['fan']
                chosen=WATER_CHOICES.get(answer['chosen']['water'],'ответ не выбран')+'; вентилятор '+('вкл.' if fan is True else 'выкл.' if fan is False else 'не выбран')
                result['mismatches'].append({'tick':answer['tick'],'request_id':data['request_id'],
                    'field':'Решение оператора','expected':expected,'actual':chosen})
        complete=len(self.practice_answers)==len(TRIALS[self.scene]['steps'])
        result['passed']=bool(data['passed'] and complete and all(row['correct'] for row in self.practice_answers))
        if not complete:
            result['mismatches'].append({'tick':data['tick'],'request_id':data['request_id'],
                'field':'Решения оператора','expected':'все такты','actual':'не все решения подтверждены'})
        self.verdict=result
        super()._record_verdict(result)
