"""Centralised, reactive network state for the sandbox.

No Streamlit imports here: every rule can be unit-tested headless.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Callable

from . import power_model
from .alarm_rules import Condition, derive_status, evaluate_ran_kpi, evaluate_site
from .faults import FAULT_PROFILES, FIELD_ACTIONS, FieldActionSpec, fault_effects
from .hardware_boards import BOARD_FAULT_SPECS, BoardFault, evaluate_site_boards
from .link_budget import compute_path
from .models import (
    Alarm,
    AlarmStatus,
    Event,
    FaultType,
    FieldAction,
    FieldWorkOrder,
    MaintenanceWindow,
    NetworkState,
    PathKind,
    PowerSource,
    Severity,
    Site,
    SiteStatus,
    Team,
    TelemetrySample,
    TicketStatus,
    TroubleTicket,
    WorkOrderStatus,
    to_jsonable,
)
from .noc_cli import run_cli_command
from .noc_workflow import NocScorecard, build_rca_summary, compute_noc_scorecard
from .params import PARAM_INDEX, RAIN_PARAM, ChoiceSpec, ParamSpec
from .ran_math import build_route_geometry, simulate_drive_test
from .sla import RESPONSE_SLA, resolve_deadline, response_deadline
from .thresholds import (
    ALARM_HISTORY_MAX,
    EVENT_LOG_MAX,
    HISTORY_INTERVAL_S,
    HISTORY_MAX,
    HYSTERESIS_RANGE,
    MAX_REAL_DT_S,
    MAX_SUBSTEP_S,
    TTT_CHOICES_MS,
    UE_SPEED_RANGE,
)
from .topology import build_default_network


class SandboxError(Exception):
    """Base class for errors the UI should show to the student."""


class ActionNotApplicable(SandboxError):
    """The requested field action has nothing to fix at this site."""


class ActionNotAllowed(SandboxError):
    """The action is applicable but blocked (already under way, not dispatched)."""


@dataclass
class ActionOffer:
    """A field action as offered to the Field engineer right now."""

    action: FieldAction
    spec: FieldActionSpec
    enabled: bool
    reason: str
    work_order: FieldWorkOrder | None


class StateManager:
    def __init__(
        self,
        state: NetworkState | None = None,
        *,
        seed: int = 7,
        start_time: datetime | None = None,
    ) -> None:
        self.state = state if state is not None else build_default_network(start_time)
        self._start_time = self.state.sim_time
        self._seed = seed
        self.rng = random.Random(seed)
        self._last_mono: float | None = None
        self.dispatch_check: Callable[[str], bool] | None = None
        self._recompute_all()
        self._sample_history(force=True)

    @classmethod
    def with_default_network(
        cls, start_time: datetime | None = None, seed: int = 7
    ) -> "StateManager":
        return cls(build_default_network(start_time), seed=seed)

    @property
    def site_ids(self) -> list[str]:
        return list(self.state.sites)

    def site(self, site_id: str) -> Site:
        try:
            return self.state.sites[site_id]
        except KeyError as exc:
            raise KeyError(f"Unknown site '{site_id}'") from exc
    def active_alarms(self, site_id: str | None = None) -> list[Alarm]:
        alarms = [
            a for a in self.state.alarms
            if a.status is AlarmStatus.ACTIVE and (site_id is None or a.site_id == site_id)
        ]
        return sorted(alarms, key=lambda a: (-a.severity.rank, a.created_at))

    def recent_events(self, limit: int = 15, site_id: str | None = None) -> list[Event]:
        events = [e for e in self.state.event_log if site_id is None or e.site_id in (None, site_id)]
        return list(reversed(events[-limit:]))

    def network_availability_pct(self) -> float:
        st = self.state
        if st.elapsed_s <= 0:
            return 100.0
        total = st.elapsed_s * len(st.sites)
        return 100.0 * (1.0 - sum(st.down_seconds.values()) / total)

    def kpis(self) -> dict:
        sites = self.state.sites.values()
        active = self.active_alarms()
        return {
            "availability_pct": self.network_availability_pct(),
            "sites_up": sum(s.status is SiteStatus.UP for s in sites),
            "sites_degraded": sum(s.status is SiteStatus.DEGRADED for s in sites),
            "sites_down": sum(s.status is SiteStatus.DOWN for s in sites),
            "critical": sum(a.severity is Severity.CRITICAL for a in active),
            "major": sum(a.severity is Severity.MAJOR for a in active),
            "minor": sum(a.severity is Severity.MINOR for a in active),
            "active_alarms": len(active),
            "open_tickets": sum(t.status is not TicketStatus.CLOSED for t in self.state.tickets),
        }

    def snapshot(self) -> dict:
        return to_jsonable(self.state)

    def set_time_scale(self, scale: float) -> None:
        if not 0 < scale <= 3600:
            raise ValueError("time scale must be between 0 and 3600")
        self.state.time_scale = float(scale)

    def set_running(self, running: bool) -> None:
        self.state.running = bool(running)

    def advance_realtime(self, now_monotonic: float) -> float:
        last, self._last_mono = self._last_mono, now_monotonic
        if last is None or not self.state.running:
            return 0.0
        real_dt = min(max(now_monotonic - last, 0.0), MAX_REAL_DT_S)
        sim_dt = real_dt * self.state.time_scale
        self.tick(sim_dt)
        return sim_dt

    def tick(self, sim_dt_s: float) -> None:
        remaining = float(sim_dt_s)
        geom = build_route_geometry()
        while remaining > 1e-9:
            dt = min(MAX_SUBSTEP_S, remaining)
            remaining -= dt
            self.state.sim_time += timedelta(seconds=dt)
            if self.state.ran_config.auto_drive:
                dist_delta = (self.state.ran_config.ue_speed_kmh / 3600.0) * dt
                self.state.ran_config.ue_progress = (
                    self.state.ran_config.ue_progress + dist_delta / max(geom.total_km, 0.1)
                ) % 1.0
            self._complete_due_work_orders()
            self._step_power(dt)
            self._recompute_all()
            self._account_availability(dt)
            self._sample_history()

    def set_path_param(self, site_id: str, kind: PathKind, name: str, value: float | str) -> None:
        spec = PARAM_INDEX[kind].get(name)
        if spec is None:
            raise ValueError(f"'{name}' is not an editable parameter of the {kind.value} path")
        cfg = self.site(site_id).path(kind)
        if isinstance(spec, ChoiceSpec):
            if value not in spec.choices:
                raise ValueError(f"{name} must be one of {spec.choices}, got {value!r}")
            setattr(cfg, name, value)
        else:
            number = float(value)
            if not spec.minimum - 1e-9 <= number <= spec.maximum + 1e-9:
                raise ValueError(f"{name} must be within {spec.minimum} to {spec.maximum}, got {number}")
            setattr(cfg, name, number)
        self._refresh()

    def set_rain_rate(self, site_id: str, rain_rate_mm_h: float) -> None:
        spec: ParamSpec = RAIN_PARAM
        value = float(rain_rate_mm_h)
        if not spec.minimum <= value <= spec.maximum:
            raise ValueError(f"rain rate must be within {spec.minimum} to {spec.maximum} mm/h")
        self.site(site_id).rain_rate_mm_h = value
        self._refresh()

    def set_ran_param(self, name: str, value: float) -> None:
        cfg = self.state.ran_config
        if name == "hysteresis_db":
            if not HYSTERESIS_RANGE[0] <= value <= HYSTERESIS_RANGE[1]:
                raise ValueError("Hysteresis out of range")
            cfg.hysteresis_db = float(value)
        elif name == "ttt_ms":
            if int(value) not in TTT_CHOICES_MS:
                raise ValueError("Unsupported TTT value")
            cfg.ttt_ms = float(value)
        elif name == "ue_speed_kmh":
            if not UE_SPEED_RANGE[0] <= value <= UE_SPEED_RANGE[1]:
                raise ValueError("UE speed out of range")
            cfg.ue_speed_kmh = float(value)
        elif name == "ue_progress":
            cfg.ue_progress = min(max(float(value), 0.0), 1.0)
        else:
            raise ValueError(f"Unknown RAN parameter: {name}")
        self._refresh()

    def set_site_traffic_load(self, site_id: str, load_pct: float) -> None:
        if not 0.0 <= load_pct <= 100.0:
            raise ValueError("Traffic load must be between 0 and 100%")
        self.site(site_id).base_traffic_load_pct = float(load_pct)
        self._refresh()

    def add_maintenance_window(self, window: MaintenanceWindow) -> None:
        self.state.maintenance_windows.append(window)
        self._refresh()
    def inject_fault(self, site_id: str, fault: FaultType, *, source: str = "sandbox") -> bool:
        site = self.site(site_id)
        if fault in site.faults:
            return False
        site.faults[fault] = self.state.sim_time
        self._log("FAULT_INJECTED", site_id, f"{FAULT_PROFILES[fault].label} injected ({source})")
        self._refresh()
        return True

    def clear_fault(self, site_id: str, fault: FaultType, *, reason: str = "cleared") -> bool:
        site = self.site(site_id)
        if fault not in site.faults:
            return False
        self._remove_fault(site, fault, reason)
        self._refresh()
        return True

    def inject_board_fault(self, site_id: str, fault: BoardFault, *, source: str = "sandbox") -> bool:
        site = self.site(site_id)
        if fault in site.board_faults:
            return False
        site.board_faults[fault] = self.state.sim_time
        self._log("BOARD_FAULT_INJECTED", site_id, f"{BOARD_FAULT_SPECS[fault].label} injected ({source})")
        self._refresh()
        return True

    def clear_board_fault(self, site_id: str, fault: BoardFault, *, reason: str = "board repaired") -> bool:
        site = self.site(site_id)
        if fault not in site.board_faults:
            return False
        site.board_faults.pop(fault, None)
        self._log("BOARD_FAULT_CLEARED", site_id, f"{BOARD_FAULT_SPECS[fault].label}: {reason}")
        self._refresh()
        return True

    def clear_all_faults(self) -> int:
        cleared = 0
        for site in self.state.sites.values():
            for fault in list(site.faults):
                self._remove_fault(site, fault, "cleared by instructor")
                cleared += 1
            for bfault in list(site.board_faults):
                site.board_faults.pop(bfault, None)
                self._log("BOARD_FAULT_CLEARED", site.id, f"{BOARD_FAULT_SPECS[bfault].label}: cleared by instructor")
                cleared += 1
        if cleared:
            self._refresh()
        return cleared

    def inject_random_fault(self) -> tuple[str, FaultType] | None:
        candidates = [
            (site.id, fault)
            for site in self.state.sites.values()
            for fault in FAULT_PROFILES
            if fault not in site.faults
        ]
        if not candidates:
            return None
        site_id, fault = self.rng.choice(candidates)
        self.inject_fault(site_id, fault, source="chaos mode")
        return site_id, fault

    def _remove_fault(self, site: Site, fault: FaultType, reason: str) -> None:
        site.faults.pop(fault, None)
        self._log("FAULT_CLEARED", site.id, f"{FAULT_PROFILES[fault].label}: {reason}")

    def available_field_actions(self, site_id: str) -> list[ActionOffer]:
        site = self.site(site_id)
        offers: list[ActionOffer] = []
        for action, spec in FIELD_ACTIONS.items():
            work_order = self._open_work_order(site_id, action)
            relevant = spec.target_fault in site.faults
            if action is FieldAction.START_GENERATOR:
                power = site.power
                already_running = power.generator_running and power.generator_fuel_pct > 0
                relevant = relevant and power.generator_present and not already_running
            if not relevant and work_order is None:
                continue
            enabled, reason = True, ""
            if work_order is not None:
                enabled, reason = False, "A technician is already working on this."
            elif self.dispatch_check is not None and not self.dispatch_check(site_id):
                enabled, reason = False, "No Field Maintenance ticket has been dispatched to this site."
            offers.append(ActionOffer(action, spec, enabled, reason, work_order))
        return offers
    def start_field_action(self, site_id: str, action: FieldAction) -> FieldWorkOrder:
        spec = FIELD_ACTIONS[action]
        offer = next((o for o in self.available_field_actions(site_id) if o.action is action), None)
        if offer is None:
            raise ActionNotApplicable(f"Nothing to do for '{spec.label}' at {site_id}.")
        if not offer.enabled:
            raise ActionNotAllowed(offer.reason)
        st = self.state
        st.seq["wo"] += 1
        work_order = FieldWorkOrder(
            wo_id=f"WO-{st.seq['wo']:04d}",
            site_id=site_id,
            action=action,
            created_at=st.sim_time,
            completes_at=st.sim_time + timedelta(minutes=spec.eta_minutes),
        )
        st.work_orders.append(work_order)
        self._log(
            "FIELD_ACTION_STARTED", site_id,
            f"{work_order.wo_id} {spec.label}: technician arrives in {spec.eta_minutes:.0f} min",
        )
        return work_order

    def _open_work_order(self, site_id: str, action: FieldAction) -> FieldWorkOrder | None:
        for wo in self.state.work_orders:
            if (
                wo.site_id == site_id
                and wo.action is action
                and wo.status is WorkOrderStatus.IN_PROGRESS
            ):
                return wo
        return None

    def _complete_due_work_orders(self) -> None:
        now = self.state.sim_time
        for wo in self.state.work_orders:
            if wo.status is WorkOrderStatus.IN_PROGRESS and wo.completes_at <= now:
                self._apply_work_order(wo)
                wo.status = WorkOrderStatus.COMPLETED

    def _apply_work_order(self, wo: FieldWorkOrder) -> None:
        site = self.site(wo.site_id)
        spec = FIELD_ACTIONS[wo.action]
        if wo.action is FieldAction.START_GENERATOR:
            power = site.power
            power.generator_fuel_pct = 100.0
            if site.grid_ok:
                note = "generator refuelled; mains already back, left on standby"
            else:
                power.generator_running = True
                note = "generator refuelled and running"
        elif spec.target_fault in site.faults:
            self._remove_fault(site, spec.target_fault, f"fixed on site ({spec.label})")
            if wo.action is FieldAction.REALIGN_DISH:
                site.backhaul.pointing_offset_deg = 0.0
            note = "fault cleared"
        else:
            note = "technician arrived, fault had already cleared"
        self._log("FIELD_ACTION_COMPLETED", site.id, f"{wo.wo_id} {spec.label}: {note}")

    def reset(self) -> None:
        old = self.state
        self.state = build_default_network(self._start_time)
        self.state.config_epoch = old.config_epoch + 1
        self.state.time_scale = old.time_scale
        self.state.running = old.running
        self.rng = random.Random(self._seed)
        self._recompute_all()
        self._sample_history(force=True)
        self._log("RESET", None, "Sandbox reset to the healthy default network")

    def _refresh(self) -> None:
        self._recompute_all()
        self._sample_history(force=True)

    def _step_power(self, dt_s: float) -> None:
        for site in self.state.sites.values():
            for message in power_model.step(site.power, site.grid_ok, dt_s):
                self._log("POWER", site.id, message)
    def _recompute_all(self) -> None:
        dcr_penalties: dict[str, float] = {}
        for site in self.state.sites.values():
            dcr_penalties[site.id] = self._recompute_site_physics(site)
            old_status = site.status
            previous = {
                a.alarm_type: a.severity
                for a in self.state.alarms
                if a.site_id == site.id and a.status is AlarmStatus.ACTIVE
            }
            conditions = evaluate_site(site, previous)
            self._reconcile_alarms(site, conditions)
            site.status = derive_status(conditions)
            if site.status is not old_status:
                self._log("STATUS", site.id, f"Site status changed: {old_status.value} to {site.status.value}")

        self._recompute_loads()

        trace, events, metrics = simulate_drive_test(self.state.sites, self.state.ran_config)
        total_board_dcr = sum(dcr_penalties.values())
        if metrics is not None and total_board_dcr > 0.0:
            metrics = replace(metrics, dcr_pct=min(100.0, metrics.dcr_pct + total_board_dcr))
        self.state.ran_trace = trace
        self.state.ran_events = events
        self.state.ran_metrics = metrics
        for site in self.state.sites.values():
            previous = {
                a.alarm_type: a.severity
                for a in self.state.alarms
                if a.site_id == site.id and a.status is AlarmStatus.ACTIVE
            }
            all_conditions = evaluate_site(site, previous) + evaluate_ran_kpi(
                site.id, metrics, previous
            )
            self._reconcile_alarms(site, all_conditions)
            site.status = derive_status(all_conditions)
        self._trim()

    def _recompute_site_physics(self, site: Site) -> float:
        old_source = site.power.source
        power = site.power
        power.source = power_model.resolve_source(power, site.grid_ok)
        powered = power.source is not PowerSource.NONE
        site.radio_on = powered

        bus_v = power_model.bus_voltage(power)
        prev_fade = (site.backhaul_result.fade_depth_db or 0.0) if site.backhaul_result else 0.0
        hw_impact = evaluate_site_boards(
            site.boards,
            set(site.board_faults),
            powered=powered,
            grid_ok=site.grid_ok,
            bus_voltage=bus_v,
            bh_fade_depth_db=prev_fade,
            cell_load_pct=site.cell_load_pct,
        )

        acc_eff = fault_effects(site.faults, PathKind.ACCESS)
        if hw_impact.extra_access_loss_db > 0.0:
            acc_eff = replace(acc_eff, extra_loss_db=acc_eff.extra_loss_db + hw_impact.extra_access_loss_db)

        bh_eff = fault_effects(site.faults, PathKind.BACKHAUL)
        if hw_impact.extra_bh_loss_db > 0.0:
            bh_eff = replace(bh_eff, extra_loss_db=bh_eff.extra_loss_db + hw_impact.extra_bh_loss_db)

        site.access_result = compute_path(site.access, site.rain_rate_mm_h, acc_eff, powered)
        site.backhaul_result = compute_path(site.backhaul, site.rain_rate_mm_h, bh_eff, powered)

        access = site.access_result
        site.tx_power_dbm = None if access.tx_disabled else site.access.tx_power_dbm
        site.cable_loss_db = access.feeder_loss_db
        site.vswr = access.vswr if powered else None
        site.rsl_dbm = access.rsl_dbm
        site.battery_voltage = bus_v
        site.has_active_mw = self._in_maintenance_window(site.id)

        if power.source is not old_source:
            self._log("POWER", site.id, f"Power source changed: {old_source.value} to {power.source.value}")
        return hw_impact.ran_dcr_penalty_pct
    def _recompute_loads(self) -> None:
        sites = self.state.sites
        absorbed = {sid: 0.0 for sid in sites}
        for site in sites.values():
            if site.status is SiteStatus.DOWN:
                alive = [n for n in site.neighbors if sites[n].status is not SiteStatus.DOWN]
                for neighbour in alive:
                    absorbed[neighbour] += site.base_traffic_load_pct / len(alive)
        for site in sites.values():
            if site.status is SiteStatus.DOWN:
                site.offered_load_pct = site.cell_load_pct = 0.0
            else:
                site.offered_load_pct = site.base_traffic_load_pct + absorbed[site.id]
                site.cell_load_pct = min(100.0, site.offered_load_pct)

    def _in_maintenance_window(self, site_id: str) -> bool:
        now = self.state.sim_time
        return any(
            w.approved and site_id in w.site_ids and w.start <= now < w.end
            for w in self.state.maintenance_windows
        )

    def _reconcile_alarms(self, site: Site, conditions: list[Condition]) -> None:
        now = self.state.sim_time
        active = {
            a.alarm_type: a
            for a in self.state.alarms
            if a.site_id == site.id and a.status is AlarmStatus.ACTIVE
        }
        wanted = {c.alarm_type: c for c in conditions}

        for alarm_type, condition in wanted.items():
            alarm = active.get(alarm_type)
            if alarm is None:
                self._raise_alarm(site, condition)
                continue
            if condition.severity is not alarm.severity:
                self._regrade_alarm(alarm, condition.severity)
            alarm.title = condition.title
            alarm.description = condition.description

        for alarm_type, alarm in active.items():
            if alarm_type not in wanted:
                alarm.status = AlarmStatus.CLEARED
                alarm.cleared_at = now
                self._log("ALARM_CLEARED", site.id, f"{alarm.alarm_id} cleared: {alarm.title}")

    def _raise_alarm(self, site: Site, condition: Condition) -> None:
        st = self.state
        st.seq["alarm"] += 1
        now = st.sim_time
        alarm = Alarm(
            alarm_id=f"ALM-{st.seq['alarm']:05d}",
            site_id=site.id,
            source_dept=condition.source_dept,
            severity=condition.severity,
            title=condition.title,
            description=condition.description,
            created_at=now,
            acknowledged=False,
            sla_deadline=response_deadline(now, condition.severity),
            status=AlarmStatus.ACTIVE,
            alarm_type=condition.alarm_type,
            peak_severity=condition.severity,
            during_mw=site.has_active_mw,
        )
        st.alarms.append(alarm)
        self._log("ALARM_RAISED", site.id, f"{alarm.alarm_id} {condition.severity.value}: {condition.title}")

    def _regrade_alarm(self, alarm: Alarm, severity: Severity) -> None:
        old = alarm.severity
        alarm.severity = severity
        if alarm.peak_severity is None or severity.rank > alarm.peak_severity.rank:
            alarm.peak_severity = severity
        if severity.rank > old.rank and not alarm.acknowledged:
            alarm.sla_deadline = min(alarm.sla_deadline, self.state.sim_time + RESPONSE_SLA[severity])
        self._log("ALARM_REGRADED", alarm.site_id, f"{alarm.alarm_id} {old.value} to {severity.value}: {alarm.title}")

    def _account_availability(self, dt_s: float) -> None:
        st = self.state
        st.elapsed_s += dt_s
        for site in st.sites.values():
            if site.status is SiteStatus.DOWN:
                st.down_seconds[site.id] = st.down_seconds.get(site.id, 0.0) + dt_s

    def _sample_history(self, force: bool = False) -> None:
        st = self.state
        for site in st.sites.values():
            history = st.history.setdefault(site.id, [])
            if history and not force and (st.sim_time - history[-1].t).total_seconds() < HISTORY_INTERVAL_S:
                continue
            backhaul = site.backhaul_result
            sample = TelemetrySample(
                t=st.sim_time,
                battery_voltage=site.battery_voltage,
                soc_pct=site.power.battery_soc_pct,
                rsl_dbm=site.rsl_dbm,
                vswr=site.vswr,
                backhaul_rsl_dbm=backhaul.rsl_dbm if backhaul else -140.0,
                fade_margin_db=(backhaul.fade_margin_db or 0.0) if backhaul else 0.0,
            )
            if history and history[-1].t == st.sim_time:
                history[-1] = sample
            else:
                history.append(sample)
            if len(history) > HISTORY_MAX:
                del history[: len(history) - HISTORY_MAX]

    def _trim(self) -> None:
        st = self.state
        if len(st.event_log) > EVENT_LOG_MAX:
            del st.event_log[: len(st.event_log) - EVENT_LOG_MAX]
        overflow = len(st.alarms) - ALARM_HISTORY_MAX
        if overflow > 0:
            keep: list[Alarm] = []
            for alarm in st.alarms:
                if overflow > 0 and alarm.status is AlarmStatus.CLEARED:
                    overflow -= 1
                    continue
                keep.append(alarm)
            st.alarms = keep

    def _log(self, kind: str, site_id: str | None, message: str) -> None:
        self.state.event_log.append(Event(self.state.sim_time, kind, site_id, message))

    def acknowledge_alarm(self, alarm_id: str) -> Alarm:
        alarm = next((a for a in self.state.alarms if a.alarm_id == alarm_id), None)
        if alarm is None:
            raise KeyError(f"Unknown alarm '{alarm_id}'")
        if not alarm.acknowledged:
            alarm.acknowledged = True
            self._log("ALARM_ACK", alarm.site_id, f"{alarm.alarm_id} acknowledged by NOC L1")
        return alarm

    def create_trouble_ticket(self, alarm_id: str, assigned_team: Team, diagnostic_notes: str = "") -> TroubleTicket:
        alarm = next((a for a in self.state.alarms if a.alarm_id == alarm_id), None)
        if alarm is None:
            raise KeyError(f"Unknown alarm '{alarm_id}'")
        existing = next(
            (t for t in self.state.tickets if t.alarm_id == alarm_id and t.status is not TicketStatus.CLOSED),
            None,
        )
        if existing is not None:
            raise SandboxError(f"{existing.tt_id} is already open for {alarm_id}.")
        if not alarm.acknowledged:
            alarm.acknowledged = True

        st = self.state
        st.seq["tt"] += 1
        now = st.sim_time
        tt = TroubleTicket(
            tt_id=f"TT-{st.seq['tt']:04d}",
            alarm_id=alarm.alarm_id,
            site_id=alarm.site_id,
            assigned_team=assigned_team,
            diagnostic_notes=diagnostic_notes.strip(),
            status=TicketStatus.IN_PROGRESS,
            created_at=now,
            resolve_deadline=resolve_deadline(now, alarm.severity),
        )
        st.tickets.append(tt)
        self._log("TICKET_CREATED", alarm.site_id, f"{tt.tt_id} raised for {alarm.alarm_id} -> routed to {assigned_team.value}")
        return tt

    def close_trouble_ticket(self, tt_id: str, rca_override: str | None = None) -> TroubleTicket:
        tt = next((t for t in self.state.tickets if t.tt_id == tt_id), None)
        if tt is None:
            raise KeyError(f"Unknown ticket '{tt_id}'")
        if tt.status is TicketStatus.CLOSED:
            return tt
        alarm = next((a for a in self.state.alarms if a.alarm_id == tt.alarm_id), None)
        if alarm is not None and alarm.status is AlarmStatus.ACTIVE:
            raise SandboxError(f"Cannot close {tt.tt_id} while {alarm.alarm_id} is still ACTIVE. Verify service restoration first.")
        tt.status = TicketStatus.CLOSED
        tt.closed_at = self.state.sim_time
        tt.rca_summary = rca_override.strip() if rca_override and rca_override.strip() else build_rca_summary(self.state, tt)
        self._log("TICKET_CLOSED", tt.site_id, f"{tt.tt_id} verified restored and closed with RCA")
        return tt

    def execute_noc_cli(self, command: str) -> str:
        return run_cli_command(self.state, command)

    def noc_scorecard(self) -> NocScorecard:
        return compute_noc_scorecard(self.state)
