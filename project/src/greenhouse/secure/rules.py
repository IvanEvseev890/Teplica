"""Небольшие чистые проверки на границах доменов; не меняют физический мир."""

from copy import deepcopy

from ..common.care import fresh, plan_fan, soil_readiness, valid_number
from ..common.world import Measurement


def measurement(data, channel):
    """Неполная или искажённая проба означает отсутствие пригодного измерения."""
    samples = data.get("measurements")
    sample = samples.get(channel) if isinstance(samples, dict) else None
    if not isinstance(sample, dict):
        return None
    return Measurement(sample.get("value"), sample.get("measured_tick"))


def valid_profile(profile):
    """Настраиваемы только имя, порядок и три порога. Физические ограничения фиксированы."""
    if not isinstance(profile, dict):
        return False
    fixed = {"capacity_l": 10, "reserve_l": 1, "dose_l": 2, "dose_gain_pp": 12,
             "cooling_per_tick_c": 1, "max_sample_age_ticks": 2}
    steps = profile.get("ordered_steps")
    return (isinstance(profile.get("name"), str) and 0 < len(profile["name"].strip()) <= 80
            and all(valid_number(profile.get(k)) and profile[k] == v for k, v in fixed.items())
            and all(valid_number(profile.get(k)) for k in ("dry_below_pct", "fan_off_c", "fan_on_c"))
            and 0 <= profile["dry_below_pct"] <= 100 and profile["fan_off_c"] < profile["fan_on_c"]
            and isinstance(steps, list) and 0 < len(steps) <= 2
            and all(isinstance(s, str) and s in ("climate", "irrigation") for s in steps)
            and len(steps) == len(set(steps)))


def water_instruction(data):
    """Одинаковые ограничения для ручного и автоматического запроса."""
    instruction = {"step": "irrigation"}
    profile, tick = data.get("profile"), data.get("tick")
    if (not valid_profile(profile) or type(tick) is not int or tick < 0
            or type(data.get("auto_water")) is not bool
            or (data.get("last_dose_tick") is not None and type(data["last_dose_tick"]) is not int)):
        return {**instruction, "refusal": "invalid_parameters"}
    manual = data.get("manual_litres")
    if manual is None and not data["auto_water"]:
        return {**instruction, "skip": "watering_not_needed"}
    dose = profile["dose_l"] if manual is None else manual
    sample = measurement(data, "soil")
    reason = soil_readiness(sample, tick, profile)
    if reason is None and (not valid_number(dose) or dose != profile["dose_l"]):
        reason = "invalid_dose"
    # Проверяется до условия «почва уже влажная», чтобы ручной повтор явно отказал.
    if reason is None and data["last_dose_tick"] is not None and sample.measured_tick <= data["last_dose_tick"]:
        reason = "sample_already_used"
    if reason is None and manual is None and sample.value >= profile["dry_below_pct"]:
        return {**instruction, "skip": "watering_not_needed"}
    return {**instruction, "litres": dose, "refusal": reason}


def climate_instruction(data):
    profile, tick = data.get("profile"), data.get("tick")
    if not valid_profile(profile) or type(tick) is not int or tick < 0 or type(data.get("fan_on")) is not bool:
        return {"step": "climate", "refusal": "invalid_parameters"}
    sample = measurement(data, "temperature")
    if not fresh(sample, tick, profile):
        return {"step": "climate", "refusal": "stale_temperature"}
    return {"step": "climate", "fan_on": plan_fan(sample, tick, profile, data["fan_on"])}


def sample_context(world, pending):
    return {**pending.fields, "profile": pending.profile,
            "measurements": world.snapshot()["measurements"],
            "fan_on": world.state["fan_on"], "last_dose_tick": world.last_dose_tick,
            "manual_litres": pending.manual_litres, "auto_water": pending.auto_water}


def safe_plan(world, pending, plan):
    """Последний барьер: перепроверить предложение планировщика по собственному состоянию.

    При порче одного шага независимый климат всё равно обрабатывается.
    Отсутствующий/лишний/переставленный шаг не превращается в действие по умолчанию.
    """
    context = sample_context(world, pending)
    steps = pending.profile["ordered_steps"]
    if (not isinstance(plan, list) or not all(isinstance(row, dict) for row in plan)
            or [row.get("step") for row in plan] != steps):
        return [{"step": step, "refusal": "invalid_care_plan"} for step in steps]
    checked = []
    for step, row in zip(steps, plan):
        expected = water_instruction(context) if step == "irrigation" else climate_instruction(context)
        if row == expected:
            checked.append(expected)
        elif step == "irrigation":
            checked.append({"step": step, "litres": pending.profile["dose_l"],
                            "refusal": "invalid_care_plan"})
        else:
            checked.append({"step": step, "refusal": "invalid_care_plan"})
    return checked


def validate_passport(passport, fields):
    """Архив принимает только согласованные полные результаты, а не произвольный JSON."""
    if not isinstance(passport, dict):
        return "invalid_passport"
    try:
        profile = passport["profile_snapshot"]
        rows = passport["steps"]
        if (not valid_profile(profile) or passport["session_id"] != fields["session_id"]
                or passport["cycle_id"] != fields["request_id"]
                or passport["cycle_id"] != fields["cycle_id"]
                or type(passport["finished_tick"]) is not int
                or passport["finished_tick"] != fields["tick"]
                or passport["profile_name"] != profile["name"]
                or not isinstance(rows, list) or not rows
                or [r["step"] for r in rows] != profile["ordered_steps"]):
            return "incomplete_cycle"
        total = 0
        for index, row in enumerate(rows):
            if type(row["step_index"]) is not int or row["step_index"] != index:
                return "incomplete_cycle"
            action = row["action"]
            if row["status"] == "skipped":
                expected_reason = {"climate": "fan_unchanged", "irrigation": "watering_not_needed"}[row["step"]]
                if action is not None or row["reason"] != expected_reason:
                    return "incomplete_cycle"
            elif row["status"] == "confirmed":
                if not isinstance(action, dict) or action.get("accepted") is not True or action.get("reason") is not None:
                    return "unconfirmed_action"
                if row["reason"] is not None or type(action.get("effect_id")) is not int or action["effect_id"] <= 0:
                    return "unconfirmed_action"
                if action["action"] == "water_dose" and row["step"] == "irrigation":
                    issued = action["actual_litres"]
                    if (not valid_number(issued) or issued != profile["dose_l"]
                            or action["before"]["water_l"] - action["after"]["water_l"] != issued
                            or action["after"]["water_l"] < profile["reserve_l"]):
                        return "invalid_consumption"
                    total += issued
                elif action["action"] != "fan_set" or row["step"] != "climate":
                    return "unconfirmed_action"
            else:
                return "incomplete_cycle"
        if (not valid_number(passport["consumed_l"]) or total != passport["consumed_l"]
                or not valid_number(passport["water_l"])
                or not 0 <= passport["water_l"] <= profile["capacity_l"]):
            return "invalid_consumption"
        water_actions = [r["action"] for r in rows if isinstance(r["action"], dict)
                         and r["action"].get("action") == "water_dose"]
        if water_actions and water_actions[-1]["after"]["water_l"] != passport["water_l"]:
            return "invalid_consumption"
    except (KeyError, TypeError, ValueError, IndexError):
        return "invalid_passport"
    return None


def passport_from_result(fields, profile, data):
    rows = deepcopy(data["steps"])
    return {"session_id": fields["session_id"], "cycle_id": fields["cycle_id"],
            "finished_tick": fields["tick"], "profile_name": profile["name"],
            "profile_snapshot": deepcopy(profile), "steps": rows,
            "consumed_l": sum((r.get("action") or {}).get("actual_litres", 0) for r in rows),
            "water_l": data["water_l"]}
