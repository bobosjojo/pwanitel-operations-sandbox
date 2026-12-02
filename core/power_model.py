"""-48 V DC power plant model (rectifiers, VRLA battery bank, diesel genset).

The battery is a 24-cell lead-acid string. Terminal voltage follows a
piecewise-linear discharge curve per cell, so a loaded 100 Ah bank starts near
51 V and falls past the 44 V alarm to the 42 V low-voltage disconnect (LVD).
The model deliberately ignores Peukert capacity loss and temperature.
"""
from __future__ import annotations

import dataclasses

from .models import PowerPlant, PowerSource
from .thresholds import (
    CHARGE_PCT_PER_H,
    FLOAT_V_PER_CELL,
    GEN_BURN_PCT_PER_H,
)

# (state of charge %, volts per cell) at a moderate discharge rate.
_CELL_CURVE = (
    (0.0, 1.75), (5.0, 1.80), (10.0, 1.86), (15.0, 1.90), (20.0, 1.93),
    (30.0, 1.96), (40.0, 1.99), (50.0, 2.01), (60.0, 2.03), (70.0, 2.05),
    (80.0, 2.07), (90.0, 2.09), (100.0, 2.12),
)
_LVD_V_PER_CELL = _CELL_CURVE[0][1]


def cell_voltage(soc_pct: float) -> float:
    """Per-cell terminal voltage under discharge at the given state of charge."""
    s = min(max(soc_pct, 0.0), 100.0)
    for (s0, v0), (s1, v1) in zip(_CELL_CURVE, _CELL_CURVE[1:]):
        if s <= s1:
            return v0 + (v1 - v0) * (s - s0) / (s1 - s0)
    return _CELL_CURVE[-1][1]


def battery_terminal_voltage(soc_pct: float, cells: int = 24) -> float:
    return cells * cell_voltage(soc_pct)


def resolve_source(power: PowerPlant, grid_ok: bool) -> PowerSource:
    """Pick the active source: mains, then generator, then battery, else dead."""
    if grid_ok:
        return PowerSource.MAINS
    if power.generator_present and power.generator_running and power.generator_fuel_pct > 0:
        return PowerSource.GENERATOR
    if power.lvd_tripped or power.battery_soc_pct <= 0.0:
        return PowerSource.NONE
    return PowerSource.BATTERY


def bus_voltage(power: PowerPlant) -> float:
    """DC bus voltage as reported by the rectifier controller."""
    if power.source in (PowerSource.MAINS, PowerSource.GENERATOR):
        return power.battery_cells * FLOAT_V_PER_CELL
    if power.source is PowerSource.NONE:
        return power.battery_cells * _LVD_V_PER_CELL  # held at the LVD threshold
    return battery_terminal_voltage(power.battery_soc_pct, power.battery_cells)


def _discharge(power: PowerPlant, dt_s: float) -> bool:
    """Draw the load from the battery for ``dt_s``. Returns True if LVD just opened."""
    if power.lvd_tripped:
        return False
    volts = battery_terminal_voltage(power.battery_soc_pct, power.battery_cells)
    current_a = power.load_w / volts                     # constant-power load
    dsoc = current_a * (dt_s / 3600.0) / power.battery_capacity_ah * 100.0
    power.battery_soc_pct = max(0.0, power.battery_soc_pct - dsoc)
    if power.battery_soc_pct <= 0.0:
        power.lvd_tripped = True
        return True
    return False


def step(power: PowerPlant, grid_ok: bool, dt_s: float) -> list[str]:
    """Advance the plant by ``dt_s`` seconds. Returns messages worth logging."""
    messages: list[str] = []

    if grid_ok and power.generator_running:
        power.generator_running = False
        messages.append("Mains restored, generator transferred off")

    ac_available = grid_ok
    if (
        not grid_ok
        and power.generator_present
        and power.generator_running
        and power.generator_fuel_pct > 0
    ):
        ac_available = True
        power.generator_fuel_pct = max(
            0.0, power.generator_fuel_pct - GEN_BURN_PCT_PER_H * dt_s / 3600.0
        )
        if power.generator_fuel_pct <= 0.0:
            power.generator_running = False
            messages.append("Generator stopped: fuel exhausted")

    if ac_available:
        power.lvd_tripped = False
        power.battery_soc_pct = min(
            100.0, power.battery_soc_pct + CHARGE_PCT_PER_H * dt_s / 3600.0
        )
    elif _discharge(power, dt_s):
        messages.append("Battery exhausted: low-voltage disconnect opened, site de-energised")
    return messages


def estimate_autonomy_hours(power: PowerPlant, limit_h: float = 48.0) -> float:
    """Hours until LVD if the battery carried the load from its current state."""
    sim = dataclasses.replace(power, lvd_tripped=False)
    hours, dt = 0.0, 60.0
    while sim.battery_soc_pct > 0.0 and hours < limit_h:
        _discharge(sim, dt)
        hours += dt / 3600.0
    return hours
