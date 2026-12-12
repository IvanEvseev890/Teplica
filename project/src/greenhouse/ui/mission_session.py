"""Игровая цель, обучение и возобновление UI после восстановления служб."""
from .game_session import GameSession
from .camera_view import CameraView
from ..common.protocol import (CYCLE_START,IRRIGATION_REQUEST,TANK_REFILL,SNAPSHOT_REQUEST,PROFILE_LIST,ARCHIVE_LIST)

TUTORIAL=[
    ('Вырастите урожай за одну смену','За 24 такта доведите рост до 100 % и сохраните здоровье не ниже 50 %. Влажность 20–65 % и температура 18–32 °C подходят растениям.','Начать'),
    ('Выберите уход','Профиль задаёт пороги полива и вентиляции. Откроем выбранный профиль: начатый цикл всегда использует его собственную копию.','Показать профиль'),
    ('Выполните первый цикл','Цикл продвигает время. После него изменятся рост и здоровье. Полив возможен только по пригодной пробе и с сохранением резерва.','Запустить цикл'),
    ('Следите за баком','Вода расходуется целыми порциями по 2 л. Пополнение доливает бак до 10 л, не выполняя полив и не продвигая время.','Пополнить бак'),
    ('Посмотрите результат ухода','Успешный полный цикл получает паспорт. В архиве можно просмотреть шаги, экспортировать запись или удалить её с подтверждением.','Открыть архив'),
    ('Продолжайте смену','Запускайте циклы вручную или включите автоуход. После 24 тактов появится итог с урожаем. Прогресс сохраняется, а обучение можно снова открыть через F1.','Продолжить игру'),
]


class MissionSession(GameSession):
    def __init__(self,client,mode,scene=None,*,data_dir=None):
        self.tutorial_visible=False;self.tutorial_step=0;self.tutorial_completed=False
        self.mission_records={};self.result_due=False
        self.runtime_generation=getattr(client,'runtime_generation',0)
        super().__init__(client,mode,scene,data_dir=data_dir)
        saved=self.loaded_player
        self.tutorial_completed=saved.get('tutorial_completed') is True
        records=saved.get('mission_records',{})
        if isinstance(records,dict):
            self.mission_records={key:row for key,row in records.items() if isinstance(key,str) and isinstance(row,dict)
                                  and row.get('status') in ('won','lost') and type(row.get('score')) is int}
        self.tutorial_visible=bool(data_dir and mode=='secure' and scene is None and not self.tutorial_completed)

    @property
    def mission(self):
        return (self.view.snapshot or {}).get('crop') if self.scene is None else None

    @property
    def mission_finished(self):return bool(self.mission and self.mission.get('status') in ('won','lost'))

    @property
    def waiting(self):
        return (super().waiting or any(op in self.pending for op in (SNAPSHOT_REQUEST,PROFILE_LIST))
                or getattr(self.client,'runtime_status','ready')!='ready')

    def can_care(self):return super().can_care() and not self.mission_finished

    def new_shift(self):
        if not self.can_change_scene():return
        self.result_due=False;self.tutorial_visible=False
        super().new_shift()

    def save_player(self):
        if not self.store.save({'passed_trials':self.passed_trials,'selected_profile':self.selected_profile,
                'speed_index':self.speed_index,'tutorial_completed':self.tutorial_completed,
                'mission_records':dict(list(self.mission_records.items())[-30:])}):self._warning('storage_unavailable')

    def care(self,command):
        if command==IRRIGATION_REQUEST and self.can_care():
            self.request(IRRIGATION_REQUEST,litres=self.view.snapshot['dose_l'],live_tick=self.mode=='secure')
        else:super().care(command)

    def start_tutorial(self):
        if self.waiting:return
        if self.scene is not None:self.select_scene(None)
        self.workspace_auto=False;self.next_step_at=None;self.close_panel()
        self.tutorial_step=0;self.tutorial_visible=True

    def tutorial_action(self):
        if self.waiting or self.view.snapshot is None:return
        step=self.tutorial_step
        if step==1:self.open_panel('profiles')
        elif step==2:
            if self.selected_profile is None:
                self.tutorial_visible=False;self.open_panel('profiles');self.start_profile_form();return
            self.close_panel();self.care(CYCLE_START)
        elif step==3:
            self.close_panel();self.care(TANK_REFILL)
        elif step==4:self.open_panel('archive')
        elif step==5:
            self.finish_tutorial();return
        self.tutorial_step+=1

    def finish_tutorial(self):
        self.tutorial_visible=False;self.tutorial_completed=True;self.close_panel();self.save_player()

    def _sync_runtime(self):
        generation=getattr(self.client,'runtime_generation',0)
        if generation==self.runtime_generation:return
        self.runtime_generation=generation
        self.workspace_auto=False;self.next_step_at=None;self.dialog=None;self.tutorial_visible=False
        self.pending.clear();self.request_records.clear();self.connection_problem=False
        self.scene=self.status=self.verdict=self.pending_verdict=None
        self.view=CameraView(self.client.session_id);self.seen_actions.clear();self.archive_revision=-1
        self.open_panel('recovery')
        self._log(None,getattr(self.client,'runtime_notice','Службы восстановлены.'),'recovery')
        if getattr(self.client,'runtime_status','ready')=='ready':
            self.request(SNAPSHOT_REQUEST);self.request(PROFILE_LIST);self.request(ARCHIVE_LIST)

    def restore_services(self):
        if hasattr(self.client,'recover'):
            self.client.recover(manual=True);self._sync_runtime()

    def receive(self,event,now):
        self._sync_runtime();super().receive(event,now)
        mission=self.mission
        if self.mission_finished:
            self.workspace_auto=False
            key=mission['mission_id']
            if key not in self.mission_records:
                self.mission_records[key]={k:mission[k] for k in ('status','score','yield_units','health','growth','turns')}
                self.save_player();self.result_due=True
            self.tutorial_visible=False

    def advance(self,now):
        self._sync_runtime();super().advance(now)
        if self.mission_finished:self.workspace_auto=False
        if self.result_due and self.panel is None and self.dialog is None and not self.waiting:
            self.open_panel('mission');self.result_due=False
