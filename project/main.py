"""Выбор режима запуска. Окно Pygame открывается только в оконном режиме."""

import argparse
import multiprocessing
from pathlib import Path

from src.greenhouse.common.assembly import open_assembly


def main(argv=None):
    """Разобрать аргументы и запустить выбранную сборку с оконным или безоконным клиентом."""
    parser = argparse.ArgumentParser(description="Стенд «Автономная смена»")
    reference = Path(__file__).resolve().parent / "src/greenhouse/reference/assembly.py"
    modes = ("starter", "secure", "reference") if reference.is_file() else ("starter", "secure")
    parser.add_argument("--mode", choices=modes, default="secure")
    parser.add_argument("--headless", action="store_true", help="проверить обмен без окна")
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--scenario", help="открыть сцену или прогнать all в безоконном режиме")
    actions.add_argument("--commands", type=Path, help="выполнить операции профилей и ухода из файла JSON")
    args = parser.parse_args(argv)
    if (args.scenario == "all" or args.commands) and not args.headless:
        parser.error("--scenario all и --commands требуют --headless")
    if args.headless:
        from src.greenhouse.ui.headless import run_commands, run_headless, run_scenarios

        with open_assembly(args.mode) as client:
            if args.scenario:
                return run_scenarios(client, args.mode, args.scenario)
            if args.commands:
                return run_commands(client, args.commands)
            return run_headless(client, args.mode)

    from src.greenhouse.ui.pygame_app import run_window
    from src.greenhouse.ui.window_state import SCENES
    if args.scenario is not None and args.scenario not in SCENES:
        parser.error("неизвестная сцена")
    data_dir = Path(__file__).resolve().parent / "data" if args.mode == "secure" else None
    from src.greenhouse.secure.app_lock import application_lock, AlreadyRunning
    from src.greenhouse.secure.runtime import ResilientClient
    try:
        with application_lock(data_dir):
            factory=ResilientClient(args.mode,data_dir=data_dir) if args.mode=='secure' else open_assembly(args.mode)
            with factory as client:
                return run_window(client, args.mode, args.scenario, data_dir=data_dir)
    except AlreadyRunning:
        print("Игра уже запущена. Переключитесь в её окно или закройте его перед повторным запуском.")
        return 2
    except OSError as error:
        print(f"Не удалось открыть сохранение. Проверьте права на папку data: {error}")
        return 1


if __name__ == "__main__":
    # При spawn дочерний процесс импортирует модули. Этот блок запускает только родитель.
    multiprocessing.freeze_support()
    multiprocessing.set_start_method("spawn")
    raise SystemExit(main())
