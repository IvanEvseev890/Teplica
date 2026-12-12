"""Проверенный архив с идемпотентной записью и обнаружением конфликта паспорта."""

from copy import deepcopy
from pathlib import Path

from ..common.archive import PassportArchive
from ..common.protocol import (UI, CONTROLLER, ARCHIVE_LIST, ARCHIVE_PUT, ARCHIVE_REPLY,
                               ARCHIVE_STORED, request_fields, ARCHIVE_DELETE, request_key)
from .rules import validate_passport
from .storage import JsonStore
from .protocol import fingerprint


class VerifiedArchive(PassportArchive):
    def __init__(self, queues_dir, log_level, *, data_dir=None):
        super().__init__(queues_dir, log_level, writer=CONTROLLER)
        self.store = JsonStore(Path(data_dir) / 'archive.json' if data_dir else None)

    def run(self):
        self.passports, self.deleted, self.mutations, self.revision = {}, set(), {}, 0
        saved = self.store.load({})
        rows = saved.get('passports', [])
        if not isinstance(rows, list):
            rows = []; self.store.warning = 'save_recovered'
        for passport in rows:
            if not isinstance(passport, dict):
                self.store.warning = 'save_recovered'; continue
            fields = {'session_id': passport.get('session_id'), 'request_id': passport.get('cycle_id'),
                      'cycle_id': passport.get('cycle_id'), 'tick': passport.get('finished_tick')}
            if all(isinstance(fields[k], str) and fields[k] for k in ('session_id','request_id')) and validate_passport(passport, fields) is None:
                self.passports[(fields['session_id'], fields['cycle_id'])] = passport
            else:
                self.store.warning = 'save_recovered'
        for pair in saved.get('deleted', []) if isinstance(saved.get('deleted', []), list) else []:
            if isinstance(pair, list) and len(pair) == 2 and all(isinstance(v,str) for v in pair):
                self.deleted.add(tuple(pair))
        for key in self.deleted:
            self.passports.pop(key, None)
        from ..common.event_process import EventProcess
        EventProcess.run(self)

    def _save(self):
        return self.store.save({'passports': list(self.passports.values()), 'deleted': sorted(self.deleted)})

    def _list(self, fields, **details):
        self.emit(UI, ARCHIVE_REPLY, {**fields, 'passports': deepcopy(list(self.passports.values())),
                  'archive_revision': self.revision, 'storage_warning': self.store.warning, **details})

    def handle(self, event):
        data, fields = event.parameters, request_fields(event.parameters)
        if event.source == UI and event.operation == ARCHIVE_LIST:
            # Как в исходном стенде, архив доступен до закрытия приложения.
            self._list(fields)
        elif event.source == UI and event.operation == ARCHIVE_DELETE:
            session, cycle = data.get('passport_session_id'), data.get('cycle_id')
            key = request_key(fields)
            try:
                mark = fingerprint(ARCHIVE_DELETE, data)
            except (TypeError, ValueError):
                self._list(fields, command=ARCHIVE_DELETE, accepted=False, reason='invalid_parameters'); return
            reason = None
            if key in self.mutations:
                previous, reason = self.mutations[key]
                if previous != mark: reason = 'request_id_reused'
            elif not all(isinstance(value,str) and value for value in (session,cycle)):
                reason = 'invalid_passport'
            else:
                target = session, cycle
                if target not in self.passports:
                    reason = 'passport_not_found'
                else:
                    removed = self.passports.pop(target)
                    self.deleted.add(target)
                    if not self._save():
                        self.passports[target] = removed; self.deleted.remove(target)
                        reason = 'storage_unavailable'
                    else:
                        self.revision += 1
                self.mutations[key] = mark, reason
            if key not in self.mutations:
                self.mutations[key] = mark, reason
            self._list(fields, command=ARCHIVE_DELETE, accepted=reason is None, reason=reason)
        elif event.source == CONTROLLER and event.operation == ARCHIVE_PUT:
            fields["cycle_id"] = data.get("cycle_id")
            passport = data.get("passport")
            reason = validate_passport(passport, fields)
            key = fields["session_id"], fields["cycle_id"]
            if reason is None and key in self.deleted:
                reason = 'passport_deleted'
            if reason is None and key in self.passports and self.passports[key] != passport:
                reason = "passport_conflict"
            if reason is None:
                if key not in self.passports:
                    self.passports[key] = deepcopy(passport)
                    if not self._save():
                        self.passports.pop(key); reason = 'storage_unavailable'
                    else:
                        self.revision += 1
            self.emit(CONTROLLER, ARCHIVE_STORED, {**fields, "accepted": reason is None,
                      "reason": reason, "passport": deepcopy(self.passports.get(key)) if reason is None else None})
