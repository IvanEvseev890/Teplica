"""Полный пользовательский цикл: сохранение, архив, редактор, помощь и свободная смена."""
from copy import deepcopy
from hashlib import sha256
from math import isfinite
from pathlib import Path
from time import monotonic

from ..common.protocol import (UI, ARCHIVE, ARCHIVE_LIST, ARCHIVE_REPLY, ARCHIVE_DELETE, PROFILE_UPDATE,
    PROFILE_ADD, PROFILE_REMOVE, PROFILE_LIST, TANK_REFILL, CYCLE_START, IRRIGATION_REQUEST,
    SNAPSHOT_REQUEST, STATE_SNAPSHOT, SIMULATOR, WORKSPACE_START, PRODUCT_REPLY)
from ..secure.storage import JsonStore
from .window_state import (WindowSession, SCENE_COMMANDS, PRODUCT_COMMANDS, THRESHOLDS,
                           STEP_ORDERS, SCENES, COMMAND_NAMES, readable, trial_fact)

EXTRA_COMMANDS = {ARCHIVE_DELETE:'удаление паспорта', PROFILE_UPDATE:'изменение профиля', TANK_REFILL:'пополнение бака'}
COMMAND_NAMES.update(EXTRA_COMMANDS)
SPEEDS = (2.5, 1.25, .75)


class GameSession(WindowSession):
    def __init__(self, client, mode, scene=None, *, data_dir=None):
        self.store = JsonStore(Path(data_dir) / 'player.json' if data_dir else None)
        self.export_dir = Path(data_dir).parent / 'exports' if data_dir else Path.cwd() / 'exports'
        self.dialog = None
        self.edit_original = None
        self.workspace_auto = False
        self.workspace_next = 0
        self.speed_index = 1
        self.request_records = {}
        self.connection_problem = False
        self.archive_revision = -1
        self.warnings_seen = set()
        super().__init__(client, mode, scene)
        saved = self.store.load({})
        self.loaded_player = saved
        if type(saved.get('speed_index')) is int and 0 <= saved['speed_index'] < len(SPEEDS):
            self.speed_index = saved['speed_index']
        if isinstance(saved.get('selected_profile'), str):
            self.selected_profile = saved['selected_profile']
        for key,row in saved.get('passed_trials', {}).items() if isinstance(saved.get('passed_trials'),dict) else ():
            try:
                if key in SCENES and row['passed'] is True and row['scenario'] == key and not row['mismatches']:
                    trial_fact(row)
                    self.passed_trials[key] = row
            except (TypeError, KeyError, IndexError, ValueError):
                self.store.warning = 'save_recovered'

    @property
    def waiting(self):
        return any(op in self.pending for op in (*SCENE_COMMANDS,*PRODUCT_COMMANDS,PROFILE_UPDATE,TANK_REFILL,ARCHIVE_DELETE,ARCHIVE_LIST))

    def save_player(self):
        if not self.store.save({'passed_trials':self.passed_trials,'selected_profile':self.selected_profile,
                                'speed_index':self.speed_index}):
            self._warning('storage_unavailable')

    def _warning(self, reason):
        if reason and reason not in self.warnings_seen:
            self.warnings_seen.add(reason)
            message = ('Сохранение недоступно: проверьте права на папку data.' if reason == 'storage_unavailable'
                       else 'Повреждённое сохранение восстановлено; исходный файл оставлен в .bak.')
            self._log(None,message,'local-save')
            self.panel_message = message

    def request(self, operation, *, tick=None, **parameters):
        if operation in self.pending: return
        if tick is None: tick = 0 if self.view.snapshot is None else self.view.snapshot['tick']
        names = {**COMMAND_NAMES,**EXTRA_COMMANDS}
        payload = {'audit_route':operation in names,**parameters}
        request_id = self.client.send(operation,tick=tick,**payload)
        self.pending[operation] = request_id
        self.request_records[operation] = {'id':request_id,'tick':tick,'parameters':deepcopy(payload),'sent_at':monotonic()}
        if operation in names: self._log(tick,f'Запрошено · {names[operation]}',request_id)

    def retry_pending(self):
        for operation,record in self.request_records.items():
            if self.pending.get(operation) == record['id']:
                self.client.send(operation,tick=record['tick'],request_id=record['id'],**record['parameters'])
                record['sent_at'] = monotonic()
        self.connection_problem = False
        self.panel_message = 'Повторены прежние запросы с теми же ID.'

    def select_scene(self, scene, *, new_shift=False):
        if not self.can_change_scene(): return
        if new_shift:
            self.new_shift(); return
        self.workspace_auto = False
        self.request_records.clear()
        super().select_scene(scene,new_shift=new_shift)
        self.save_player()

    def new_shift(self):
        if not self.can_change_scene(): return
        self.workspace_auto = False
        self.client.new_session()
        from .camera_view import CameraView
        self.view = CameraView(self.client.session_id)
        self.scene = self.status = self.verdict = self.pending_verdict = None
        self.pending.clear(); self.request_records.clear(); self.seen_actions.clear()
        self.passed_trials.clear(); self.journal.clear()
        self.next_step_at = None; self.summary_due = False
        self.close_panel()
        self.request(WORKSPACE_START,tick=0,reset_workspace=True)
        self.save_player()

    def confirm_new_shift(self):
        if not self.waiting:
            self.dialog = {'title':'Начать новую смену?',
                'message':'Теплица и прогресс шести испытаний сбросятся. Ваши профили и архив паспортов сохранятся.',
                'action':'new_shift','payload':{}}

    def start_profile_form(self, *, edit=False):
        self.edit_original = None
        super().start_profile_form()
        if edit:
            profile = next((p for p in self.profiles if p['name']==self.selected_profile),None)
            if profile and self.form is not None:
                self.edit_original = profile['name']
                self.form = {'name':profile['name'],**{k:str(profile[k]) for k in THRESHOLDS}}
                self.order_index = STEP_ORDERS.index(tuple(profile['ordered_steps']))

    def submit_profile(self):
        if self.form is None or self.waiting: return
        try:
            thresholds = {k:float(self.form[k].replace(',','.')) for k in THRESHOLDS}
            if not all(isfinite(v) for v in thresholds.values()): raise ValueError()
        except ValueError:
            self.panel_message = 'Введите конечные числа в полях порогов.'; return
        operation = PROFILE_UPDATE if self.edit_original is not None else PROFILE_ADD
        params = {'name':self.form['name'],'ordered_steps':list(STEP_ORDERS[self.order_index]),**thresholds}
        if self.edit_original is not None: params['original_name'] = self.edit_original
        self.request(operation,**params)

    def delete_profile(self):
        if self.selected_profile is not None and not self.waiting:
            self.dialog = {'title':'Удалить профиль?', 'message':self.selected_profile,
                           'action':PROFILE_REMOVE,'payload':{'name':self.selected_profile}}

    def delete_passport(self):
        if self.waiting or self.selected_passport is None or not 0 <= self.selected_passport < len(self.passports): return
        p = self.passports[self.selected_passport]
        self.dialog = {'title':'Удалить выбранный паспорт?',
            'message':f"Профиль «{p['profile_name']}», такт {p['finished_tick']}. Остальные записи останутся в архиве.",
            'action':ARCHIVE_DELETE,'payload':{'passport_session_id':p['session_id'],'cycle_id':p['cycle_id']}}

    def confirm_dialog(self):
        dialog,self.dialog = self.dialog,None
        if dialog is None: return
        if dialog['action']=='new_shift': self.new_shift()
        else: self.request(dialog['action'],**dialog['payload'])

    def export_passport(self):
        if self.selected_passport is None or not 0 <= self.selected_passport < len(self.passports): return
        passport = deepcopy(self.passports[self.selected_passport])
        token = sha256((passport['session_id']+'\0'+passport['cycle_id']).encode()).hexdigest()[:16]
        target = self.export_dir / f'passport-{token}.json'
        if JsonStore(target).save({'passport':passport,'format':'greenhouse-passport'}):
            self.panel_message = f'Экспорт сохранён в exports/{target.name}'
            self._log(None,self.panel_message,'export')
        else:
            self.panel_message = 'Не удалось сохранить экспорт. Проверьте права на папку exports.'

    def toggle_workspace(self, now):
        if self.scene is None and self.mode=='secure':
            self.workspace_auto = not self.workspace_auto
            self.workspace_next = now

    def cycle_speed(self):
        self.speed_index = (self.speed_index+1) % len(SPEEDS)
        self.save_player()

    def care(self, command):
        if command == TANK_REFILL and self.can_care():
            self.request(TANK_REFILL)
        elif command == CYCLE_START and self.can_care() and self.selected_profile is not None:
            self.request(CYCLE_START,name=self.selected_profile,live_tick=self.mode=='secure')
        else:
            super().care(command)

    def open_panel(self, panel):
        self.workspace_auto = False
        if panel != 'profiles':
            self.form = self.focus = self.edit_original = None
        super().open_panel(panel)

    def advance(self, now):
        expired = any(op in self.pending and now-record['sent_at']>12 for op,record in self.request_records.items())
        if expired and not self.connection_problem:
            self.connection_problem = True; self.workspace_auto = False; self.next_step_at = None
            self._log(None,'Ответ задерживается. Нажмите «Повторить запрос»; ID сохраняются.','timeout')
        if self.workspace_auto and self.panel is None and self.dialog is None and now>=self.workspace_next and not self.waiting:
            if self.selected_profile is None:
                self.workspace_auto = False
                self._log(None,'Создайте или выберите профиль для автоматического ухода.','workspace')
            else:
                self.care(CYCLE_START)
                self.workspace_next = now+SPEEDS[self.speed_index]
        super().advance(now)

    def receive(self, event, now):
        data = event.parameters
        if not isinstance(data,dict) or data.get('session_id')!=self.client.session_id or event.destination!=UI: return
        self._warning(data.get('storage_warning'))
        command = next((op for op,key in self.pending.items() if key==data.get('request_id')),None)
        if event.source==ARCHIVE and event.operation==ARCHIVE_REPLY and command in (ARCHIVE_LIST,ARCHIVE_DELETE):
            selected = None
            if self.selected_passport is not None and self.selected_passport<len(self.passports):
                p = self.passports[self.selected_passport]; selected = p['session_id'],p['cycle_id']
            if data.get('archive_revision',0)>=self.archive_revision:
                self.archive_revision = data.get('archive_revision',0)
                self.passports = list(reversed(data['passports']))
                self.selected_passport = next((i for i,p in enumerate(self.passports) if (p['session_id'],p['cycle_id'])==selected),None)
                if command==ARCHIVE_DELETE and self.passports and self.selected_passport is None: self.selected_passport=0
            if command==ARCHIVE_DELETE:
                self.panel_message = 'Паспорт удалён.' if data.get('accepted') else f"Удаление отклонено: {readable(data.get('reason'))}"
            self._log(data['tick'],f'Паспортов в архиве: {len(self.passports)}',data['request_id'],'archive → ui')
            self.pending.pop(command,None)
        else:
            super().receive(event,now)
        for op in list(self.request_records):
            if op not in self.pending: self.request_records.pop(op)
        if not self.pending: self.connection_problem = False

    def _record_product(self, source, command, data):
        if not data.get('accepted'):
            self.workspace_auto = False
        if command==TANK_REFILL:
            message = f"Бак пополнен: добавлено {data.get('refilled_l',0):g} л." if data['accepted'] else f"Пополнение отклонено: {readable(data['reason'])}"
            self._log(data['tick'],message,data['request_id']); return
        if command==PROFILE_UPDATE:
            if data.get('accepted'):
                self.profiles=data['profiles'];self.selected_profile=data['name'];self.form=self.focus=None;self.edit_original=None
                self.panel_message='Профиль изменён.'
                self.panel_page=next(i for i,p in enumerate(self.profiles) if p['name']==self.selected_profile)//7
            else: self.panel_message=f"Изменение отклонено: {readable(data.get('reason'))}"
            self._log(data['tick'],self.panel_message,data['request_id'])
        else:
            super()._record_product(source,command,data)
        self.save_player()

    def _record_action(self, data):
        if data['action']=='tank_refill':
            self._log(data['tick'],f"Пополнение бака · {data['before']['water_l']:g} → {data['after']['water_l']:g} л",data['request_id'])
        else: super()._record_action(data)

    def _record_verdict(self, data):
        super()._record_verdict(data)
        self.save_player()
