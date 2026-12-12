"""Основная игра управляется игроком; автоматика включается отдельно."""
from .practice_session import PracticeSession
from .window_state import readable
from ..common.protocol import GAME_ACTION,IRRIGATION_REQUEST,TANK_REFILL

TUTORIAL=[
    ('Ты управляешь теплицей','Цель — урожай за 24 такта. Полив и ожидание двигают время. Вентилятор и бак переключаются без расхода такта. Автоматика по умолчанию выключена.','Начать'),
    ('Полей растения','Полив выдаст 2 л и продвинет время на один такт. Система проверяет свежесть пробы и резерв, но не выбирает за тебя момент полива.','Полить 2 л'),
    ('Включи вентилятор','Режим вентилятора сохраняется, пока ты сам его не переключишь. Включение не двигает время. Охлаждение произойдёт на следующем такте.','Включить вентилятор'),
    ('Дай пройти времени','«Следующий такт» высушит почву и изменит температуру. Полив и переключение вентилятора сами по себе при ожидании не включатся.','Следующий такт'),
    ('Пополни запас воды','Дольём бак до 10 л. Это не поливает грядки и не продвигает смену. Для полива порцией 2 л требуется сохранить минимум 1 л резерва.','Пополнить бак'),
    ('Продолжай самостоятельно','Обучение выполнило реальные действия. Следи за влажностью 20–65 % и температурой 18–32 °C; вентилятор сейчас включён. Его можно выключить кнопкой справа.','Играть'),
]


class ManualSession(PracticeSession):
    @property
    def waiting(self):return GAME_ACTION in self.pending or super().waiting

    def manual_action(self,action):
        if self.mode!='secure' or not self.can_care():return
        self.workspace_auto=False
        self.request(GAME_ACTION,action=action)

    def care(self,command):
        if command==IRRIGATION_REQUEST and self.mode=='secure':self.manual_action('water')
        else:
            if command==TANK_REFILL:self.workspace_auto=False
            super().care(command)

    def _record_product(self,source,command,data):
        if command==GAME_ACTION:
            labels={'water':'Ручной полив','wait':'Такт без полива','fan_on':'Вентилятор включён','fan_off':'Вентилятор выключен'}
            message=labels.get(data.get('action'),'Ручное действие') if data['accepted'] else 'Действие отклонено: '+readable(data.get('reason'))
            self._log(data['tick'],message,data['request_id'],'manual')
            self.save_player()
        else:super()._record_product(source,command,data)

    def start_tutorial(self):
        if self.mission_finished:
            self.open_panel('mission');self.panel_message='Начни новую посадку для практического обучения.'
        else:super().start_tutorial()

    def tutorial_action(self):
        if self.waiting or self.view.snapshot is None:return
        step=self.tutorial_step
        if step==1:self.manual_action('water')
        elif step==2:self.manual_action('fan_on')
        elif step==3:self.manual_action('wait')
        elif step==4:self.care(TANK_REFILL)
        elif step==5:
            self.finish_tutorial();return
        self.tutorial_step+=1
