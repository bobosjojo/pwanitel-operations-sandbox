"""End-to-end state transitions through the StateManager (no Streamlit)."""
import json
from datetime import datetime, timedelta

import pytest

from core import power_model
from core.models import (
    AlarmStatus,
    AlarmType,
    Department,
    FaultType,
    FieldAction,
    MaintenanceWindow,
    PathKind,
    PowerSource,
    Severity,
    SiteStatus,
    WorkOrderStatus,
)
from core.sla import RESPONSE_SLA
from core.state_manager import ActionNotAllowed, ActionNotApplicable, StateManager
from core.thresholds import BATTERY_LOW_V, MAX_REAL_DT_S

START = datetime(2026, 11, 30, 2, 0, 0)


def make() -> StateManager:
    return StateManager.with_default_network(START)


def alarm_types(sm: StateManager, site_id: str) -> dict[AlarmType, Severity]:
    return {a.alarm_type: a.severity for a in sm.active_alarms(site_id)}


# --------------------------------------------------------------------------- #
# Baseline
# --------------------------------------------------------------------------- #
def test_healthy_network_is_quiet():
    sm = make()
    assert sm.active_alarms() == []
    assert all(s.status is SiteStatus.UP for s in sm.state.sites.values())
    assert all(s.power.source is PowerSource.MAINS for s in sm.state.sites.values())
    assert sm.network_availability_pct() == 100.0
    sm.tick(6 * 3600)  # six simulated hours of nothing happening
    assert sm.active_alarms() == []
    assert sm.network_availability_pct() == 100.0


def test_telemetry_mirrors_contract_fields():
    site = make().site("MSA-01")
    assert site.ip_address == "10.77.1.1"
    assert site.tx_power_dbm == 43.0
    assert site.cable_loss_db == pytest.approx(site.access_result.feeder_loss_db)
    assert 1.0 <= site.vswr < 1.5
    assert site.battery_voltage == pytest.approx(54.0)
    assert -92 < site.rsl_dbm < -85
    assert site.has_active_mw is False
    assert site.status is SiteStatus.UP


# --------------------------------------------------------------------------- #
# Water ingress and the field fix
# --------------------------------------------------------------------------- #
def test_water_ingress_raises_structured_alarms_and_clears():
    sm = make()
    assert sm.inject_fault("MSA-02", FaultType.WATER_INGRESS) is True
    assert sm.inject_fault("MSA-02", FaultType.WATER_INGRESS) is False  # already active
    types = alarm_types(sm, "MSA-02")
    assert types[AlarmType.VSWR_HIGH] is Severity.MAJOR
    assert types[AlarmType.LOW_RSL] is Severity.MINOR
    assert sm.site("MSA-02").status is SiteStatus.DEGRADED
    assert sm.site("MSA-02").vswr > 2.0

    alarm = sm.active_alarms("MSA-02")[0]
    assert alarm.alarm_id.startswith("ALM-")
    assert alarm.site_id == "MSA-02"
    assert alarm.source_dept is Department.FIELD_TRANSMISSION
    assert alarm.acknowledged is False
    assert alarm.status is AlarmStatus.ACTIVE
    assert alarm.sla_deadline - alarm.created_at == RESPONSE_SLA[alarm.severity]
    assert alarm.during_mw is False

    assert sm.clear_fault("MSA-02", FaultType.WATER_INGRESS)
    assert sm.active_alarms("MSA-02") == []
    assert sm.site("MSA-02").status is SiteStatus.UP
    cleared = [a for a in sm.state.alarms if a.status is AlarmStatus.CLEARED]
    assert len(cleared) == 2 and all(a.cleared_at == START for a in cleared)


def test_other_sites_are_unaffected_by_a_local_fault():
    sm = make()
    sm.inject_fault("MSA-02", FaultType.WATER_INGRESS)
    assert sm.active_alarms("MSA-01") == []
    assert sm.site("MSA-01").status is SiteStatus.UP


def test_field_action_lands_after_its_eta():
    sm = make()
    sm.inject_fault("MSA-01", FaultType.WATER_INGRESS)
    work_order = sm.start_field_action("MSA-01", FieldAction.REPLACE_JUMPER)
    assert work_order.completes_at - work_order.created_at == timedelta(minutes=60)

    sm.tick(59 * 60)
    assert FaultType.WATER_INGRESS in sm.site("MSA-01").faults
    assert sm.site("MSA-01").status is SiteStatus.DEGRADED
    offer = sm.available_field_actions("MSA-01")[0]
    assert offer.work_order is not None and not offer.enabled

    sm.tick(2 * 60)
    assert FaultType.WATER_INGRESS not in sm.site("MSA-01").faults
    assert sm.active_alarms("MSA-01") == []
    assert work_order.status is WorkOrderStatus.COMPLETED
    kinds = [e.kind for e in sm.state.event_log]
    assert "FIELD_ACTION_STARTED" in kinds and "FIELD_ACTION_COMPLETED" in kinds


def test_field_action_validation():
    sm = make()
    with pytest.raises(ActionNotApplicable):
        sm.start_field_action("MSA-01", FieldAction.REPLACE_JUMPER)  # nothing wrong
    sm.inject_fault("MSA-01", FaultType.WATER_INGRESS)
    sm.start_field_action("MSA-01", FieldAction.REPLACE_JUMPER)
    with pytest.raises(ActionNotAllowed):
        sm.start_field_action("MSA-01", FieldAction.REPLACE_JUMPER)  # already under way


def test_dispatch_gate_blocks_unticketed_work():
    sm = make()
    sm.dispatch_check = lambda site_id: False
    sm.inject_fault("MSA-01", FaultType.WATER_INGRESS)
    offer = sm.available_field_actions("MSA-01")[0]
    assert not offer.enabled and "dispatched" in offer.reason
    with pytest.raises(ActionNotAllowed):
        sm.start_field_action("MSA-01", FieldAction.REPLACE_JUMPER)
    sm.dispatch_check = lambda site_id: site_id == "MSA-01"
    sm.start_field_action("MSA-01", FieldAction.REPLACE_JUMPER)


def test_pa_protection_takes_the_sector_off_air():
    # A remote radio unit on the tower (no feeder) sees the full antenna-end mismatch.
    # Behind a normal feeder the radio-port VSWR can never exceed about 3:1.
    sm = make()
    sm.set_path_param("MSA-01", PathKind.ACCESS, "feeder_length_m", 0.0)
    sm.set_path_param("MSA-01", PathKind.ACCESS, "connector_loss_db", 0.0)
    sm.inject_fault("MSA-01", FaultType.WATER_INGRESS)
    site = sm.site("MSA-01")
    assert site.tx_power_dbm is None
    assert site.rsl_dbm == -140.0
    types = alarm_types(sm, "MSA-01")
    assert types[AlarmType.VSWR_HIGH] is Severity.CRITICAL
    assert types[AlarmType.LOW_RSL] is Severity.CRITICAL
    assert "Transmitter disabled" in next(
        a.description for a in sm.active_alarms("MSA-01") if a.alarm_type is AlarmType.VSWR_HIGH
    )
    assert site.status is SiteStatus.DEGRADED  # one sector, backhaul still up


# --------------------------------------------------------------------------- #
# Power: mains failure, battery, generator
# --------------------------------------------------------------------------- #
def test_battery_curve_is_monotonic_and_hits_the_thresholds():
    volts = [power_model.battery_terminal_voltage(s) for s in range(0, 101)]
    assert volts == sorted(volts)
    assert volts[0] == pytest.approx(42.0)       # LVD
    assert volts[100] == pytest.approx(50.88)
    assert power_model.battery_terminal_voltage(10) > BATTERY_LOW_V > power_model.battery_terminal_voltage(5)


def test_mains_failure_runs_the_battery_down_to_site_outage():
    sm = make()
    site = sm.site("MSA-04")
    sm.inject_fault("MSA-04", FaultType.MAINS_FAIL)

    assert site.power.source is PowerSource.BATTERY
    assert alarm_types(sm, "MSA-04") == {AlarmType.MAINS_FAIL: Severity.MAJOR}
    assert site.status is SiteStatus.UP  # on battery, still serving

    start_voltage = site.battery_voltage
    low_at = down_at = None
    previous = start_voltage
    for minute in range(1, 240):
        sm.tick(60)
        assert site.battery_voltage <= previous + 1e-9  # never recovers while discharging
        previous = site.battery_voltage
        if low_at is None and AlarmType.BATTERY_LOW in alarm_types(sm, "MSA-04"):
            low_at = minute
            assert site.battery_voltage < BATTERY_LOW_V
            assert site.status is SiteStatus.DEGRADED
        if site.status is SiteStatus.DOWN:
            down_at = minute
            break

    assert low_at is not None and down_at is not None
    assert 130 < low_at < 150            # roughly 2h20 on an 80 Ah / 1.5 kW site
    assert 0 < down_at - low_at < 20     # battery-low gives only a short warning
    assert site.power.source is PowerSource.NONE
    assert site.battery_voltage == pytest.approx(42.0)
    assert site.vswr is None and site.tx_power_dbm is None
    types = alarm_types(sm, "MSA-04")
    assert types[AlarmType.NODE_UNREACHABLE] is Severity.CRITICAL
    assert types[AlarmType.BATTERY_LOW] is Severity.CRITICAL
    assert AlarmType.VSWR_HIGH not in types and AlarmType.LOW_RSL not in types
    unreachable = next(a for a in sm.active_alarms("MSA-04") if a.alarm_type is AlarmType.NODE_UNREACHABLE)
    assert unreachable.source_dept is Department.CENTRAL_NOC


def test_generator_restores_a_dead_site_but_mains_alarm_remains():
    sm = make()
    site = sm.site("MSA-04")
    sm.inject_fault("MSA-04", FaultType.MAINS_FAIL)
    while site.status is not SiteStatus.DOWN:
        sm.tick(60)

    work_order = sm.start_field_action("MSA-04", FieldAction.START_GENERATOR)
    sm.tick(44 * 60)
    assert site.status is SiteStatus.DOWN
    sm.tick(2 * 60)

    assert work_order.status is WorkOrderStatus.COMPLETED
    assert site.power.generator_running and site.power.generator_fuel_pct > 99
    assert site.power.source is PowerSource.GENERATOR
    assert site.status is SiteStatus.UP
    assert site.battery_voltage == pytest.approx(54.0)
    # Service is restored, but the utility outage is still open (now minor).
    assert alarm_types(sm, "MSA-04") == {AlarmType.MAINS_FAIL: Severity.MINOR}

    soc_before = site.power.battery_soc_pct
    sm.tick(30 * 60)
    assert site.power.battery_soc_pct > soc_before          # recharging
    assert site.power.generator_fuel_pct < 100.0            # burning diesel

    sm.clear_fault("MSA-04", FaultType.MAINS_FAIL, reason="KPLC restored supply")
    assert site.power.source is PowerSource.MAINS
    assert sm.active_alarms("MSA-04") == []
    sm.tick(60)
    assert site.power.generator_running is False            # ATS shut it down


def test_generator_running_out_of_fuel_puts_the_site_back_on_battery():
    sm = make()
    site = sm.site("MSA-02")
    sm.inject_fault("MSA-02", FaultType.MAINS_FAIL)
    site.power.generator_running = True
    site.power.generator_fuel_pct = 0.5          # 7.5 minutes at 4 %/h
    sm.tick(60)
    assert site.power.source is PowerSource.GENERATOR
    sm.tick(10 * 60)
    assert site.power.generator_running is False
    assert site.power.source is PowerSource.BATTERY
    assert any("fuel exhausted" in e.message for e in sm.state.event_log)
    assert alarm_types(sm, "MSA-02")[AlarmType.MAINS_FAIL] is Severity.MAJOR


def test_autonomy_estimate_matches_simulation():
    sm = make()
    site = sm.site("MSA-03")
    predicted_h = power_model.estimate_autonomy_hours(site.power)
    sm.inject_fault("MSA-03", FaultType.MAINS_FAIL)
    while site.status is not SiteStatus.DOWN:
        sm.tick(60)
    actual_h = (sm.state.sim_time - START).total_seconds() / 3600
    assert actual_h == pytest.approx(predicted_h, abs=0.05)


# --------------------------------------------------------------------------- #
# Microwave: misalignment, rain, link down
# --------------------------------------------------------------------------- #
def test_misalignment_alone_is_a_minor_alarm_and_service_continues():
    sm = make()
    for site_id in sm.site_ids:
        sm.inject_fault(site_id, FaultType.MW_MISALIGNMENT)
        assert alarm_types(sm, site_id) == {AlarmType.MW_RSL_LOW: Severity.MINOR}
        assert sm.site(site_id).status is SiteStatus.UP


def test_rain_on_a_misaligned_hop_escalates_to_link_down_and_back():
    sm = make()
    site = sm.site("MSA-03")
    sm.inject_fault("MSA-03", FaultType.MW_MISALIGNMENT)
    assert alarm_types(sm, "MSA-03") == {AlarmType.MW_RSL_LOW: Severity.MINOR}

    sm.set_rain_rate("MSA-03", 50.0)
    assert alarm_types(sm, "MSA-03") == {AlarmType.MW_RSL_LOW: Severity.MAJOR}
    assert site.status is SiteStatus.DEGRADED

    sm.set_rain_rate("MSA-03", 100.0)
    types = alarm_types(sm, "MSA-03")
    assert types[AlarmType.MW_RSL_LOW] is Severity.CRITICAL
    assert types[AlarmType.NODE_UNREACHABLE] is Severity.CRITICAL
    assert site.status is SiteStatus.DOWN
    assert site.backhaul_result.fade_margin_db < 0

    sm.set_rain_rate("MSA-03", 0.0)
    assert alarm_types(sm, "MSA-03") == {AlarmType.MW_RSL_LOW: Severity.MINOR}
    assert site.status is SiteStatus.UP

    alarm = next(a for a in sm.state.alarms if a.alarm_type is AlarmType.MW_RSL_LOW)
    assert alarm.peak_severity is Severity.CRITICAL
    assert sum(e.kind == "ALARM_REGRADED" for e in sm.state.event_log) >= 3


def test_escalation_tightens_the_response_clock():
    sm = make()
    sm.inject_fault("MSA-02", FaultType.MW_MISALIGNMENT)
    alarm = sm.active_alarms("MSA-02")[0]
    assert alarm.sla_deadline == START + timedelta(hours=2)          # minor
    sm.set_rain_rate("MSA-02", 50.0)                                 # major
    assert alarm.severity is Severity.MAJOR
    assert alarm.sla_deadline == START + timedelta(minutes=30)


def test_realigning_the_dish_clears_the_fault_and_the_alarm():
    sm = make()
    sm.set_path_param("MSA-01", PathKind.BACKHAUL, "pointing_offset_deg", 3.0)
    sm.inject_fault("MSA-01", FaultType.MW_MISALIGNMENT)
    sm.start_field_action("MSA-01", FieldAction.REALIGN_DISH)
    sm.tick(121 * 60)
    assert sm.site("MSA-01").backhaul.pointing_offset_deg == 0.0
    assert sm.active_alarms("MSA-01") == []


# --------------------------------------------------------------------------- #
# Cross-department cascade
# --------------------------------------------------------------------------- #
def test_a_site_outage_pushes_load_onto_neighbours():
    sm = make()
    sm.inject_fault("MSA-03", FaultType.MW_MISALIGNMENT)
    sm.set_rain_rate("MSA-03", 100.0)
    assert sm.site("MSA-03").status is SiteStatus.DOWN

    share = 55.0 / 3  # MSA-03 has three live neighbours
    assert sm.site("MSA-03").cell_load_pct == 0.0
    assert sm.site("MSA-01").offered_load_pct == pytest.approx(62.0 + share)
    assert sm.site("MSA-02").offered_load_pct == pytest.approx(48.0 + share)
    assert sm.site("MSA-04").offered_load_pct == pytest.approx(40.0 + share)

    sm.set_rain_rate("MSA-03", 0.0)
    assert sm.site("MSA-01").offered_load_pct == pytest.approx(62.0)


def test_load_is_capped_at_full_capacity():
    sm = make()
    for site_id in ("MSA-02", "MSA-03", "MSA-04"):
        sm.inject_fault(site_id, FaultType.MW_MISALIGNMENT)
        sm.set_rain_rate(site_id, 150.0)
    site = sm.site("MSA-01")
    assert site.offered_load_pct > 100.0
    assert site.cell_load_pct == 100.0


# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #
def test_changing_transmit_power_moves_rsrp_one_for_one():
    sm = make()
    before = sm.site("MSA-01").rsl_dbm
    sm.set_path_param("MSA-01", PathKind.ACCESS, "tx_power_dbm", 37.0)
    assert sm.site("MSA-01").rsl_dbm == pytest.approx(before - 6.0, abs=1e-9)
    assert sm.site("MSA-01").tx_power_dbm == 37.0


def test_a_big_enough_power_cut_raises_a_coverage_alarm():
    sm = make()
    sm.set_path_param("MSA-01", PathKind.ACCESS, "tx_power_dbm", 33.0)
    assert alarm_types(sm, "MSA-01") == {AlarmType.LOW_RSL: Severity.MINOR}


def test_parameter_validation():
    sm = make()
    with pytest.raises(ValueError):
        sm.set_path_param("MSA-01", PathKind.ACCESS, "tx_power_dbm", 80.0)
    with pytest.raises(ValueError):
        sm.set_path_param("MSA-01", PathKind.ACCESS, "rx_threshold_dbm", -70.0)  # not editable
    with pytest.raises(ValueError):
        sm.set_path_param("MSA-01", PathKind.ACCESS, "freq_ghz", 5.0)            # not a listed band
    with pytest.raises(ValueError):
        sm.set_rain_rate("MSA-01", 500.0)
    with pytest.raises(KeyError):
        sm.set_path_param("MSA-99", PathKind.ACCESS, "tx_power_dbm", 40.0)
    sm.set_path_param("MSA-01", PathKind.ACCESS, "freq_ghz", 2.6)
    assert sm.site("MSA-01").access.freq_ghz == 2.6


# --------------------------------------------------------------------------- #
# Clock, bookkeeping, persistence
# --------------------------------------------------------------------------- #
def test_realtime_clock_scales_pauses_and_caps():
    sm = make()
    assert sm.advance_realtime(100.0) == 0.0                 # first call only primes the clock
    assert sm.advance_realtime(101.0) == 60.0                # 1 s real = 60 s simulated
    assert sm.state.sim_time == START + timedelta(seconds=60)
    sm.set_running(False)
    assert sm.advance_realtime(150.0) == 0.0
    sm.set_running(True)
    assert sm.advance_realtime(151.0) == 60.0                # no catch-up for the paused period
    assert sm.advance_realtime(900.0) == MAX_REAL_DT_S * 60  # a sleeping tab cannot skip hours
    with pytest.raises(ValueError):
        sm.set_time_scale(0)


def test_availability_is_time_weighted():
    sm = make()
    sm.inject_fault("MSA-04", FaultType.MAINS_FAIL)
    while sm.site("MSA-04").status is not SiteStatus.DOWN:
        sm.tick(30)
    sm.tick(600)
    st = sm.state
    assert 0 < st.down_seconds["MSA-04"] <= 630
    assert sm.network_availability_pct() == pytest.approx(
        100.0 * (1.0 - st.down_seconds["MSA-04"] / (4 * st.elapsed_s))
    )
    assert sm.network_availability_pct() < 100.0
    assert sm.kpis()["sites_down"] == 1


def test_kpis_count_alarms_by_severity():
    sm = make()
    sm.inject_fault("MSA-02", FaultType.WATER_INGRESS)   # major + minor
    sm.inject_fault("MSA-01", FaultType.MW_MISALIGNMENT)  # minor
    kpis = sm.kpis()
    assert (kpis["critical"], kpis["major"], kpis["minor"]) == (0, 1, 2)
    assert kpis["sites_degraded"] == 1 and kpis["open_tickets"] == 0


def test_maintenance_window_flags_site_and_alarms():
    sm = make()
    sm.add_maintenance_window(MaintenanceWindow(
        "MW-1", "CHG-100", ["MSA-02"], START, START + timedelta(hours=4), "Antenna swap",
    ))
    assert sm.site("MSA-02").has_active_mw and not sm.site("MSA-01").has_active_mw
    sm.inject_fault("MSA-02", FaultType.WATER_INGRESS)
    sm.inject_fault("MSA-01", FaultType.WATER_INGRESS)
    assert all(a.during_mw for a in sm.active_alarms("MSA-02"))
    assert not any(a.during_mw for a in sm.active_alarms("MSA-01"))
    sm.tick(5 * 3600)
    assert not sm.site("MSA-02").has_active_mw


def test_history_is_sampled_and_bounded():
    sm = make()
    sm.tick(3 * 3600)
    history = sm.state.history["MSA-01"]
    assert 150 < len(history) <= 200          # about one sample per simulated minute
    assert history[-1].t == sm.state.sim_time
    sm.tick(30 * 3600)
    assert len(sm.state.history["MSA-01"]) == 720


def test_snapshot_is_json_serialisable():
    sm = make()
    sm.inject_fault("MSA-04", FaultType.MAINS_FAIL)
    sm.inject_fault("MSA-02", FaultType.WATER_INGRESS)
    sm.tick(600)
    data = json.loads(json.dumps(sm.snapshot()))
    assert data["sites"]["MSA-04"]["power"]["source"] == "BATTERY"
    assert data["alarms"][0]["severity"] in {"CRITICAL", "MAJOR", "MINOR"}
    assert data["sim_time"].startswith("2026-11-30T02:10")


def test_reset_restores_a_healthy_network():
    sm = make()
    sm.set_time_scale(300)
    sm.inject_fault("MSA-04", FaultType.MAINS_FAIL)
    sm.tick(3600)
    sm.reset()
    assert sm.state.alarms == [] and all(not s.faults for s in sm.state.sites.values())
    assert sm.state.sim_time == START
    assert sm.state.config_epoch == 1
    assert sm.state.time_scale == 300
    assert sm.network_availability_pct() == 100.0
    assert all(s.status is SiteStatus.UP for s in sm.state.sites.values())


def test_chaos_mode_is_reproducible_and_never_repeats_a_fault():
    a, b = make(), make()
    assert a.inject_random_fault() == b.inject_random_fault()
    seen = {a.inject_random_fault() for _ in range(11)}
    assert len(seen) == 11
    assert a.inject_random_fault() is None  # all 4 sites x 3 faults are active
    assert a.clear_all_faults() == 12
    assert a.active_alarms() == []
