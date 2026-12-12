"""Дополнительные контракты: все сообщения передаются как Event через монитор."""

PROFILES = "profiles"
PLANNER = "planner"
WATER_GUARD = "water_guard"
CLIMATE = "climate"
CARE_REQUEST = "care_request"
WATER_CHECK = "water_check"
WATER_CHECKED = "water_checked"
CLIMATE_CHECK = "climate_check"
CLIMATE_CHECKED = "climate_checked"


def fingerprint(operation, data):
    """ID нельзя повторно использовать для другой операции или другого тела."""
    import json
    return json.dumps([operation, {k: v for k, v in data.items() if k != "audit_route"}],
                      sort_keys=True, ensure_ascii=False, allow_nan=False)
