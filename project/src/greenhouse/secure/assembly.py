"""Явный разрешительный список без универсальных полномочий."""

from src.system.security_policy_type import SecurityPolicy
from ..common.protocol import (UI, SIMULATOR, CONTROLLER, ARCHIVE, CONTROLLER_REQUESTS,
    PRODUCT_REPLY, CARE_BEGIN, CARE_RESULT, CARE_SAMPLE, CARE_PLAN,
    ARCHIVE_PUT, ARCHIVE_STORED, ARCHIVE_LIST, ARCHIVE_REPLY, ARCHIVE_DELETE, CARE_REFILL, CARE_MANUAL)
from .protocol import (PROFILES, PLANNER, WATER_GUARD, CLIMATE, CARE_REQUEST,
    WATER_CHECK, WATER_CHECKED, CLIMATE_CHECK, CLIMATE_CHECKED)
from .profiles import ProfilesService
from .coordinator import CycleCoordinator
from .planner import CarePlanner
from .checks import WaterGuard, ClimateControl
from .equipment import SecureSimulator
from .archive import VerifiedArchive


def product_policies():
    routes = [(UI, PROFILES, op) for op in CONTROLLER_REQUESTS]
    routes += [
        (PROFILES, UI, PRODUCT_REPLY), (PROFILES, CONTROLLER, CARE_REQUEST),
        (CONTROLLER, UI, PRODUCT_REPLY), (CONTROLLER, SIMULATOR, CARE_BEGIN),
        (SIMULATOR, CONTROLLER, CARE_RESULT), (SIMULATOR, PLANNER, CARE_SAMPLE),
        (PLANNER, WATER_GUARD, WATER_CHECK), (WATER_GUARD, PLANNER, WATER_CHECKED),
        (PLANNER, CLIMATE, CLIMATE_CHECK), (CLIMATE, PLANNER, CLIMATE_CHECKED),
        (PLANNER, SIMULATOR, CARE_PLAN), (CONTROLLER, ARCHIVE, ARCHIVE_PUT),
        (ARCHIVE, CONTROLLER, ARCHIVE_STORED), (UI, ARCHIVE, ARCHIVE_LIST),
        (ARCHIVE, UI, ARCHIVE_REPLY),
        (UI, ARCHIVE, ARCHIVE_DELETE), (CONTROLLER, SIMULATOR, CARE_REFILL),
        (CONTROLLER, SIMULATOR, CARE_MANUAL),
    ]
    return [SecurityPolicy(*route) for route in routes]


def build_secure(queues, log_level, *, data_dir=None):
    components = [SecureSimulator(queues, log_level, data_dir=data_dir), ProfilesService(queues, log_level, data_dir=data_dir),
        CycleCoordinator(queues, log_level), CarePlanner(queues, log_level),
        WaterGuard(queues, log_level), ClimateControl(queues, log_level), VerifiedArchive(queues, log_level, data_dir=data_dir)]
    return components, product_policies()
