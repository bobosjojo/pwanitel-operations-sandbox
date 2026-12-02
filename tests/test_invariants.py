"""Randomised robustness test.

Random (but seeded, so reproducible) sequences of slider moves, fault toggles,
rain, field dispatches and time jumps are applied to the network. After every
step the invariants that must always hold are checked, and the charts are built
so that no reachable state can crash the UI.
"""
import json
import math
import random
from collections import Counter
from datetime import datetime

import plotly.graph_objects as go
import pytest

from core.faults import FAULT_PROFILES
from core.models import (
    AlarmStatus,
    AlarmType,
    FieldAction,
    PathKind,
    PowerSource,
    SiteStatus,
)
from core.params import ADVANCED, CHOICES, PRIMARY, RAIN_PARAM, ChoiceSpec
from core.state_manager import SandboxError, StateManager
from ui import charts

START = datetime(2026, 11, 30, 2, 0, 0)


def check_invariants(sm: StateManager) -> None:
    st = sm.state

    # One active alarm per (site, type).
    active = [a for a in st.alarms if a.status is AlarmStatus.ACTIVE]
    counts = Counter((a.site_id, a.alarm_type) for a in active)
    assert all(n == 1 for n in counts.values()), counts
    assert len({a.alarm_id for a in st.alarms}) == len(st.alarms)
    for alarm in st.alarms:
        assert (alarm.cleared_at is not None) == (alarm.status is AlarmStatus.CLEARED)
        assert alarm.sla_deadline >= alarm.created_at
        assert alarm.peak_severity.rank >= alarm.severity.rank

    for site in st.sites.values():
        types = {a.alarm_type for a in active if a.site_id == site.id}

        # Status and reachability agree.
        assert (site.status is SiteStatus.DOWN) == (AlarmType.NODE_UNREACHABLE in types), site.id

        # Numbers stay physical.
        power = site.power
        assert 0.0 <= power.battery_soc_pct <= 100.0
        assert 0.0 <= power.generator_fuel_pct <= 100.0
        assert 42.0 - 1e-9 <= site.battery_voltage <= 54.0 + 1e-9
        assert -140.0 <= site.rsl_dbm < 0.0
        assert math.isfinite(site.cable_loss_db) and site.cable_loss_db >= 0.0
        if site.vswr is not None:
            assert 1.0 <= site.vswr <= 99.0
        assert 0.0 <= site.cell_load_pct <= 100.0
        assert site.offered_load_pct >= 0.0

        # Power source is consistent with the plant and the grid.
        if site.grid_ok:
            assert power.source is PowerSource.MAINS
        if power.source is PowerSource.NONE:
            assert site.battery_voltage == pytest.approx(42.0)
            assert not site.radio_on and site.vswr is None and site.tx_power_dbm is None
            assert site.status is SiteStatus.DOWN
        if power.source is PowerSource.GENERATOR:
            assert power.generator_running and power.generator_fuel_pct > 0
        if power.source is PowerSource.BATTERY:
            assert power.battery_soc_pct > 0 and not power.lvd_tripped

        # Alarm presence matches the physical state.
        assert (AlarmType.MAINS_FAIL in types) == (not site.grid_ok)
        if power.source is PowerSource.NONE:
            assert AlarmType.BATTERY_LOW in types
        if site.tx_power_dbm is None and site.radio_on:
            assert AlarmType.LOW_RSL in types  # a transmitter that is off cannot meet coverage

        # Results exist and the level diagram ends on the reported level.
        for result in (site.access_result, site.backhaul_result):
            assert result is not None and result.waterfall
            if not result.tx_disabled:
                assert result.waterfall[-1].level_dbm == pytest.approx(result.rsl_dbm, abs=1e-6) or (
                    result.rsl_dbm == -140.0
                )

    # Availability is a sane percentage and history is ordered.
    assert 0.0 <= sm.network_availability_pct() <= 100.0
    for history in st.history.values():
        times = [s.t for s in history]
        assert times == sorted(times)


def build_charts(sm: StateManager, site_ids=None) -> None:
    for site in sm.state.sites.values():
        if site_ids is not None and site.id not in site_ids:
            continue
        for kind in PathKind:
            result = site.access_result if kind is PathKind.ACCESS else site.backhaul_result
            assert isinstance(charts.link_budget_figure(result, site.path(kind)), go.Figure)
            assert isinstance(charts.history_figure(sm.state.history[site.id], kind), go.Figure)
        assert isinstance(charts.battery_figure(sm.state.history[site.id]), go.Figure)


def random_param(rng: random.Random, sm: StateManager) -> None:
    site_id = rng.choice(sm.site_ids)
    kind = rng.choice(list(PathKind))
    spec = rng.choice([*PRIMARY[kind], *ADVANCED[kind], *CHOICES[kind]])
    if isinstance(spec, ChoiceSpec):
        value = rng.choice(spec.choices)
    else:
        value = rng.choice([
            spec.minimum, spec.maximum,
            round(rng.uniform(spec.minimum, spec.maximum) / spec.step) * spec.step,
        ])
        value = min(max(value, spec.minimum), spec.maximum)
    sm.set_path_param(site_id, kind, spec.name, value)


@pytest.mark.parametrize("seed", range(10))
def test_random_operations_never_break_invariants(seed):
    rng = random.Random(seed)
    sm = StateManager.with_default_network(START, seed=seed)
    check_invariants(sm)

    for step in range(40):
        action = rng.choice(["param", "param", "rain", "inject", "clear", "dispatch", "tick", "tick"])
        site_id = rng.choice(sm.site_ids)
        if action == "param":
            random_param(rng, sm)
        elif action == "rain":
            sm.set_rain_rate(site_id, rng.choice([0.0, 30.0, RAIN_PARAM.maximum, rng.uniform(0, 150)]))
        elif action == "inject":
            sm.inject_fault(site_id, rng.choice(list(FAULT_PROFILES)))
        elif action == "clear":
            sm.clear_fault(site_id, rng.choice(list(FAULT_PROFILES)))
        elif action == "dispatch":
            try:
                sm.start_field_action(site_id, rng.choice(list(FieldAction)))
            except SandboxError:
                pass
        else:
            sm.tick(rng.choice([1, 30, 45, 600, 1800, 3600, 3 * 3600]))
        check_invariants(sm)
        if step % 5 == 0:  # figure construction is the slow part, so sample it
            build_charts(sm, {rng.choice(sm.site_ids)})

    build_charts(sm)
    json.dumps(sm.snapshot())


def test_every_slider_extreme_is_survivable():
    """Each slider at its minimum and maximum, on every site, with every fault active."""
    sm = StateManager.with_default_network(START)
    for site_id in sm.site_ids:
        for fault in FAULT_PROFILES:
            sm.inject_fault(site_id, fault)
    for site_id in sm.site_ids:
        for kind in PathKind:
            for spec in (*PRIMARY[kind], *ADVANCED[kind]):
                for value in (spec.minimum, spec.maximum):
                    sm.set_path_param(site_id, kind, spec.name, value)
                    check_invariants(sm)
            for spec in CHOICES[kind]:
                for value in spec.choices:
                    sm.set_path_param(site_id, kind, spec.name, value)
                    check_invariants(sm)
        for rain in (RAIN_PARAM.minimum, RAIN_PARAM.maximum):
            sm.set_rain_rate(site_id, rain)
            check_invariants(sm)
    build_charts(sm)
    sm.tick(12 * 3600)
    check_invariants(sm)
