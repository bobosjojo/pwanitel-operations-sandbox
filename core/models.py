"""Shared data contracts for the PwaniTel Operations Sandbox.

Everything in this module is plain data: no Streamlit, no physics. The three
departments (Field & Transmission, RAN Optimization, Central NOC) read and write
these dataclasses through ``core.state_manager.StateManager``.
"""
from __future__ import annotations

import dataclasses
import enum
import math
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


class _StrEnum(str, enum.Enum):
    """String enum that prints as its value (stable across Python versions)."""

    def __str__(self) -> str:
        return str(self.value)


# --------------------------------------------------------------------------- #
# Enumerations
# --------------------------------------------------------------------------- #
class Department(_StrEnum):
    FIELD_TRANSMISSION = "FIELD_TRANSMISSION"  # Dept 1
    RAN_OPTIMIZATION = "RAN_OPTIMIZATION"      # Dept 2
    CENTRAL_NOC = "CENTRAL_NOC"                # Dept 3


class Role(_StrEnum):
    NOC_L1 = "NOC_L1"            # Central NOC engineer (front office, L1)
    RF_RAN_L2 = "RF_RAN_L2"      # RF & RAN optimization engineer (back office, L2)
    FIELD_FM = "FIELD_FM"        # Field & transmission maintenance engineer
    INSTRUCTOR = "INSTRUCTOR"    # Instructor / sandbox chaos mode


class SiteStatus(_StrEnum):
    UP = "UP"
    DEGRADED = "DEGRADED"
    DOWN = "DOWN"


class Severity(_StrEnum):
    CRITICAL = "CRITICAL"
    MAJOR = "MAJOR"
    MINOR = "MINOR"

    @property
    def rank(self) -> int:
        return {"CRITICAL": 3, "MAJOR": 2, "MINOR": 1}[self.value]


class AlarmStatus(_StrEnum):
    ACTIVE = "ACTIVE"
    CLEARED = "CLEARED"


class AlarmType(_StrEnum):
    VSWR_HIGH = "VSWR_HIGH"
    LOW_RSL = "LOW_RSL"
    MAINS_FAIL = "MAINS_FAIL"
    BATTERY_LOW = "BATTERY_LOW"
    MW_RSL_LOW = "MW_RSL_LOW"
    NODE_UNREACHABLE = "NODE_UNREACHABLE"
    CELL_KPI_DEGRADATION = "CELL_KPI_DEGRADATION"


class Team(_StrEnum):
    NOC_FO = "NOC_FO"
    BACK_OFFICE_RF = "BACK_OFFICE_RF"
    FIELD_MAINTENANCE = "FIELD_MAINTENANCE"


class TicketStatus(_StrEnum):
    OPEN = "OPEN"
    IN_PROGRESS = "IN_PROGRESS"
    RESOLVED = "RESOLVED"
    CLOSED = "CLOSED"


class FaultType(_StrEnum):
    WATER_INGRESS = "WATER_INGRESS"
    MAINS_FAIL = "MAINS_FAIL"
    MW_MISALIGNMENT = "MW_MISALIGNMENT"


class FieldAction(_StrEnum):
    REPLACE_JUMPER = "REPLACE_JUMPER"
    START_GENERATOR = "START_GENERATOR"
    REALIGN_DISH = "REALIGN_DISH"


class PathKind(_StrEnum):
    ACCESS = "ACCESS"        # BTS sector antenna -> handset at the cell edge
    BACKHAUL = "BACKHAUL"    # site microwave dish -> aggregation hub dish


class PowerSource(_StrEnum):
    MAINS = "MAINS"
    GENERATOR = "GENERATOR"
    BATTERY = "BATTERY"
    NONE = "NONE"            # low-voltage disconnect open: site de-energised


class WorkOrderStatus(_StrEnum):
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"


# --------------------------------------------------------------------------- #
# Site configuration and results
# --------------------------------------------------------------------------- #
@dataclass
class RadioPathConfig:
    """Engineering inputs for one radio path (access or microwave backhaul)."""

    kind: PathKind
    freq_ghz: float
    tx_power_dbm: float
    tx_gain_dbi: float
    rx_gain_dbi: float
    feeder_length_m: float
    connector_loss_db: float
    distance_km: float
    feeder_type: str = "7/8in"
    antenna_vswr: float = 1.15
    clutter_loss_db: float = 0.0
    rx_losses_db: float = 0.0
    polarization: str = "V"
    bandwidth_mhz: float = 20.0
    rx_threshold_dbm: float = -80.0
    pointing_offset_deg: float = 0.0
    design_rsl_dbm: float | None = None


@dataclass
class LevelStep:
    """One bar of the link-budget level diagram."""

    label: str
    kind: str
    delta_db: float
    level_dbm: float
    tone: str = "neutral"


@dataclass
class PathResult:
    """Output of ``core.link_budget.compute_path`` for one radio path."""

    kind: PathKind
    powered: bool
    tx_disabled: bool
    tx_disabled_reason: str
    feeder_loss_db: float
    mismatch_loss_db: float
    pointing_loss_db: float
    beamwidth_deg: float
    pointing_offset_deg: float
    eirp_dbm: float | None
    fspl_db: float
    clutter_loss_db: float
    rain_specific_db_per_km: float
    rain_effective_km: float
    rain_loss_db: float
    rx_gain_dbi: float
    rx_losses_db: float
    rsl_total_dbm: float
    re_split_db: float
    rsl_dbm: float
    vswr: float
    gamma_load: float
    gamma_input: float
    return_loss_db: float
    fade_margin_db: float | None = None
    fade_depth_db: float | None = None
    waterfall: list[LevelStep] = field(default_factory=list)


@dataclass
class PowerPlant:
    """-48 V DC plant: rectifiers, VRLA battery bank and optional diesel genset."""

    load_w: float
    battery_capacity_ah: float
    battery_cells: int = 24
    battery_soc_pct: float = 100.0
    generator_present: bool = True
    generator_fuel_pct: float = 60.0
    generator_running: bool = False
    lvd_tripped: bool = False
    source: PowerSource = PowerSource.MAINS


@dataclass(kw_only=True)
class Site:
    """A managed cell site (contract fields + engineering state)."""

    id: str
    name: str
    ip_address: str
    access: RadioPathConfig
    backhaul: RadioPathConfig
    power: PowerPlant
    neighbors: list[str] = field(default_factory=list)
    base_traffic_load_pct: float = 50.0
    rain_rate_mm_h: float = 0.0
    faults: dict[FaultType, datetime] = field(default_factory=dict)

    # ---- Telemetry (contract fields, written only by the StateManager) ----
    tx_power_dbm: float | None = None
    cable_loss_db: float = 0.0
    vswr: float | None = None
    battery_voltage: float = 54.0
    rsl_dbm: float = -140.0
    has_active_mw: bool = False
    status: SiteStatus = SiteStatus.UP

    # ---- Extra derived state ----
    radio_on: bool = True
    access_result: PathResult | None = None
    backhaul_result: PathResult | None = None
    offered_load_pct: float = 0.0
    cell_load_pct: float = 0.0

    @property
    def grid_ok(self) -> bool:
        return FaultType.MAINS_FAIL not in self.faults

    def path(self, kind: PathKind) -> RadioPathConfig:
        return self.access if kind is PathKind.ACCESS else self.backhaul


# --------------------------------------------------------------------------- #
# Alarms, tickets, maintenance windows
# --------------------------------------------------------------------------- #
@dataclass
class Alarm:
    alarm_id: str
    site_id: str
    source_dept: Department
    severity: Severity
    title: str
    description: str
    created_at: datetime
    acknowledged: bool
    sla_deadline: datetime
    status: AlarmStatus
    alarm_type: AlarmType
    cleared_at: datetime | None = None
    peak_severity: Severity | None = None
    during_mw: bool = False


@dataclass
class TroubleTicket:
    tt_id: str
    alarm_id: str
    site_id: str
    assigned_team: Team
    diagnostic_notes: str
    status: TicketStatus
    rca_summary: str = ""
    created_at: datetime | None = None
    resolve_deadline: datetime | None = None
    closed_at: datetime | None = None


@dataclass
class MaintenanceWindow:
    mw_id: str
    change_id: str
    site_ids: list[str]
    start: datetime
    end: datetime
    description: str
    approved: bool = True


# --------------------------------------------------------------------------- #
# Operations records
# --------------------------------------------------------------------------- #
@dataclass
class FieldWorkOrder:
    wo_id: str
    site_id: str
    action: FieldAction
    created_at: datetime
    completes_at: datetime
    status: WorkOrderStatus = WorkOrderStatus.IN_PROGRESS
    ticket_id: str | None = None


@dataclass
class Event:
    time: datetime
    kind: str
    site_id: str | None
    message: str


@dataclass
class TelemetrySample:
    t: datetime
    battery_voltage: float
    soc_pct: float
    rsl_dbm: float
    vswr: float | None
    backhaul_rsl_dbm: float
    fade_margin_db: float


# --------------------------------------------------------------------------- #
# RAN & RF Optimization records (Department 2)
# --------------------------------------------------------------------------- #
@dataclass
class RanConfig:
    """3GPP Event A3 mobility and drive-test settings (Department 2)."""

    hysteresis_db: float = 3.0       # A3 Hysteresis (dB)
    ttt_ms: float = 320.0            # Time-to-Trigger (ms)
    ue_speed_kmh: float = 45.0       # UE vehicle speed along Mombasa route
    ue_progress: float = 0.42        # Normalised position along route [0.0, 1.0]
    auto_drive: bool = True          # Advance UE along route as simulation clock ticks


@dataclass
class RanTracePoint:
    """One spatial sample along the Mombasa UE drive-test route."""

    distance_km: float
    x_km: float
    y_km: float
    serving_cell: str
    rsrp_by_cell: dict[str, float]
    sinr_db: float
    throughput_mbps: float


@dataclass
class HandoverEvent:
    """A handover execution, ping-pong bounce, or radio link failure along the route."""

    distance_km: float
    time_s: float
    from_cell: str
    to_cell: str
    outcome: str      # "HO_SUCCESS" | "PING_PONG" | "HO_FAIL_LATE" | "HO_FAIL_TARGET" | "RLF_DROP"
    reason: str


@dataclass
class RanMetrics:
    """Aggregated RAN KPIs evaluated across the drive-test route."""

    hosr_pct: float
    dcr_pct: float
    ping_pong_pct: float
    avg_throughput_mbps: float
    avg_sinr_db: float
    ho_attempts: int
    ho_successes: int
    ho_failures: int
    ping_pong_count: int
    worst_cell_id: str


@dataclass
class NetworkState:
    """The single shared state every department reads and writes."""

    sim_time: datetime
    sites: dict[str, Site]
    alarms: list[Alarm] = field(default_factory=list)
    tickets: list[TroubleTicket] = field(default_factory=list)
    maintenance_windows: list[MaintenanceWindow] = field(default_factory=list)
    work_orders: list[FieldWorkOrder] = field(default_factory=list)
    event_log: list[Event] = field(default_factory=list)
    history: dict[str, list[TelemetrySample]] = field(default_factory=dict)
    time_scale: float = 60.0
    running: bool = True
    elapsed_s: float = 0.0
    down_seconds: dict[str, float] = field(default_factory=dict)
    config_epoch: int = 0
    seq: dict[str, int] = field(default_factory=lambda: {"alarm": 0, "tt": 0, "wo": 0})
    ran_config: RanConfig = field(default_factory=RanConfig)
    ran_trace: list[RanTracePoint] = field(default_factory=list)
    ran_events: list[HandoverEvent] = field(default_factory=list)
    ran_metrics: RanMetrics | None = None


def to_jsonable(obj: Any) -> Any:
    """Recursively convert dataclasses/enums/datetimes into JSON-safe values."""
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return {f.name: to_jsonable(getattr(obj, f.name)) for f in dataclasses.fields(obj)}
    if isinstance(obj, enum.Enum):
        return obj.value
    if isinstance(obj, datetime):
        return obj.isoformat()
    if isinstance(obj, dict):
        return {str(to_jsonable(k)): to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set)):
        return [to_jsonable(x) for x in obj]
    if isinstance(obj, float) and not math.isfinite(obj):
        return None
    return obj
