"""Независимые процессы полива и климата."""

from ..common.event_process import EventProcess
from ..common.protocol import request_fields
from .protocol import (PLANNER, WATER_GUARD, WATER_CHECK, WATER_CHECKED,
                       CLIMATE, CLIMATE_CHECK, CLIMATE_CHECKED)
from .rules import water_instruction, climate_instruction


class WaterGuard(EventProcess):
    def __init__(self, queues_dir, log_level):
        super().__init__("[ДОПУСК ПОЛИВА]", queues_dir, WATER_GUARD, WATER_GUARD, log_level)

    def handle(self, event):
        if event.source == PLANNER and event.operation == WATER_CHECK:
            self.emit(PLANNER, WATER_CHECKED,
                      {**request_fields(event.parameters), "instruction": water_instruction(event.parameters)})


class ClimateControl(EventProcess):
    def __init__(self, queues_dir, log_level):
        super().__init__("[КЛИМАТ]", queues_dir, CLIMATE, CLIMATE, log_level)

    def handle(self, event):
        if event.source == PLANNER and event.operation == CLIMATE_CHECK:
            self.emit(PLANNER, CLIMATE_CHECKED,
                      {**request_fields(event.parameters), "instruction": climate_instruction(event.parameters)})
