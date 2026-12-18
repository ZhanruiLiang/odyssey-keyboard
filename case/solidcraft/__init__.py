"""Parametric SolidCraft (.sc) case & palm-rest generator and verification package."""

from .gates import check_design
from .generator import (
    CASE_PARAMETERS,
    KEY_PARAMETER_NAMES,
    build_solidcraft_commands,
    export_design,
    find_solidcraft_cli,
    next_timestamped_sc_path,
)
from .preflight import (
    SOLIDCRAFT_REQ,
    advanced_settings,
    generator_defaults,
    header_room_gap,
    openings_gap,
    resolve_latest_sc_path,
    run_check_case,
    run_stage_case,
    slope_rise,
)

__all__ = [
    'CASE_PARAMETERS',
    'KEY_PARAMETER_NAMES',
    'SOLIDCRAFT_REQ',
    'advanced_settings',
    'build_solidcraft_commands',
    'check_design',
    'export_design',
    'find_solidcraft_cli',
    'generator_defaults',
    'header_room_gap',
    'next_timestamped_sc_path',
    'openings_gap',
    'resolve_latest_sc_path',
    'run_check_case',
    'run_stage_case',
    'slope_rise',
]
