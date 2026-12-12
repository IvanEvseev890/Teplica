"""Проверить полный цикл окна Pygame без вмешательства в рабочий стол.

python tools/smoke_gui.py — запускает настоящий run_window в SDL dummy и закрывает через QUIT.
"""
import multiprocessing
import os
from pathlib import Path
import sys
from threading import Timer
from tempfile import TemporaryDirectory

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
os.environ['SDL_VIDEODRIVER']='dummy'
os.environ['PYGAME_HIDE_SUPPORT_PROMPT']='1'


def main():
    import pygame
    from src.greenhouse.secure.runtime import ResilientClient
    from src.greenhouse.ui.pygame_app import run_window
    with TemporaryDirectory() as folder, ResilientClient(data_dir=folder) as client:
        timer=Timer(3,lambda:pygame.event.post(pygame.event.Event(pygame.QUIT)))
        timer.start()
        try:
            code=run_window(client,'secure',data_dir=folder)
        finally:
            timer.cancel()
            timer.join()
    print(f'Pygame run_window event loop: exit={code}; SDL dummy; closed by QUIT')
    return code


if __name__=='__main__':
    multiprocessing.freeze_support()
    multiprocessing.set_start_method('spawn')
    raise SystemExit(main())
