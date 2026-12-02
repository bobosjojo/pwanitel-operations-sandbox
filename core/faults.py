"""Fault injection profiles and field resolution actions (Department 1)."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from .models import FaultType, FieldAction, PathKind


@dataclass(frozen=True)
class FaultEffects:
    """RF consequences of the faults active on one radio path."""

    extra_feeder_loss_db: float = 0.0
    gamma_fault: float = 0.0               # added reflection at the antenna end
    pointing_hpbw_fraction: float = 0.0    # dish offset as a fraction of its beamwidth


NO_EFFECTS = FaultEffects()


@dataclass(frozen=True)
class FaultProfile:
    fault: FaultType
    label: str
    summary: str
    path: PathKind | None          # radio path the fault degrades (None = power)
    effects: FaultEffects = NO_EFFECTS


FAULT_PROFILES: dict[FaultType, FaultProfile] = {
    FaultType.WATER_INGRESS: FaultProfile(
        FaultType.WATER_INGRESS,
        "Water ingress in feeder",
        "A flooded connector at the antenna end reflects most of the power: VSWR rises "
        "and radiated power drops.",
        PathKind.ACCESS,
        # |G| 0.85 alone is roughly a 12:1 mismatch; wet dielectric adds 2 dB of loss.
        FaultEffects(extra_feeder_loss_db=2.0, gamma_fault=0.85),
    ),
    FaultType.MAINS_FAIL: FaultProfile(
        FaultType.MAINS_FAIL,
        "Commercial mains failure",
        "The site switches to battery. Voltage falls until a generator starts or mains return.",
        None,
    ),
    FaultType.MW_MISALIGNMENT: FaultProfile(
        FaultType.MW_MISALIGNMENT,
        "Microwave dish misalignment",
        "The dish is knocked off boresight by one beamwidth, costing about 12 dB of signal.",
        PathKind.BACKHAUL,
        FaultEffects(pointing_hpbw_fraction=1.0),
    ),
}


def fault_effects(faults: Iterable[FaultType], path: PathKind) -> FaultEffects:
    """Combine the effects of every active fault that targets ``path``."""
    loss = gamma = frac = 0.0
    for fault in faults:
        profile = FAULT_PROFILES[fault]
        if profile.path is path:
            loss += profile.effects.extra_feeder_loss_db
            gamma += profile.effects.gamma_fault
            frac += profile.effects.pointing_hpbw_fraction
    return FaultEffects(loss, gamma, frac)


@dataclass(frozen=True)
class FieldActionSpec:
    action: FieldAction
    label: str
    description: str
    eta_minutes: float        # simulated travel + repair time
    target_fault: FaultType
    clears_fault: bool        # False: mitigates only (utility must restore mains)


FIELD_ACTIONS: dict[FieldAction, FieldActionSpec] = {
    FieldAction.REPLACE_JUMPER: FieldActionSpec(
        FieldAction.REPLACE_JUMPER,
        "Replace jumper and weatherproof connector",
        "Climb the tower, swap the jumper and wrap the connector in self-amalgamating tape.",
        60.0,
        FaultType.WATER_INGRESS,
        True,
    ),
    FieldAction.START_GENERATOR: FieldActionSpec(
        FieldAction.START_GENERATOR,
        "Refuel and start backup generator",
        "Bring diesel to site and start the genset. Rectifiers recharge the battery; "
        "the mains outage itself is KPLC's to fix.",
        45.0,
        FaultType.MAINS_FAIL,
        False,
    ),
    FieldAction.REALIGN_DISH: FieldActionSpec(
        FieldAction.REALIGN_DISH,
        "Re-align microwave dish",
        "Rig up, loosen the mount and peak the dish on the far-end RSL.",
        120.0,
        FaultType.MW_MISALIGNMENT,
        True,
    ),
}
