"""Сохранить кадры настоящего Pygame-пульта с событиями работающих процессов.

python tools/capture_demo.py --output evidence/screenshots
По умолчанию используется SDL dummy: окно не мешает пользователю.
"""

import argparse
import json
import multiprocessing
import os
from pathlib import Path
import sys
from time import monotonic, sleep
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=ROOT / "evidence/screenshots")
    parser.add_argument("--visible", action="store_true")
    args = parser.parse_args()
    if not args.visible:
        os.environ["SDL_VIDEODRIVER"] = "dummy"
    import pygame
    from src.greenhouse.secure.runtime import ResilientClient
    from src.greenhouse.common.protocol import CYCLE_START, UNKNOWN_OPERATION, TANK_REFILL, IRRIGATION_REQUEST
    from src.greenhouse.ui.camera import CameraRenderer
    from src.greenhouse.ui.pygame_app import draw_window
    from src.greenhouse.ui.manual_session import ManualSession as WindowSession
    from src.greenhouse.ui.widgets import WINDOW_SIZE

    args.output.mkdir(parents=True, exist_ok=True)
    pygame.display.init()
    pygame.font.init()
    screen = pygame.display.set_mode(WINDOW_SIZE)
    pygame.display.set_caption("Проверка защищённой теплицы")
    renderer, fonts, records = CameraRenderer(), {}, []
    with TemporaryDirectory() as folder, ResilientClient(data_dir=folder) as client:
        session = WindowSession(client, "secure")

        def drain_until_ready():
            deadline = monotonic() + 10
            while monotonic() < deadline:
                pygame.event.pump()
                event = client.receive(0.02)
                if event is not None:
                    session.receive(event, monotonic())
                if not session.pending and session.view.snapshot is not None:
                    return
            raise TimeoutError(f"UI did not finish: {session.pending}")

        def capture(name, delay=0):
            now = monotonic() + delay
            draw_window(screen, session, renderer, fonts, now)
            pygame.display.flip()
            pygame.image.save(screen, str(args.output / f"{name}.png"))
            records.append({"file": f"{name}.png", "session_id": client.session_id,
                            'panel':session.panel,'tutorial_step':session.tutorial_step if session.tutorial_visible else None,
                            'runtime_generation':client.runtime_generation,'runtime_notice':client.runtime_notice,
                            "snapshot": session.view.snapshot, "verdict": session.verdict,
                            "journal": [entry.__dict__ for entry in session.journal]})

        drain_until_ready()
        capture("00_workspace")
        session.open_panel('automation');capture('40_optional_automation');session.close_panel()
        session.care(CYCLE_START)
        drain_until_ready()
        capture("01_confirmed_cycle", .1)
        session.open_panel("archive")
        drain_until_ready()
        session.selected_passport = 0
        capture("02_archive", 1.2)
        session.delete_passport()
        capture('04_delete_confirmation',1.2)
        session.confirm_dialog()
        drain_until_ready()
        capture('05_archive_after_delete',1.2)
        session.close_panel()
        session.open_panel('profiles')
        drain_until_ready()
        session.start_profile_form(edit=True)
        capture('06_edit_profile',1.2)
        session.close_panel()
        session.open_panel('help')
        capture('07_help',1.2)
        session.close_panel()
        session.request(UNKNOWN_OPERATION)
        drain_until_ready()
        session.open_panel("journal")
        capture("03_route_denied", 1.2)
        session.close_panel()
        session.open_panel('practice');capture('35_practice_menu');session.close_panel()
        solutions={
            'water':[('water',False),('watering_not_needed',False)],
            'heat':[('watering_not_needed',True)]*4+[('watering_not_needed',False)],
            'reserve':[('reserve',True)],'sensor':[('stale',True),('stale',True),('water',True)],
            'manual_stale':[('stale',False)],'repeat_sample':[('water',False),('sample_already_used',False)]}
        for scenario in ("water", "heat", "reserve", "sensor", "manual_stale", "repeat_sample"):
            session.select_scene(scenario)
            drain_until_ready()
            while not session.status["finished"]:
                water,fan=solutions[scenario][session.status['tick']]
                session.choose('water',water);session.choose('fan',fan)
                if scenario=='reserve':capture('36_practice_decision')
                session.apply_decision()
                drain_until_ready()
                capture(f"{scenario}_tick{session.status['tick']}", .08)
                if not session.status['finished']:session.acknowledge()
            session.open_panel("result")
            capture(f"{scenario}_result", 1.4)
            session.close_panel()
        assert len(session.passed_trials) == 6
        session.open_panel("summary")
        capture("all_scenarios_passed", 1.4)
        session.close_panel();session.select_scene('manual_stale');drain_until_ready()
        session.choose('water','water');session.choose('fan',False);session.apply_decision();drain_until_ready()
        assert not session.verdict['passed'] and session.verdict['system_passed']
        session.open_panel('result');capture('37_wrong_decision',1.2)
        session.close_panel();session.select_scene(None);drain_until_ready()
        # Демонстрация урожая начинается с новой посадки: все 24 такта выполняются вручную.
        session.new_shift();drain_until_ready()
        assert session.mission['turns']==0
        session.start_tutorial();capture('30_tutorial');session.finish_tutorial()
        fan_captured=False;wait_captured=False
        while not session.mission_finished:
            state=session.view.snapshot
            if state['temp_c']>=28 and not state['fan_on']:
                session.manual_action('fan_on');drain_until_ready()
                if not fan_captured:capture('38_manual_fan_on',1.2);fan_captured=True
            elif state['temp_c']<=25 and state['fan_on']:
                session.manual_action('fan_off');drain_until_ready()
            if session.view.snapshot['water_l']<4:
                session.care(TANK_REFILL);drain_until_ready()
            move='water' if session.view.snapshot['soil_pct']<30 else 'wait'
            session.manual_action(move);drain_until_ready()
            turn=session.mission['turns']
            if move=='wait' and not wait_captured:capture('39_manual_wait',1.2);wait_captured=True
            if turn in (6,13,20):capture(f'31_crop_turn{turn}',1.2)
        assert session.mission['status']=='won'
        session.advance(monotonic());session.open_panel('mission');capture('32_harvest',1.2)
        session.close_panel()
        worker=next(p for p in client.components if p.__class__.__name__=='CycleCoordinator')
        worker.terminate();worker.join(2);client.last_check=0;client.receive();session.advance(monotonic());drain_until_ready()
        capture('33_recovered',1.2)
        assert session.mission['status']=='won' and session.mission['turns']==24
        session.close_panel();session.new_shift();drain_until_ready()
        for turn in range(24):
            if session.mission_finished:break
            session.manual_action('wait');drain_until_ready()
        assert session.mission['status']=='lost'
        session.open_panel('mission');capture('34_crop_loss',1.2)
    pygame.quit()
    (args.output / "frames.json").write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved {len(records)} actual Pygame frames; 6/6 scenarios passed")
    return 0


if __name__ == "__main__":
    multiprocessing.freeze_support()
    multiprocessing.set_start_method("spawn")
    raise SystemExit(main())
