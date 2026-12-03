"""Turn a site's physical and board state into alarm conditions and a site status.

Pure functions: they read a ``Site`` and return ``Condition`` objects. The
StateManager reconciles those conditions with the live alarm list (raising,
re-grading and clearing alarms).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Sequence

from .hardware_boards import BOARD_FAULT_SPECS, BoardFault
from .models import AlarmType, Department, PowerSource, RanMetrics, Severity, Site, SiteStatus
from .thresholds import (
    BATTERY_LOW_V,
    BATTERY_LVD_V,
    DCR_TIERS,
    MW_DEPTH_TIERS,
    MW_LINK_DOWN_TIER,
    RSRP_TIERS,
    VSWR_TIERS,
    Tier,
)

SOURCE_LABEL = {
    PowerSource.MAINS: "commercial mains",
    PowerSource.GENERATOR: "the backup generator",
    PowerSource.BATTERY: "battery",
    PowerSource.NONE: "no power",
}


@dataclass(frozen=True)
class Condition:
    alarm_type: AlarmType
    severity: Severity
    title: str
    description: str
    source_dept: Department = Department.FIELD_TRANSMISSION


def classify_high(value: float, tiers: Sequence[Tier], prev: Severity | None) -> Severity | None:
    """Severity for a value that alarms when ABOVE a threshold (tiers: worst first)."""
    for tier in tiers:
        if value > tier.raise_at:
            return tier.severity
        if prev == tier.severity and value > tier.clear_at:
            return tier.severity
    return None


def classify_low(value: float, tiers: Sequence[Tier], prev: Severity | None) -> Severity | None:
    """Severity for a value that alarms when BELOW a threshold (tiers: worst first)."""
    for tier in tiers:
        if value < tier.raise_at:
            return tier.severity
        if prev == tier.severity and value < tier.clear_at:
            return tier.severity
    return None


def _worst(*severities: Severity | None) -> Severity | None:
    found = [s for s in severities if s is not None]
    return max(found, key=lambda s: s.rank) if found else None
def evaluate_site(site: Site, prev: Mapping[AlarmType, Severity]) -> list[Condition]:
    """All physical-layer and rack-board alarm conditions currently true for ``site``."""
    out: list[Condition] = []
    power = site.power
    powered = power.source is not PowerSource.NONE
    access, backhaul = site.access_result, site.backhaul_result

    # ---- DC power ----------------------------------------------------------
    if not site.grid_ok:
        severity = Severity.MINOR if power.source is PowerSource.GENERATOR else Severity.MAJOR
        out.append(Condition(
            AlarmType.MAINS_FAIL, severity, "Commercial Mains Failure",
            f"Commercial mains supply lost. Site is running on {SOURCE_LABEL[power.source]}.",
        ))
    if power.source in (PowerSource.BATTERY, PowerSource.NONE) and site.battery_voltage < BATTERY_LOW_V:
        out.append(Condition(
            AlarmType.BATTERY_LOW, Severity.CRITICAL, "DC Battery Low Voltage",
            f"Battery at {site.battery_voltage:.1f} V (alarm below {BATTERY_LOW_V:.0f} V), "
            f"about {power.battery_soc_pct:.0f}% charge left. "
            f"Low-voltage disconnect opens at {BATTERY_LVD_V:.0f} V.",
        ))

    # ---- Co-located Rack & Board Hardware Faults ---------------------------
    if powered and site.board_faults:
        fault_labels = []
        led_notes = []
        for bf in site.board_faults:
            spec = BOARD_FAULT_SPECS[bf]
            fault_labels.append(spec.label)
            board = next((b for b in site.boards if b.code == spec.target_board), None)
            if board is not None:
                led_notes.append(f"{board.code} [{board.led_pattern}]")
        out.append(Condition(
            AlarmType.BOARD_HARDWARE_FAULT,
            Severity.MAJOR,
            f"Rack Hardware Fault ({', '.join(fault_labels)})",
            f"Active board fault(s) on {site.id}. Faceplate LEDs: {'; '.join(led_notes)}.",
        ))

    # ---- Access radio chain -------------------------------------------------
    if powered and access is not None:
        sev = classify_high(access.vswr, VSWR_TIERS, prev.get(AlarmType.VSWR_HIGH))
        if sev is not None:
            suffix = " Transmitter disabled by PA protection." if access.tx_disabled else ""
            out.append(Condition(
                AlarmType.VSWR_HIGH, sev, "Antenna VSWR High",
                f"VSWR {access.vswr:.2f}:1 at the radio port (return loss "
                f"{access.return_loss_db:.1f} dB), threshold 1.5:1.{suffix}",
            ))
        sev = classify_low(site.rsl_dbm, RSRP_TIERS, prev.get(AlarmType.LOW_RSL))
        if sev is not None:
            out.append(Condition(
                AlarmType.LOW_RSL, sev, "Low Cell-Edge RSRP",
                f"RSRP at the cell edge is {site.rsl_dbm:.1f} dBm, below the -95 dBm target.",
            ))

    # ---- Microwave backhaul ------------------------------------------------
    link_down = False
    if powered and backhaul is not None and backhaul.fade_margin_db is not None:
        prev_mw = prev.get(AlarmType.MW_RSL_LOW)
        depth = backhaul.fade_depth_db or 0.0
        sev = _worst(
            classify_high(depth, MW_DEPTH_TIERS, prev_mw),
            classify_low(backhaul.fade_margin_db, (MW_LINK_DOWN_TIER,), prev_mw),
        )
        if sev is not None:
            link_down = sev is Severity.CRITICAL
            if link_down:
                title = "Microwave Link Down (Loss of Signal)"
                desc = (
                    f"Received level {backhaul.rsl_dbm:.1f} dBm is below the receiver threshold "
                    f"of {site.backhaul.rx_threshold_dbm:.0f} dBm. The hop to MSA-HUB is down."
                )
            else:
                title = "Microwave RSL Degraded"
                desc = (
                    f"Received level {backhaul.rsl_dbm:.1f} dBm is {depth:.1f} dB below the "
                    f"commissioned level. Fade margin {backhaul.fade_margin_db:.1f} dB."
                )
            out.append(Condition(AlarmType.MW_RSL_LOW, sev, title, desc))

    # ---- Reachability (raised by the NOC's own monitoring) -------------------
    if not powered or link_down:
        reason = "The site is de-energised." if not powered else "The backhaul link is down."
        out.append(Condition(
            AlarmType.NODE_UNREACHABLE, Severity.CRITICAL, "Node Unreachable (Heartbeat Failure)",
            f"No response to heartbeat from {site.id} ({site.ip_address}). {reason}",
            Department.CENTRAL_NOC,
        ))
    return out


def evaluate_ran_kpi(
    site_id: str,
    metrics: RanMetrics | None,
    prev: Mapping[AlarmType, Severity],
) -> list[Condition]:
    """Raise CELL_KPI_DEGRADATION when the RAN Drop Call Rate exceeds 2%."""
    if metrics is None or metrics.worst_cell_id != site_id:
        return []
    sev = classify_high(metrics.dcr_pct, DCR_TIERS, prev.get(AlarmType.CELL_KPI_DEGRADATION))
    if sev is None:
        return []
    return [
        Condition(
            AlarmType.CELL_KPI_DEGRADATION,
            sev,
            "Cell KPI Degradation (High Drop Call Rate)",
            f"Drop Call Rate at {metrics.dcr_pct:.2f}% (threshold 2.0%), "
            f"HOSR {metrics.hosr_pct:.1f}%, Ping-Pong {metrics.ping_pong_pct:.1f}%.",
            source_dept=Department.RAN_OPTIMIZATION,
        )
    ]


def is_service_affecting(condition: Condition) -> bool:
    kind = condition.alarm_type
    if kind in (AlarmType.NODE_UNREACHABLE, AlarmType.LOW_RSL, AlarmType.BATTERY_LOW):
        return True
    if kind in (
        AlarmType.VSWR_HIGH,
        AlarmType.MW_RSL_LOW,
        AlarmType.CELL_KPI_DEGRADATION,
        AlarmType.BOARD_HARDWARE_FAULT,
    ):
        return condition.severity.rank >= Severity.MAJOR.rank
    return False


def derive_status(conditions: Sequence[Condition]) -> SiteStatus:
    if any(c.alarm_type is AlarmType.NODE_UNREACHABLE for c in conditions):
        return SiteStatus.DOWN
    if any(is_service_affecting(c) for c in conditions):
        return SiteStatus.DEGRADED
    return SiteStatus.UP
