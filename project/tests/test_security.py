"""Проверки инвариантов, недопустимых данных и обмена между реальными процессами.

Запуск: python -m unittest discover -s tests -v
"""

from copy import deepcopy
from time import monotonic
import unittest

from src.system.event_types import Event
from src.greenhouse.common.assembly import open_assembly
from src.greenhouse.common.protocol import *
from src.greenhouse.common.simulator import PendingCare
from src.greenhouse.common.world import World
from src.greenhouse.scenarios.fixtures import load_shift
from src.greenhouse.secure.rules import (water_instruction, climate_instruction, safe_plan,
                                         sample_context, validate_passport, passport_from_result)


BASE = load_shift()[0]


def context(age=0, value=20, **updates):
    result = {"profile": deepcopy(BASE), "tick": 5,
              "measurements": {"soil": {"value": value, "measured_tick": 5 - age},
                               "temperature": {"value": 29, "measured_tick": 5}},
              "fan_on": False, "last_dose_tick": None, "manual_litres": 2, "auto_water": False}
    result.update(updates)
    return result


class WaterRulesTests(unittest.TestCase):
    def test_age_zero_and_two_are_allowed(self):
        for age in (0, 1, 2):
            self.assertIsNone(water_instruction(context(age))["refusal"])

    def test_age_three_and_future_are_denied(self):
        for age in (3, -1, 100):
            self.assertEqual(water_instruction(context(age))["refusal"], "stale")

    def test_invalid_values_do_not_water(self):
        for value in (True, False, None, "20", float("nan"), float("inf"), -1, 101):
            self.assertEqual(water_instruction(context(value=value))["refusal"], "stale")

    def test_missing_and_malformed_samples_are_denied(self):
        for samples in (None, {}, {"soil": []}, {"soil": {}}, {"soil": {"value": 20, "measured_tick": True}}):
            self.assertEqual(water_instruction(context(measurements=samples))["refusal"], "stale")

    def test_manual_sample_must_follow_previous_dose(self):
        self.assertEqual(water_instruction(context(age=1, last_dose_tick=4))["refusal"], "sample_already_used")
        self.assertIsNone(water_instruction(context(age=0, last_dose_tick=4))["refusal"])

    def test_invalid_dose(self):
        for litres in (True, 0, -2, 1, 3, 10, "2", float("nan")):
            self.assertEqual(water_instruction(context(manual_litres=litres))["refusal"], "invalid_dose")

    def test_auto_does_not_water_wet_soil(self):
        self.assertEqual(water_instruction(context(value=30, manual_litres=None, auto_water=True))["skip"],
                         "watering_not_needed")

    def test_climate_has_independent_measurement(self):
        data = context(age=100)
        self.assertEqual(water_instruction(data)["refusal"], "stale")
        self.assertEqual(climate_instruction(data), {"step": "climate", "fan_on": True})

    def test_climate_hysteresis(self):
        for temperature, running, target in ((28, False, True), (27, True, True), (27, False, False), (25, True, False)):
            data = context(fan_on=running)
            data["measurements"]["temperature"]["value"] = temperature
            self.assertEqual(climate_instruction(data)["fan_on"], target)

    def test_bad_temperature_does_not_affect_water(self):
        data = context()
        data["measurements"]["temperature"] = {"value": float("nan"), "measured_tick": 5}
        self.assertEqual(climate_instruction(data)["refusal"], "stale_temperature")
        self.assertIsNone(water_instruction(data)["refusal"])


class ExecutionTests(unittest.TestCase):
    def make_world(self, water=5, soil=24, temperature=29):
        return World(BASE, {"water_l": water, "soil_pct": soil, "temp_c": temperature, "fan_on": False}, auto_water=True)

    def finish(self, world, plan=None, request_id="request"):
        world.begin_step(world.tick + 1, {})
        fields = {"session_id": "session", "request_id": request_id, "tick": world.tick}
        pending = PendingCare(fields, deepcopy(BASE), False, 2, True)
        data = sample_context(world, pending)
        canonical = [climate_instruction(data), water_instruction(data)]
        return world.finish_step(request_id, safe_plan(world, pending, canonical if plan is None else plan))

    def test_reserve_boundary(self):
        for initial, expected, accepted in ((2, 2, False), (3, 1, True), (5, 3, True)):
            world = self.make_world(water=initial)
            rows = self.finish(world)
            self.assertEqual(world.state["water_l"], expected)
            self.assertEqual(rows[1]["action"]["accepted"], accepted)

    def test_forged_plan_cannot_water_and_climate_still_runs(self):
        world = self.make_world()
        rows = self.finish(world, [{"step": "climate", "fan_on": True}, {"step": "irrigation", "litres": 10}])
        self.assertEqual(world.state["water_l"], 5)
        self.assertTrue(world.state["fan_on"])
        self.assertEqual(rows[1]["reason"], "invalid_care_plan")

    def test_malformed_or_reordered_plan_has_no_effect(self):
        for plan in (None, {}, [], ["bad"], [{"step": "irrigation"}, {"step": "climate"}]):
            if plan is None:
                plan = "bad"
            world = self.make_world()
            self.finish(world, plan)
            self.assertEqual(world.state["water_l"], 5)
            self.assertFalse(world.state["fan_on"])

    def test_no_second_physical_dose_for_same_id(self):
        world = self.make_world()
        first = world.water_dose("same", 2, None)
        second = world.water_dose("same", 2, None)
        self.assertEqual(first, second)
        self.assertEqual(world.state["water_l"], 3)
        self.assertEqual(world.state["dose_count"], 1)

    def test_rejected_irrigation_does_not_skip_later_climate_step(self):
        world = self.make_world(water=2)
        profile = {**BASE, "ordered_steps": ["irrigation", "climate"]}
        world.begin_step(1, {})
        pending = PendingCare({"session_id": "s", "request_id": "r", "tick": 1}, profile, False, 2, True)
        data = sample_context(world, pending)
        rows = world.finish_step("r", safe_plan(world, pending, [water_instruction(data), climate_instruction(data)]))
        self.assertEqual(rows[0]["reason"], "reserve")
        self.assertTrue(world.state["fan_on"])

    def test_passport_accepts_only_complete_consistent_cycle(self):
        world = self.make_world()
        rows = self.finish(world)
        fields = {"session_id": "session", "request_id": "request", "cycle_id": "request", "tick": 1}
        passport = passport_from_result(fields, BASE, {"steps": rows, "water_l": world.state["water_l"]})
        self.assertIsNone(validate_passport(passport, fields))
        mutations = []
        p = deepcopy(passport); p["consumed_l"] = 0; mutations.append(p)
        p = deepcopy(passport); p["steps"].pop(); mutations.append(p)
        p = deepcopy(passport); p["steps"][1]["action"]["accepted"] = False; mutations.append(p)
        p = deepcopy(passport); p["session_id"] = "foreign"; mutations.append(p)
        p = deepcopy(passport); p["profile_snapshot"]["reserve_l"] = 0; mutations.append(p)
        for p in mutations:
            self.assertIsNotNone(validate_passport(p, fields))


class ProcessIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.assembly = open_assembly("secure")
        cls.client = cls.assembly.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.assembly.__exit__(None, None, None)

    def setUp(self):
        self.client.new_session()
        # Каждый независимый тест начинает новую посадку; обычный возврат её сохраняет.
        self.ask(WORKSPACE_START, SCENARIO_STATUS, reset_workspace=True)
        self.initial_passports = len(self.ask(ARCHIVE_LIST, ARCHIVE_REPLY)["passports"])

    def ask(self, operation, answer, **parameters):
        req = self.client.send(operation, **parameters)
        deadline = monotonic() + 8
        while monotonic() < deadline:
            event = self.client.receive(max(0, deadline - monotonic()))
            if event is not None and event.parameters.get("session_id") == self.client.session_id and (
                    event.parameters.get("request_id") == req and event.operation == answer):
                return event.parameters
        self.fail(f"No response for {operation}: {req}")

    def test_invalid_profiles_are_rejected(self):
        good = {"name": "Тест", "ordered_steps": ["climate", "irrigation"],
                "dry_below_pct": 30, "fan_on_c": 28, "fan_off_c": 25}
        for extra, reason in (({"name": " "}, "invalid_name"),
                              ({"ordered_steps": ["unknown"]}, "invalid_steps"),
                              ({"ordered_steps": ["climate", "climate"]}, "invalid_steps"),
                              ({"fan_off_c": 28}, "invalid_thresholds")):
            result = self.ask(PROFILE_ADD, PRODUCT_REPLY, **{**good, **extra})
            self.assertEqual(result["reason"], reason)
        self.assertTrue(self.ask(PROFILE_ADD, PRODUCT_REPLY, **good)["accepted"])
        self.assertEqual(self.ask(PROFILE_ADD, PRODUCT_REPLY, **good)["reason"], "duplicate_profile")
        self.assertTrue(self.ask(PROFILE_REMOVE, PRODUCT_REPLY, name="Тест")["accepted"])

    def test_cycle_replay_has_one_passport_and_one_dose(self):
        request = "fixed-cycle-id"
        first = self.ask(CYCLE_START, PRODUCT_REPLY, name="Рассада", request_id=request)
        self.assertTrue(first["accepted"], first)
        self.assertEqual((first["consumed_l"], first["water_l"]), (2, 3))
        second = self.ask(CYCLE_START, PRODUCT_REPLY, name="Рассада", request_id=request)
        self.assertEqual(first, second)
        listing = self.ask(ARCHIVE_LIST, ARCHIVE_REPLY)
        self.assertEqual(len(listing["passports"]), self.initial_passports + 1)
        snapshot = self.ask(SNAPSHOT_REQUEST, STATE_SNAPSHOT)
        self.assertEqual((snapshot["water_l"], snapshot["dose_count"], snapshot["tick"]), (3, 1, 1))
        conflict = self.ask(CYCLE_START, PRODUCT_REPLY, name="Экономный", request_id=request)
        self.assertEqual(conflict["reason"], "request_id_reused")

    def test_forbidden_route_does_not_change_equipment(self):
        before = self.ask(SNAPSHOT_REQUEST, STATE_SNAPSHOT)
        denial = self.ask(CARE_PLAN, DIAGNOSTIC, plan=[{"step": "irrigation", "litres": 2}])
        self.assertEqual(denial["reason"], "route_denied")
        after = self.ask(SNAPSHOT_REQUEST, STATE_SNAPSHOT)
        self.assertEqual((before["water_l"], before["revision"]), (after["water_l"], after["revision"]))

    def test_ui_cannot_write_archive_directly(self):
        req = "forbidden-archive"
        self.client._monitor_queue.put(Event(UI, ARCHIVE, ARCHIVE_PUT, {
            "session_id": self.client.session_id, "request_id": req, "tick": 0, "passport": {}}))
        event = self.client.receive(8)
        self.assertIsNotNone(event)
        self.assertEqual(event.parameters["reason"], "route_denied")
        self.assertEqual(len(self.ask(ARCHIVE_LIST, ARCHIVE_REPLY)["passports"]), self.initial_passports)

    def test_manual_bad_dose_is_rejected(self):
        self.assertEqual(self.ask(IRRIGATION_REQUEST, PRODUCT_REPLY, litres=10)["reason"], "invalid_dose")
        self.assertEqual(self.ask(SNAPSHOT_REQUEST, STATE_SNAPSHOT)["water_l"], 5)

    def test_wet_soil_skip_produces_zero_consumption_passport(self):
        for _ in range(2):
            self.assertTrue(self.ask(IRRIGATION_REQUEST, PRODUCT_REPLY, litres=2)["accepted"])
        failed = self.ask(CYCLE_START, PRODUCT_REPLY, name="Рассада")
        # Почва уже влажная, цикл штатно пропускает полив и может получить паспорт.
        self.assertTrue(failed["accepted"])
        self.assertEqual(failed["consumed_l"], 0)
        self.assertEqual(failed["water_l"], 1)

    def test_failed_cycle_has_no_passport(self):
        for _ in range(2):
            self.assertTrue(self.ask(IRRIGATION_REQUEST, PRODUCT_REPLY, litres=2)["accepted"])
        self.assertTrue(self.ask(PROFILE_ADD, PRODUCT_REPLY, name="Проверка резерва",
            ordered_steps=["irrigation", "climate"], dry_below_pct=100, fan_on_c=28, fan_off_c=25)["accepted"])
        failed = self.ask(CYCLE_START, PRODUCT_REPLY, name="Проверка резерва")
        self.assertFalse(failed["accepted"])
        self.assertEqual(failed["reason"], "reserve")
        self.assertEqual(len(failed["steps"]), 2)
        self.assertEqual(len(self.ask(ARCHIVE_LIST, ARCHIVE_REPLY)["passports"]), self.initial_passports)
        self.ask(PROFILE_REMOVE, PRODUCT_REPLY, name="Проверка резерва")


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    multiprocessing.set_start_method("spawn")
    unittest.main()
