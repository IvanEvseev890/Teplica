"""Контроль жизненного цикла в родительском процессе, без повторного исполнения команд."""
from collections import deque
from time import monotonic,sleep
from uuid import uuid4

from ..common.assembly import open_assembly
from ..common.protocol import (SNAPSHOT_REQUEST,STATE_SNAPSHOT,SCENARIO_START,SCENARIO_STEP,
    SCENARIO_MANUAL_WATER,WORKSPACE_START,SCENARIO_STATUS,CONTROLLER_REQUESTS,PRODUCT_REPLY,
    ARCHIVE_LIST,ARCHIVE_DELETE,ARCHIVE_REPLY,DIAGNOSTIC,UNKNOWN_OPERATION)


class ResilientClient:
    """При падении или отсутствии ответа возобновляет службы из сохранений.

    Зависшие процессы завершаются ограниченным cleanup сборки. Запрос с неизвестным
    результатом не пересылается заново: новый UI-сеанс перечитывает подтверждённое состояние.
    """
    def __init__(self,mode='secure',*,data_dir=None,request_timeout=12,probe_interval=3):
        self.mode,self.data_dir=mode,data_dir
        self.request_timeout,self.probe_interval=request_timeout,probe_interval
        self.runtime_generation=0;self.runtime_status='starting';self.runtime_notice=''
        self.pending={};self.restarts=deque();self.last_check=0;self.last_probe=monotonic()
        self.context=None;self.client=None;self.components=()

    def __enter__(self):self._start();return self
    def __exit__(self,*args):self._close();self.runtime_status='closed'

    def _start(self):
        context=open_assembly(self.mode,data_dir=self.data_dir)
        client=context.__enter__()
        self.context,self.client=context,client
        self.components=client.runtime_components
        self.pending.clear();self.runtime_status='ready';self.last_probe=monotonic()

    def _close(self):
        context,self.context=self.context,None
        if context is not None:context.__exit__(None,None,None)
        self.client=None;self.components=()

    @property
    def session_id(self):return self.client.session_id if self.client else self.failed_session
    @property
    def product_reply_sources(self):return self.client.product_reply_sources if self.client else frozenset(('profiles','controller'))

    def new_session(self):
        if self.client:self.client.new_session()
        self.pending.clear();self.last_probe=monotonic()

    def send(self,operation,*,tick=0,request_id=None,**parameters):
        request_id=request_id or uuid4().hex
        if not self.client or self.runtime_status!='ready':return request_id
        request_id=self.client.send(operation,tick=tick,request_id=request_id,**parameters)
        answer=(PRODUCT_REPLY if operation in CONTROLLER_REQUESTS else ARCHIVE_REPLY if operation in (ARCHIVE_LIST,ARCHIVE_DELETE)
                else SCENARIO_STATUS if operation in (SCENARIO_START,SCENARIO_STEP,SCENARIO_MANUAL_WATER,WORKSPACE_START)
                else STATE_SNAPSHOT if operation==SNAPSHOT_REQUEST else DIAGNOSTIC if operation==UNKNOWN_OPERATION else None)
        if answer:self.pending[(self.session_id,request_id)]={'answer':answer,'started':monotonic(),'probe':False}
        return request_id

    def recover(self,*,manual=False,reason='service_unavailable'):
        now=monotonic()
        while self.restarts and now-self.restarts[0]>60:self.restarts.popleft()
        if not manual and len(self.restarts)>=3:
            self.runtime_status='failed';self.runtime_notice='Службы повторно недоступны. Нажмите «Восстановить службы».'
            self.failed_session=self.session_id
            self._close();self.runtime_generation+=1
            return False
        if manual:self.restarts.clear()
        self.runtime_status='recovering'
        self.failed_session=self.session_id
        self._close()
        try:
            self._start();self.restarts.append(now);self.runtime_generation+=1
            self.runtime_notice='Службы восстановлены из сохранения. Незавершённый запрос не повторялся; проверьте состояние и архив.'
            return True
        except Exception as error:
            self.runtime_status='failed';self.runtime_generation+=1
            self.runtime_notice=f'Восстановление не удалось: {type(error).__name__}. Можно повторить запуск служб.'
            return False

    def _check(self):
        if self.runtime_status!='ready':return
        now=monotonic()
        if now-self.last_check<.2:return
        self.last_check=now
        if any(not process.is_alive() for process in self.components):
            self.recover(reason='process_exited');return
        if any(now-row['started']>self.request_timeout for row in self.pending.values()):
            self.recover(reason='request_timeout');return
        if not self.pending and now-self.last_probe>self.probe_interval:
            req=self.send(SNAPSHOT_REQUEST)
            self.pending[(self.session_id,req)]['probe']=True
            self.last_probe=now

    def receive(self,timeout=0):
        deadline=monotonic()+timeout
        while True:
            self._check()
            event=self.client.receive(min(.05,max(0,deadline-monotonic())) if timeout else 0) if self.client else None
            if event is not None:
                data=event.parameters
                key=(data.get('session_id'),data.get('request_id')) if isinstance(data,dict) else None
                row=self.pending.get(key)
                if row and (event.operation==row['answer'] or (event.operation==DIAGNOSTIC and data.get('reason')=='route_denied')):
                    self.pending.pop(key,None)
                    if row['probe']:
                        if not timeout:return None
                        continue
                return event
            if not timeout or monotonic()>=deadline:return None
            if self.client is None:sleep(min(.05,max(0,deadline-monotonic())))
