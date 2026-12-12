"""Состояния запроса: ожидает оборудование → ожидает архив → ответ.

Ни профили, ни расчёт климата/полива здесь не хранятся и не выполняются.
"""

from copy import deepcopy

from ..common.event_process import EventProcess
from ..common.protocol import (UI, CONTROLLER, SIMULATOR, ARCHIVE, CARE_BEGIN, CARE_RESULT,
    ARCHIVE_PUT, ARCHIVE_STORED, PRODUCT_REPLY, CYCLE_START, IRRIGATION_REQUEST, request_fields, request_key,
    TANK_REFILL, CARE_REFILL, GAME_ACTION, CARE_MANUAL)
from .protocol import PROFILES, CARE_REQUEST, fingerprint
from .rules import passport_from_result, validate_passport


class CycleCoordinator(EventProcess):
    def __init__(self, queues_dir, log_level):
        super().__init__("[ЦИКЛ]", queues_dir, CONTROLLER, CONTROLLER, log_level)

    def run(self):
        self.pending = None
        self.replies = {}
        super().run()

    def _reply(self, fields, command, reason=None, **summary):
        result = {**fields, "command": command, "accepted": reason is None, "reason": reason, **summary}
        self.emit(UI, PRODUCT_REPLY, result)
        return result

    def handle(self, event):
        data = event.parameters
        fields, key = request_fields(data), request_key(data)
        if event.source == PROFILES and event.operation == CARE_REQUEST:
            mark = fingerprint(CARE_REQUEST, data)
            if key in self.replies:
                previous, reply = self.replies[key]
                if previous == mark:
                    self.emit(UI, PRODUCT_REPLY, reply)
                else:
                    self._reply(fields, data["command"], "request_id_reused")
                return
            if self.pending is not None:
                if self.pending["key"] != key:
                    result = self._reply(fields, data["command"], "controller_busy")
                    self.replies[key] = mark, result
                elif self.pending["mark"] != mark:
                    self._reply(fields, data["command"], "request_id_reused")
                return
            self.pending = {"key": key, "mark": mark, "command": data["command"],
                            "profile": deepcopy(data["profile"]), "passport": None}
            request = {**fields, "profile": deepcopy(data["profile"])}
            if data.get('live_tick') is True:
                request['live_tick'] = True
            if data["command"] == CYCLE_START:
                request["cycle_id"] = fields["request_id"]
            elif data["command"] == IRRIGATION_REQUEST:
                request["litres"] = data["litres"]
            elif data['command']==GAME_ACTION:
                request['action']=data['action']
            operation=CARE_REFILL if data['command']==TANK_REFILL else CARE_MANUAL if data['command']==GAME_ACTION else CARE_BEGIN
            self.emit(SIMULATOR,operation,request)
            return
        pending = self.pending
        if pending is None or pending["key"] != key:
            return
        if event.source == SIMULATOR and event.operation == CARE_RESULT and pending["passport"] is None:
            if data.get("reason") is not None:
                self._complete(fields, data["reason"])
                return
            if pending['command']==GAME_ACTION:
                self._complete(fields,action=data['action'],water_l=data['water_l'],temp_c=data['temp_c'],
                    fan_on=data['fan_on'],consumed_l=data['consumed_l'])
                return
            if pending['command'] == TANK_REFILL:
                self._complete(fields, water_l=data['water_l'], refilled_l=data['refilled_l'])
                return
            if pending["command"] == IRRIGATION_REQUEST:
                rows = data.get("steps", [])
                row = next((r for r in rows if r.get("step") == "irrigation"), None)
                reason = "missing_irrigation_result" if row is None else row["reason"]
                self._complete(fields, reason, steps=rows, water_l=data["water_l"],
                               consumed_l=sum((r.get("action") or {}).get("actual_litres", 0) for r in rows))
            else:
                if data.get("cycle_id") != key[1]:
                    self._complete(fields, "incomplete_cycle")
                    return
                fields["cycle_id"] = data["cycle_id"]
                passport = passport_from_result(fields, pending["profile"], data)
                reason = validate_passport(passport, fields)
                if reason is not None:
                    refusal = next((r["reason"] for r in data["steps"] if r["status"] == "refused"), reason)
                    self._complete(fields, refusal, steps=data["steps"], water_l=data["water_l"])
                    return
                pending["passport"] = passport
                self.emit(ARCHIVE, ARCHIVE_PUT, {**fields, "passport": passport})
        elif event.source == ARCHIVE and event.operation == ARCHIVE_STORED and pending["passport"] is not None:
            reason = data.get("reason")
            if reason is None and data.get("passport") != pending["passport"]:
                reason = "archive_mismatch"
            passport = pending["passport"]
            self._complete(fields, reason, passport=data.get("passport"), cycle_id=passport["cycle_id"],
                           profile_name=passport["profile_name"], steps=passport["steps"],
                           water_l=passport["water_l"], consumed_l=passport["consumed_l"])

    def _complete(self, fields, reason=None, **summary):
        pending = self.pending
        self.pending = None
        result = self._reply(fields, pending["command"], reason, **summary)
        self.replies[pending["key"]] = pending["mark"], result
