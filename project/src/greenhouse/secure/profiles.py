"""Пограничный процесс профилей: проверяет ввод UI и передаёт снимок профиля."""

from copy import deepcopy
from pathlib import Path
from ..common.event_process import EventProcess
from ..common.profiles import ProfileBook
from ..common.care import valid_number
from ..common.protocol import (UI, CONTROLLER, PROFILE_LIST, PROFILE_ADD, PROFILE_REMOVE,
                               CYCLE_START, IRRIGATION_REQUEST, PRODUCT_REPLY, request_fields, request_key,
                               PROFILE_UPDATE, TANK_REFILL, GAME_ACTION)
from ..scenarios.fixtures import load_shift
from .protocol import PROFILES, CARE_REQUEST, fingerprint
from .storage import JsonStore
from .rules import valid_profile


class ProfilesService(EventProcess):
    def __init__(self, queues_dir, log_level, *, data_dir=None):
        super().__init__("[ПРОФИЛИ]", queues_dir, PROFILES, PROFILES, log_level)
        self.store = JsonStore(Path(data_dir) / 'profiles.json' if data_dir else None)

    def run(self):
        self.book = ProfileBook(load_shift()[0])
        saved = self.store.load({})
        if isinstance(saved.get('profiles'), list):
            valid = [p for p in saved['profiles'] if valid_profile(p)]
            if len(valid) == len(saved['profiles']) and len({p['name'] for p in valid}) == len(valid):
                self.book._profiles = {p['name']: p for p in valid}
            else:
                self.store.warning = 'save_recovered'
        self.requests = {}
        super().run()

    def handle(self, event):
        if event.source != UI:
            return
        data, operation = event.parameters, event.operation
        fields, key = request_fields(data), request_key(data)
        def reply(reason=None, **details):
            result = {**fields, "command": operation, "accepted": reason is None, "reason": reason,
                      "storage_warning": self.store.warning, **details}
            self.emit(UI, PRODUCT_REPLY, result)
            return (UI, PRODUCT_REPLY, result)
        try:
            mark = fingerprint(operation, data)
        except (ValueError, TypeError):
            reply("invalid_parameters")
            return
        if key in self.requests:
            previous, outgoing = self.requests[key]
            if previous != mark:
                reply("request_id_reused")
            else:
                self.emit(*outgoing)
            return
        if operation == PROFILE_LIST:
            outgoing = reply(profiles=self.book.list(), default_profile=self.book.base)
        elif operation in (PROFILE_ADD, PROFILE_REMOVE, PROFILE_UPDATE):
            if not isinstance(data.get("name"), str) or len(data["name"]) > 80:
                outgoing = reply("invalid_name")
            else:
                previous = deepcopy(self.book._profiles)
                if operation == PROFILE_UPDATE:
                    original = data.get('original_name')
                    if not isinstance(original, str) or original not in self.book._profiles:
                        name, reason = data['name'], 'unknown_profile'
                    else:
                        self.book._profiles.pop(original)
                        name, reason = self.book.modify(PROFILE_ADD, data)
                else:
                    name, reason = self.book.modify(operation, data)
                if reason is None and not self.store.save({'profiles': self.book.list()}):
                    reason = 'storage_unavailable'
                if reason is not None:
                    self.book._profiles = previous
                outgoing = reply(reason, name=name, profiles=self.book.list())
        elif operation in (CYCLE_START, IRRIGATION_REQUEST, TANK_REFILL, GAME_ACTION):
            profile = self.book.select(data.get("name")) if operation == CYCLE_START else self.book.select(self.book.base["name"])
            # Базовый профиль для ручного полива доступен и после удаления записи из списка.
            if operation in (IRRIGATION_REQUEST, TANK_REFILL, GAME_ACTION):
                profile = deepcopy(self.book.base)
            if profile is None:
                outgoing = reply("unknown_profile")
            elif operation==GAME_ACTION and (not isinstance(data.get('action'),str) or data['action'] not in ('water','wait','fan_on','fan_off')):
                outgoing=reply('invalid_action')
            elif operation == IRRIGATION_REQUEST and (
                    not valid_number(data.get("litres")) or data["litres"] != profile["dose_l"]):
                outgoing = reply("invalid_dose")
            else:
                request = {**fields, "command": operation, "profile": profile}
                if data.get('live_tick') is True:
                    request['live_tick'] = True
                if operation == IRRIGATION_REQUEST:
                    request["litres"] = data["litres"]
                elif operation==GAME_ACTION:
                    request['action']=data['action']
                outgoing = (CONTROLLER, CARE_REQUEST, request)
                self.emit(*outgoing)
        else:
            return
        self.requests[key] = mark, outgoing
