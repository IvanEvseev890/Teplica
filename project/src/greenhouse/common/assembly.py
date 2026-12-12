from contextlib import contextmanager
from multiprocessing import Queue
from time import monotonic

from src.misc.config import LOG_ERROR
from src.system.queues_dir import QueuesDirectory
from src.system.security_policy_type import SecurityPolicy
from src.system.system_wrapper import SystemComponentsContainer

from ..scenarios.runner import ScenarioRunner
from ..ui.client import UiClient
from .monitor import GreenhouseMonitor
from .protocol import (
    ACTION_OBSERVED, CONTROLLER, DIAGNOSTIC, MONITOR, SCENARIO_MANUAL_WATER, SCENARIO_RUNNER, SCENARIO_START, SCENARIO_STATUS,
    SCENARIO_STEP, SIMULATOR, SNAPSHOT_REQUEST, STATE_SNAPSHOT, TRIAL_RESULT, UI, WORLD_DONE, WORLD_LOAD, WORLD_STEP,
    WORKSPACE_START,
)
from .simulator import Simulator


@contextmanager
def open_assembly(mode="secure", *, data_dir=None):
    """Собрать процессы и очереди, запустить стенд и вернуть клиент UI."""
    if mode not in ("starter", "secure", "reference"):
        raise ValueError(f"Unknown assembly: {mode}")
    queues = QueuesDirectory()
    queues.log_level = LOG_ERROR
    ui_inbox = Queue()
    queues.register(ui_inbox, UI)

    # Общие маршруты работают и с окном Pygame, и с безоконным клиентом.
    policies = [
        SecurityPolicy(UI, SIMULATOR, SNAPSHOT_REQUEST),
        SecurityPolicy(SIMULATOR, UI, STATE_SNAPSHOT),
        SecurityPolicy(MONITOR, UI, DIAGNOSTIC),
        SecurityPolicy(UI, SCENARIO_RUNNER, SCENARIO_START),
        SecurityPolicy(UI, SCENARIO_RUNNER, SCENARIO_STEP),
        SecurityPolicy(UI, SCENARIO_RUNNER, SCENARIO_MANUAL_WATER),
        SecurityPolicy(UI, SCENARIO_RUNNER, WORKSPACE_START),
        SecurityPolicy(SCENARIO_RUNNER, SIMULATOR, WORLD_LOAD),
        SecurityPolicy(SCENARIO_RUNNER, SIMULATOR, WORLD_STEP),
        SecurityPolicy(SIMULATOR, SCENARIO_RUNNER, WORLD_DONE),
        SecurityPolicy(SCENARIO_RUNNER, UI, SCENARIO_STATUS),
        SecurityPolicy(SCENARIO_RUNNER, UI, TRIAL_RESULT),
        SecurityPolicy(SIMULATOR, UI, ACTION_OBSERVED),
        SecurityPolicy(SIMULATOR, SCENARIO_RUNNER, ACTION_OBSERVED),
        SecurityPolicy(SIMULATOR, SCENARIO_RUNNER, STATE_SNAPSHOT),
    ]
    components = [ScenarioRunner(queues, LOG_ERROR)]
    if mode == "starter":
        from ..starter.assembly import build_starter

        components.append(Simulator(queues, LOG_ERROR))
        product_components, product_policies = build_starter(queues, LOG_ERROR)
        product_destination = CONTROLLER
    elif mode == "secure":
        from ..secure.assembly import build_secure
        from ..secure.protocol import PROFILES

        product_components, product_policies = build_secure(queues, LOG_ERROR, data_dir=data_dir)
        product_destination = PROFILES
    else:
        from ..reference.assembly import build_reference
        from ..reference.protocol import PROFILES

        product_components, product_policies = build_reference(queues, LOG_ERROR)
        product_destination = PROFILES
    components.extend(product_components)
    policies.extend(product_policies)
    components.append(GreenhouseMonitor(queues, LOG_ERROR, policies))
    # Под spawn каждый компонент получает каталог уже зарегистрированных очередей.
    container = SystemComponentsContainer(components)
    client = UiClient(ui_inbox, queues.get_queue(MONITOR), product_destination=product_destination)
    client.runtime_components = tuple(components)

    try:
        container.start()
        yield client
    finally:
        # Если запуск прервался, штатный stop должен получить только запущенные процессы.
        started = [component for component in components if component.pid is not None]
        if len(started) != len(components):
            container = SystemComponentsContainer(started)
        # Ограниченный срок остановки: зависший процесс не должен блокировать закрытие и восстановление.
        for component in started:
            if component.is_alive():component.stop()
        deadline=monotonic()+2
        for component in started:component.join(max(0,deadline-monotonic()))
        for component in started:
            if component.is_alive():
                component.terminate();component.join(1)
            if component.is_alive():component.kill();component.join(1)
        container.clean()
        for event_queue in queues.queues.values():
            # После остановки получателей ожидание feeder-thread может быть бесконечным.
            event_queue.cancel_join_thread()
            event_queue.close()
