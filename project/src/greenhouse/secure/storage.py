"""Локальные данные каждого владельца. Отдельные процессы не читают чужие файлы."""
import json
import os
from pathlib import Path
import shutil
from time import time_ns


class JsonStore:
    def __init__(self, path):
        self.path = Path(path) if path else None
        self.warning = None
        self.backed_up = False

    def load(self, default):
        if self.path is None or not self.path.exists():
            return default
        try:
            if self.path.stat().st_size > 8_000_000:
                raise ValueError('save_too_large')
            data = json.loads(self.path.read_text(encoding='utf-8'))
            if not isinstance(data, dict) or data.get('version') != 2:
                raise ValueError('unknown_save_version')
            return data
        except (OSError, ValueError, UnicodeError):
            self.warning = 'save_recovered'
            try:
                shutil.copy2(self.path, self.path.with_name(self.path.name + f'.broken-{time_ns()}.bak'))
                self.backed_up = True
            except OSError:
                pass
            return default

    def save(self, data):
        if self.path is None:
            return True
        temporary = self.path.with_name(self.path.name + '.tmp')
        try:
            payload = json.dumps({'version':2, **data}, ensure_ascii=False, allow_nan=False, indent=2)
            if len(payload.encode('utf-8')) > 8_000_000:
                raise ValueError('save_too_large')
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if self.warning == 'save_recovered' and not self.backed_up and self.path.exists():
                shutil.copy2(self.path, self.path.with_name(self.path.name + f'.broken-{time_ns()}.bak'))
                self.backed_up = True
            with temporary.open('w', encoding='utf-8') as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
            return True
        except (OSError, ValueError, TypeError):
            self.warning = 'storage_unavailable'
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
            return False
