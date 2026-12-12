"""Один экземпляр оконной игры на папку сохранения, блокировка снимается ОС."""
from contextlib import contextmanager
import os
from pathlib import Path


class AlreadyRunning(Exception):
    pass


@contextmanager
def application_lock(data_dir):
    if data_dir is None:
        yield
        return
    path=Path(data_dir)/'.instance.lock'
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('a+b') as handle:
        if handle.tell()==0:
            handle.write(b'0');handle.flush()
        handle.seek(0)
        try:
            if os.name=='nt':
                import msvcrt
                msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError as error:
            raise AlreadyRunning from error
        try:
            yield
        finally:
            handle.seek(0)
            if os.name=='nt':
                msvcrt.locking(handle.fileno(),msvcrt.LK_UNLCK,1)
            else:
                fcntl.flock(handle.fileno(),fcntl.LOCK_UN)
