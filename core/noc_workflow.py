"""MS TOP & ITIL v4 Trouble Ticketing, Routing, RCA & Scoring Logic (Department 3).

No Streamlit imports: pure functions used by ``StateManager`` and unit tests.
"""
from __future__ import annotations

from dataclasses import dataclass

from .models import (
    Alarm,
    AlarmStatus,
    AlarmType,
    NetworkState,
    Team,
    TicketStatus,
    TroubleTicket,
)

# Ground-truth MS TOP escalation matrix: which resolving team owns each fault domain
EXPECTED_TEAM_BY_ALARM: dict[AlarmType, Team] = {
    AlarmType.VSWR_HIGH: Team.FIELD_MAINTENANCE,
    AlarmType.LOW_RSL: Team.FIELD_MAINTENANCE,
    AlarmType.MAINS_FAIL: Team.FIELD_MAINTENANCE,
    AlarmType.BATTERY_LOW: Team.FIELD_MAINTENANCE,
    AlarmType.MW_RSL_LOW: Team.FIELD_MAINTENANCE,
    AlarmType.NODE_UNREACHABLE: Team.FIELD_MAINTENANCE,
    AlarmType.CELL_KPI_DEGRADATION: Team.BACK_OFFICE_RF,
}


@dataclass(frozen=True)
class NocScorecard:
    """Live student grading metrics for Central NOC (L1) operations."""

    mttr_minutes: float | None
    sla_compliance_pct: float
    routing_accuracy_pct: float
    false_tickets_raised: int
    closed_tickets: int
    total_tickets: int


def expected_team_for_alarm(alarm: Alarm) -> Team:
    return EXPECTED_TEAM_BY_ALARM.get(alarm.alarm_type, Team.FIELD_MAINTENANCE)


def build_rca_summary(state: NetworkState, ticket: TroubleTicket) -> str:
    """Generate a structured ITIL Problem/Incident Root Cause Analysis report."""
    alarm = next((a for a in state.alarms if a.alarm_id == ticket.alarm_id), None)
    site = state.sites.get(ticket.site_id)
    site_label = f"{site.id} ({site.name})" if site else ticket.site_id

    if alarm is None:
        alarm_line = f"Alarm ID: {ticket.alarm_id}"
        root_cause = "Service interruption resolved and verified."
    else:
        alarm_line = f"{alarm.alarm_id} — {alarm.title} [{alarm.severity.value}]"
        if alarm.alarm_type is AlarmType.VSWR_HIGH:
            root_cause = "RF feeder/jumper impedance mismatch (water ingress or loose connector) degraded VSWR and radiated EIRP."
        elif alarm.alarm_type in (AlarmType.MAINS_FAIL, AlarmType.BATTERY_LOW):
            root_cause = "Commercial KPLC grid outage depleted DC rectifier supply; site sustained/restored via backup diesel generator."
        elif alarm.alarm_type is AlarmType.MW_RSL_LOW:
            root_cause = "Microwave backhaul antenna dish misalignment or heavy rain fade eroded link fade margin."
        elif alarm.alarm_type is AlarmType.NODE_UNREACHABLE:
            root_cause = "Loss of IP heartbeat to eNodeB/gNodeB caused by site DC power disconnect or microwave backhaul LOS."
        elif alarm.alarm_type is AlarmType.CELL_KPI_DEGRADATION:
            root_cause = "Sub-optimal 3GPP Event A3 mobility thresholds (Hysteresis/TTT) or neighbor outage congestion increased Drop Call Rate."
        else:
            root_cause = alarm.description

    created_str = ticket.created_at.strftime("%Y-%m-%d %H:%M:%S EAT") if ticket.created_at else "N/A"
    closed_str = state.sim_time.strftime("%Y-%m-%d %H:%M:%S EAT")
    notes = ticket.diagnostic_notes.strip() or "Standard L1 ENM triage and CLI verification completed."

    return (
        f"PWANITEL NOC — POST-INCIDENT ROOT CAUSE ANALYSIS (RCA)\n"
        f"======================================================\n"
        f"Trouble Ticket : {ticket.tt_id}\n"
        f"Affected Site  : {site_label}\n"
        f"Trigger Alarm  : {alarm_line}\n"
        f"Assigned Team  : {ticket.assigned_team.value}\n"
        f"Opened At      : {created_str}\n"
        f"Closed At      : {closed_str}\n\n"
        f"1. L1 Diagnostic Notes:\n   {notes}\n\n"
        f"2. Identified Root Cause:\n   {root_cause}\n\n"
        f"3. Verification & Closure:\n   Alarm cleared in ENM, site telemetry nominal, SLA closed."
    )


def compute_noc_scorecard(state: NetworkState) -> NocScorecard:
    """Evaluate L1 NOC operator performance across SLA, routing, MTTR, and MW discipline."""
    alarms_by_id = {a.alarm_id: a for a in state.alarms}
    tickets = state.tickets

    # 1. SLA Compliance across all alarms (acked before sla_deadline or still within deadline)
    if not state.alarms:
        sla_pct = 100.0
    else:
        met = 0
        for a in state.alarms:
            if a.acknowledged:
                met += 1
            elif state.sim_time <= a.sla_deadline:
                met += 1
        sla_pct = 100.0 * met / len(state.alarms)

    # 2. Routing accuracy & false tickets during approved Maintenance Windows
    if not tickets:
        routing_pct = 100.0
        false_tickets = 0
    else:
        correct_routes = 0
        false_tickets = 0
        for tt in tickets:
            alarm = alarms_by_id.get(tt.alarm_id)
            if alarm is not None:
                if alarm.during_mw:
                    false_tickets += 1
                if tt.assigned_team is expected_team_for_alarm(alarm):
                    correct_routes += 1
            else:
                correct_routes += 1
        routing_pct = 100.0 * correct_routes / len(tickets)

    # 3. Mean Time To Repair (MTTR in simulated minutes) for closed tickets
    closed = [
        tt for tt in tickets
        if tt.status is TicketStatus.CLOSED and tt.created_at is not None and tt.closed_at is not None
    ]
    if closed:
        total_min = sum(
            max(0.0, (tt.closed_at - tt.created_at).total_seconds() / 60.0)
            for tt in closed
        )
        mttr_min: float | None = total_min / len(closed)
    else:
        mttr_min = None

    return NocScorecard(
        mttr_minutes=mttr_min,
        sla_compliance_pct=sla_pct,
        routing_accuracy_pct=routing_pct,
        false_tickets_raised=false_tickets,
        closed_tickets=len(closed),
        total_tickets=len(tickets),
    )
