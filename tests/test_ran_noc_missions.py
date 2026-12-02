"""Automated tests for Phase 3 (RAN), Phase 4 (Central NOC), and Phase 5 (Missions)."""
from __future__ import annotations

from datetime import timedelta

import pytest

from core.models import AlarmStatus, AlarmType, FaultType, MaintenanceWindow, Team, TicketStatus
from core.state_manager import SandboxError, StateManager
from scenarios.missions import MISSIONS, launch_mission


def test_ran_sluggish_handover_raises_kpi_alarm() -> None:
    sm = StateManager.with_default_network()
    sm.set_ran_param("hysteresis_db", 8.0)
    sm.set_ran_param("ttt_ms", 2560.0)
    sm.set_ran_param("ue_speed_kmh", 80.0)

    assert sm.state.ran_metrics is not None
    assert sm.state.ran_metrics.dcr_pct > 2.0
    assert any(a.alarm_type is AlarmType.CELL_KPI_DEGRADATION for a in sm.active_alarms())


def test_noc_cli_reflects_live_power_outage() -> None:
    sm = StateManager.with_default_network()
    assert "0% packet loss" in sm.execute_noc_cli("ping MSA-04")

    site = sm.site("MSA-04")
    site.power.battery_soc_pct = 0.0
    site.power.lvd_tripped = True
    sm.inject_fault("MSA-04", FaultType.MAINS_FAIL)

    assert "100% packet loss" in sm.execute_noc_cli("ping MSA-04")
    assert "Hop 3 unreachable" in sm.execute_noc_cli("traceroute MSA-04")
    assert "Active Source   : NONE" in sm.execute_noc_cli("check_power_status MSA-04")


def test_noc_ticket_lifecycle_and_rca_generation() -> None:
    sm = StateManager.with_default_network()
    sm.inject_fault("MSA-02", FaultType.WATER_INGRESS)
    vswr_alarm = next(a for a in sm.active_alarms("MSA-02") if a.alarm_type is AlarmType.VSWR_HIGH)

    tt = sm.create_trouble_ticket(vswr_alarm.alarm_id, Team.FIELD_MAINTENANCE, "Confirmed high VSWR")
    assert vswr_alarm.acknowledged is True
    assert tt.status is TicketStatus.IN_PROGRESS

    # Cannot close while alarm is still active
    with pytest.raises(SandboxError):
        sm.close_trouble_ticket(tt.tt_id)

    # Clear physical fault and close ticket with RCA
    sm.clear_fault("MSA-02", FaultType.WATER_INGRESS)
    assert vswr_alarm.status is AlarmStatus.CLEARED

    closed_tt = sm.close_trouble_ticket(tt.tt_id)
    assert closed_tt.status is TicketStatus.CLOSED
    assert "POST-INCIDENT ROOT CAUSE ANALYSIS" in closed_tt.rca_summary
    assert sm.noc_scorecard().routing_accuracy_pct == 100.0


def test_all_guided_missions_launch_cleanly() -> None:
    sm = StateManager.with_default_network()
    for mission in MISSIONS:
        loaded = launch_mission(sm, mission.id)
        assert loaded.id == mission.id
        assert len(sm.active_alarms()) >= 1
    # Mission 4 sets an active Maintenance Window on MSA-03
    assert sm.site("MSA-03").has_active_mw is True
    assert sm.noc_scorecard().false_tickets_raised == 0
