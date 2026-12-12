"""Планировщик собирает независимые ответы, не владеет оборудованием и архивом."""

from ..common.event_process import EventProcess
from ..common.protocol import CARE_SAMPLE, CARE_PLAN, SIMULATOR, request_fields, request_key
from .protocol import (PLANNER, WATER_GUARD, WATER_CHECK, WATER_CHECKED,
                       CLIMATE, CLIMATE_CHECK, CLIMATE_CHECKED)


class CarePlanner(EventProcess):
    def __init__(self, queues_dir, log_level):
        super().__init__("[ПЛАН]", queues_dir, PLANNER, PLANNER, log_level)

    def run(self):
        self.pending = {}
        super().run()

    def handle(self, event):
        data, fields = event.parameters, request_fields(event.parameters)
        key = (*request_key(fields), fields["tick"])
        if event.source == SIMULATOR and event.operation == CARE_SAMPLE:
            if key in self.pending:
                return
            steps = data["profile"]["ordered_steps"]
            self.pending[key] = (fields, steps, {})
            if "irrigation" in steps:
                self.emit(WATER_GUARD, WATER_CHECK, data)
            if "climate" in steps:
                self.emit(CLIMATE, CLIMATE_CHECK, data)
        elif key in self.pending:
            fields, steps, answers = self.pending[key]
            step = {(WATER_GUARD, WATER_CHECKED): "irrigation",
                    (CLIMATE, CLIMATE_CHECKED): "climate"}.get((event.source, event.operation))
            if step not in steps or step in answers:
                return
            instruction = data.get("instruction")
            if not isinstance(instruction, dict) or instruction.get("step") != step:
                return
            answers[step] = instruction
            if all(step in answers for step in steps):
                self.emit(SIMULATOR, CARE_PLAN, {**fields, "plan": [answers[step] for step in steps]})
                del self.pending[key]
