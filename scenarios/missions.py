"""Guided operational scenarios (missions) for the PwaniTel Operations Sandbox.

Pure functions that configure ``StateManager`` into realistic coastal Mombasa
telecom incidents, RAN tuning challenges, and ITIL Maintenance Window traps.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from core.models import FaultType, MaintenanceWindow, Role
from core.state_manager import StateManager


@dataclass(frozen=True)
class MissionSpec:
    id: str
    title: str
    difficulty: str
    recommended_role: Role
    summary: str
    steps: tuple[str, ...]


MISSIONS: tuple[MissionSpec, ...] = (
    MissionSpec(
        id="M1_NYALI_VSWR",
        title="Mission 1 — Nyali Bridge Monsoon Feeder Ingress",
        difficulty="Beginner",
        recommended_role=Role.NOC_L1,
        summary=(
            "Heavy coastal squalls over Nyali Bridge have flooded the antenna jumper at "
            "MSA-02 (Nyali), spiking VSWR and shrinking cell coverage."
        ),
        steps=(
            "In Central NOC (L1), acknowledge the VSWR_HIGH / LOW_RSL alarms before the SLA expires.",
            "Run 'get_alarm_log MSA-02' and 'ping MSA-02' in the Diagnostic CLI Terminal.",
            "Create a Trouble Ticket and route it to Field Maintenance (FM — Dept 1).",
            "Switch to Field Maintenance (FM), select MSA-02, and dispatch 'Replace jumper and weatherproof connector'.",
            "Return to Central NOC once the alarm clears, verify restoration, and close the ticket with an RCA.",
        ),
    ),
    MissionSpec(
        id="M2_LIKONI_POWER",
        title="Mission 2 — Likoni KPLC Grid Failure & Genset Rescue",
        difficulty="Intermediate",
        recommended_role=Role.FIELD_FM,
        summary=(
            "Commercial mains power has failed at MSA-04 (Likoni) with the battery already "
            "partially discharged. Keep the site alive before the 42 V Low-Voltage Disconnect opens."
        ),
        steps=(
            "Check DC bus voltage and remaining battery runtime on MSA-04 (Likoni).",
            "In Central NOC (L1), verify power telemetry using 'check_power_status MSA-04' and route a ticket to Field Maintenance.",
            "In Field Maintenance (FM), click 'Refuel and start backup generator' before the battery hits 42 V.",
            "Verify rectifiers recharge the battery bank and close the incident ticket in Central NOC.",
        ),
    ),
    MissionSpec(
        id="M3_RAN_HANDOVER",
        title="Mission 3 — Mombasa CBD to Nyali Handover Drop Crisis",
        difficulty="Intermediate",
        recommended_role=Role.RF_RAN_L2,
        summary=(
            "An overly sluggish Event A3 handover profile (Hysteresis 8.0 dB, TTT 2560 ms) is "
            "causing late handovers and dropped calls across Nyali Bridge."
        ),
        steps=(
            "In Central NOC (L1), acknowledge CELL_KPI_DEGRADATION and route a Trouble Ticket to Back Office — RF & RAN (L2).",
            "Switch to RF & RAN Optimization (L2) and inspect the RSRP & Throughput curve along Nyali Bridge.",
            "Retune A3 Hysteresis (~3.0 dB) and Time-to-Trigger (~320 ms) until Drop Call Rate falls below 2.0%.",
            "Confirm CELL_KPI_DEGRADATION clears and close the ticket in Central NOC with an RCA.",
        ),
    ),
    MissionSpec(
        id="M4_MW_TRAP",
        title="Mission 4 — Change Management Maintenance Window Check",
        difficulty="Advanced",
        recommended_role=Role.NOC_L1,
        summary=(
            "Field engineers are performing an approved antenna swap at MSA-03 (Changamwe) under "
            "Change CHG-2026-0418. Test your ITIL Change vs. Incident discipline."
        ),
        steps=(
            "Inspect the Active Alarm Console and Change Management — Maintenance Window Schedule in Central NOC.",
            "Notice that MSA-03 has an active approved Maintenance Window (MW-001) covering the VSWR alarm.",
            "Acknowledge the alarm for awareness, but DO NOT raise a Trouble Ticket (avoiding a false MW incident).",
        ),
    ),
)
def launch_mission(sm: StateManager, mission_id: str) -> MissionSpec:
    """Reset the sandbox and configure the requested training mission."""
    mission = next((m for m in MISSIONS if m.id == mission_id), None)
    if mission is None:
        raise KeyError(f"Unknown mission '{mission_id}'")

    sm.reset()
    now = sm.state.sim_time

    if mission.id == "M1_NYALI_VSWR":
        sm.set_rain_rate("MSA-02", 28.0)
        sm.inject_fault("MSA-02", FaultType.WATER_INGRESS, source="mission M1")

    elif mission.id == "M2_LIKONI_POWER":
        site = sm.site("MSA-04")
        site.power.battery_soc_pct = 32.0
        site.power.generator_fuel_pct = 15.0
        sm.inject_fault("MSA-04", FaultType.MAINS_FAIL, source="mission M2")

    elif mission.id == "M3_RAN_HANDOVER":
        sm.set_ran_param("hysteresis_db", 8.0)
        sm.set_ran_param("ttt_ms", 2560.0)
        sm.set_ran_param("ue_speed_kmh", 75.0)

    elif mission.id == "M4_MW_TRAP":
        mw = MaintenanceWindow(
            mw_id="MW-001",
            change_id="CHG-2026-0418",
            site_ids=["MSA-03"],
            start=now - timedelta(minutes=15),
            end=now + timedelta(hours=2),
            description="Planned sector antenna & feeder jumper replacement at Changamwe",
            approved=True,
        )
        sm.add_maintenance_window(mw)
        sm.inject_fault("MSA-03", FaultType.WATER_INGRESS, source="planned change CHG-2026-0418")

    return mission
