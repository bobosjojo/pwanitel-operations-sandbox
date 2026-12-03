"""Department 1: Field & Transmission Maintenance (the physical layer).

This file is the layout and the Streamlit event handlers. Everything that needs
a formula lives in ``core/``; everything that draws a chart lives in
``ui/charts.py``; the expandable theory notes live in ``field_theory.py``.
"""
from __future__ import annotations

import streamlit as st

from core.faults import FAULT_PROFILES, FaultType, FieldAction
from core.models import PathKind, PowerSource, Site
from core.params import (
    ACCESS_ADVANCED,
    ACCESS_CHOICES,
    ACCESS_PRIMARY,
    BACKHAUL_ADVANCED,
    BACKHAUL_CHOICES,
    BACKHAUL_PRIMARY,
    RAIN_PARAM,
    ChoiceSpec,
    ParamSpec,
)
from core.state_manager import ActionOffer, SandboxError, StateManager
from ui import charts
from ui.compat import plotly_chart, stretch_button_kwargs
from ui.components import (
    esc,
    flash,
    fmt_duration,
    md,
    note,
    panel_title,
    render_alarm_table,
    render_event_log,
    status_pill,
    tile_html,
)
from ui.rack_visualizer import render_site_rack

from .field_theory import render_guide

SITE_SESSION_KEY = "dept1_site_id"
STATUS_TONE = {"UP": "ok", "DEGRADED": "warn", "DOWN": "bad"}


# --------------------------------------------------------------------------- #
# Widget callbacks (run before the page re-renders)
# --------------------------------------------------------------------------- #
def _key(sm: StateManager, site_id: str, name: str) -> str:
    return f"d1:{sm.state.config_epoch}:{site_id}:{name}"


def _sync(key: str, current) -> None:
    """Keep a widget's session-state value aligned with ``current`` until edited."""
    seen = f"{key}:seen"
    if key not in st.session_state or st.session_state.get(seen) != current:
        st.session_state[key] = current
        st.session_state[seen] = current


def _on_param(sm: StateManager, site_id: str, kind: PathKind, name: str, key: str) -> None:
    sm.set_path_param(site_id, kind, name, st.session_state[key])


def _on_rain(sm: StateManager, site_id: str, key: str) -> None:
    sm.set_rain_rate(site_id, float(st.session_state[key]))


def _on_fault(sm: StateManager, site_id: str, fault: FaultType, key: str) -> None:
    if st.session_state[key]:
        sm.inject_fault(site_id, fault, source="field workbench")
    else:
        sm.clear_fault(site_id, fault, reason="cleared on field workbench")


def _on_action(sm: StateManager, site_id: str, action: FieldAction) -> None:
    try:
        work_order = sm.start_field_action(site_id, action)
    except SandboxError as exc:
        flash("warning", str(exc))
    else:
        flash("info", f"Dispatched {work_order.wo_id}: {work_order.action.value.replace('_', ' ').lower()}.")


# --------------------------------------------------------------------------- #
# Controls (left column)
# --------------------------------------------------------------------------- #
def _slider(sm: StateManager, site: Site, kind: PathKind, spec: ParamSpec) -> None:
    current = getattr(site.path(kind), spec.name)
    key = _key(sm, site.id, f"{kind.value}:{spec.name}")
    _sync(key, float(current))
    label = f"{spec.label} ({spec.unit})" if spec.unit else spec.label
    st.slider(
        label, spec.minimum, spec.maximum, step=spec.step, key=key, format=spec.fmt,
        help=spec.help, on_change=_on_param, args=(sm, site.id, kind, spec.name, key),
    )


def _choice(sm: StateManager, site: Site, kind: PathKind, spec: ChoiceSpec) -> None:
    current = getattr(site.path(kind), spec.name)
    key = _key(sm, site.id, f"{kind.value}:{spec.name}")
    _sync(key, current)
    st.selectbox(
        spec.label, list(spec.choices), key=key, help=spec.help,
        format_func=spec.labels.get,
        on_change=_on_param, args=(sm, site.id, kind, spec.name, key),
    )
def _control_group(
    sm: StateManager,
    site: Site,
    kind: PathKind,
    primary: tuple[ParamSpec, ...],
    choices: tuple[ChoiceSpec, ...],
    advanced: tuple[ParamSpec, ...],
) -> None:
    for spec in primary:
        _slider(sm, site, kind, spec)
    for spec in choices:
        _choice(sm, site, kind, spec)
    with st.expander("Advanced hardware & path parameters"):
        for spec in advanced:
            _slider(sm, site, kind, spec)


def _fault_controls(sm: StateManager, site: Site) -> None:
    panel_title("Fault simulation")
    for fault, profile in FAULT_PROFILES.items():
        key = _key(sm, site.id, f"fault:{fault.value}")
        _sync(key, fault in site.faults)
        st.toggle(
            profile.label, key=key, help=profile.summary,
            on_change=_on_fault, args=(sm, site.id, fault, key),
        )


def _action_row(sm: StateManager, site: Site, offer: ActionOffer) -> None:
    label = f"{offer.spec.label}  ·  {offer.spec.eta_minutes:.0f} min"
    st.button(
        label, key=_key(sm, site.id, f"act:{offer.action.value}"),
        disabled=not offer.enabled, help=offer.spec.summary,
        on_click=_on_action, args=(sm, site.id, offer.action),
        **stretch_button_kwargs(),
    )
    if offer.work_order is not None:
        left = offer.work_order.completes_at - sm.state.sim_time
        note(f"{offer.work_order.wo_id} under way — arrives in {fmt_duration(left)}.")
    elif not offer.enabled:
        note(offer.reason)


def _field_actions(sm: StateManager, site: Site) -> None:
    panel_title("Field resolution")
    offers = sm.available_field_actions(site.id)
    if not offers:
        note("No field repair needed at this site.")
        return
    for offer in offers:
        _action_row(sm, site, offer)


def _controls(sm: StateManager, site: Site) -> None:
    access_tab, bh_tab = st.tabs(["Access antenna", "Microwave backhaul"])
    with access_tab:
        _control_group(sm, site, PathKind.ACCESS, ACCESS_PRIMARY, ACCESS_CHOICES, ACCESS_ADVANCED)
    with bh_tab:
        _control_group(sm, site, PathKind.BACKHAUL, BACKHAUL_PRIMARY, BACKHAUL_CHOICES, BACKHAUL_ADVANCED)
        rain_key = _key(sm, site.id, "rain")
        _sync(rain_key, float(site.rain_rate_mm_h))
        st.slider(
            f"{RAIN_PARAM.label} ({RAIN_PARAM.unit})",
            RAIN_PARAM.minimum, RAIN_PARAM.maximum, step=RAIN_PARAM.step,
            key=rain_key, format=RAIN_PARAM.fmt, help=RAIN_PARAM.help,
            on_change=_on_rain, args=(sm, site.id, rain_key),
        )
        note("Tropical coastal rain applies across the hop (ITU-R P.838).")

    _fault_controls(sm, site)
    _field_actions(sm, site)


# --------------------------------------------------------------------------- #
# Right column: KPI strip + four visual tabs
# --------------------------------------------------------------------------- #
def _rsrp_tone(site: Site) -> str:
    if not site.radio_on or (site.access_result and site.access_result.tx_disabled):
        return "bad"
    if site.rsl_dbm < -105:
        return "bad"
    if site.rsl_dbm < -95:
        return "warn"
    return "ok"


def _vswr_tone(site: Site) -> str:
    if site.vswr is None:
        return "neutral"
    if site.vswr > 2.0:
        return "bad"
    if site.vswr > 1.5:
        return "warn"
    return "ok"


def _margin_tone(margin: float | None) -> str:
    if margin is None or margin < 0:
        return "bad"
    if margin < 10:
        return "warn"
    return "ok"


def _bus_tone(site: Site) -> str:
    if site.power.source is PowerSource.NONE or site.battery_voltage < 44:
        return "bad"
    if site.power.source is PowerSource.BATTERY:
        return "warn"
    return "ok"
def _kpi_tiles(site: Site) -> None:
    access = site.access_result
    backhaul = site.backhaul_result
    rsrp = "off" if site.rsl_dbm <= -139.9 else f"{site.rsl_dbm:.1f}"
    rsrp_unit = "" if rsrp == "off" else "dBm"
    rsrp_hint = "transmitter off" if rsrp == "off" else "target >= -95 dBm"

    vswr = "—" if site.vswr is None else f"{site.vswr:.2f}"
    vswr_unit = "" if site.vswr is None else ":1"
    vswr_hint = "radio unpowered" if site.vswr is None else f"RL {access.return_loss_db:.1f} dB (spec <= 1.5)"

    margin = backhaul.fade_margin_db if backhaul else None
    margin_val = "—" if margin is None else f"{margin:.1f}"
    margin_unit = "" if margin is None else "dB"
    margin_hint = f"RSL {backhaul.rsl_dbm:.1f} dBm" if backhaul else ""

    source_name = {
        PowerSource.MAINS: "mains", PowerSource.GENERATOR: "generator",
        PowerSource.BATTERY: "battery", PowerSource.NONE: "no power",
    }[site.power.source]

    tiles = [
        tile_html("Cell-edge RSRP", rsrp, rsrp_unit, rsrp_hint, _rsrp_tone(site)),
        tile_html("Antenna VSWR", vswr, vswr_unit, vswr_hint, _vswr_tone(site)),
        tile_html("Backhaul fade margin", margin_val, margin_unit, margin_hint, _margin_tone(margin)),
        tile_html(
            "DC bus voltage", f"{site.battery_voltage:.1f}", "V",
            f"{source_name} · SoC {site.power.battery_soc_pct:.0f}%", _bus_tone(site),
        ),
    ]
    for col, html_card in zip(st.columns(4), tiles):
        with col:
            md(html_card)


def _visuals(sm: StateManager, site: Site) -> None:
    _kpi_tiles(site)
    st.markdown("<div style='height:.6rem'></div>", unsafe_allow_html=True)

    budget_tab, power_tab, history_tab, topo_tab = st.tabs(
        ["Link budget waterfall", "Power plant", "Telemetry history", "Network & events"]
    )
    with budget_tab:
        path_choice = st.radio(
            "Path", [PathKind.ACCESS, PathKind.BACKHAUL], horizontal=True,
            format_func=lambda k: "Access (BTS -> cell edge)" if k is PathKind.ACCESS else "Backhaul (site -> MSA-HUB)",
            key=_key(sm, site.id, "budget_path"), label_visibility="collapsed",
        )
        result = site.access_result if path_choice is PathKind.ACCESS else site.backhaul_result
        if result is not None:
            plotly_chart(charts.waterfall_figure(result), key=f"wf-{site.id}-{path_choice.value}")
            if result.tx_disabled:
                st.error(result.tx_disabled_reason)

    with power_tab:
        plotly_chart(charts.power_figure(site.power), key=f"pwr-{site.id}")
        hours = site.power.battery_capacity_ah * 48.0 * (site.power.battery_soc_pct / 100.0) / site.power.load_w
        note(
            f"Load {site.power.load_w:.0f} W · {site.power.battery_capacity_ah:.0f} Ah bank "
            f"(~{hours:.1f} h remaining from current SoC) · "
            f"generator {'on' if site.power.generator_running else 'off'} "
            f"({site.power.generator_fuel_pct:.0f}% fuel)."
        )

    with history_tab:
        samples = sm.state.history.get(site.id, [])
        plotly_chart(charts.history_figure(samples), key=f"hist-{site.id}")

    with topo_tab:
        plotly_chart(charts.topology_figure(sm.state.sites, site.id), key=f"topo-{site.id}")
        panel_title("Recent events")
        render_event_log(sm.recent_events(12))


# --------------------------------------------------------------------------- #
# Full-width tables below the workbench
# --------------------------------------------------------------------------- #
def _site_table(sm: StateManager) -> None:
    rows = []
    for s in sm.state.sites.values():
        rsrp = "off" if s.rsl_dbm <= -139.9 else f"{s.rsl_dbm:.1f} dBm"
        vswr = "—" if s.vswr is None else f"{s.vswr:.2f}:1"
        margin = s.backhaul_result.fade_margin_db if s.backhaul_result else None
        margin_s = "—" if margin is None else f"{margin:.1f} dB"
        faults = ", ".join(FAULT_PROFILES[f].label for f in s.faults) or "none"
        rows.append(
            f"<tr><td class='num'>{esc(s.id)}</td><td>{esc(s.name)}</td>"
            f"<td>{status_pill(s.status)}</td>"
            f"<td class='num'>{rsrp}</td><td class='num'>{vswr}</td>"
            f"<td class='num'>{margin_s}</td><td class='num'>{s.battery_voltage:.1f} V</td>"
            f"<td class='num'>{s.offered_load_pct:.0f}%</td><td>{esc(faults)}</td></tr>"
        )
    md(
        "<div class='pt-scroll'><table class='pt-table'><thead><tr>"
        "<th>Site</th><th>Area</th><th>Status</th><th>Cell RSRP</th><th>VSWR</th>"
        "<th>MW margin</th><th>DC bus</th><th>Load</th><th>Active faults</th>"
        "</tr></thead><tbody>" + "".join(rows) + "</tbody></table></div>"
    )


# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #
def render(sm: StateManager) -> None:
    sites = sm.state.sites
    st.session_state.setdefault(SITE_SESSION_KEY, sm.site_ids[0])
    if st.session_state[SITE_SESSION_KEY] not in sites:
        st.session_state[SITE_SESSION_KEY] = sm.site_ids[0]

    head, picker = st.columns([7, 5])
    with head:
        md(
            "<h3 style='margin:.2rem 0 0'>Department 1 — Field &amp; Transmission Maintenance</h3>"
            "<p class='pt-note'>Tune the radio and microwave links, inject faults, "
            "and dispatch technicians. Every change feeds the NOC in real time.</p>"
        )
    with picker:
        site_id = st.selectbox(
            "Managed site", sm.site_ids, key=SITE_SESSION_KEY,
            format_func=lambda sid: f"{sid}  ·  {sites[sid].name}  ({sites[sid].status.value})",
        )

    site = sm.site(site_id)
    md(
        f"<div style='margin:.2rem 0 .9rem;display:flex;gap:.6rem;align-items:center;flex-wrap:wrap'>"
        f"{status_pill(site.status)}"
        f"<strong>{esc(site.id)} — {esc(site.name)}</strong>"
        f"<span class='pt-note'>mgmt {esc(site.ip_address)} · "
        f"neighbours {', '.join(site.neighbors) or 'none'} · "
        f"sector load {site.offered_load_pct:.0f}%</span></div>"
    )

    controls, visuals = st.columns([4, 8], gap="large")
    with controls:
        _controls(sm, site)
    with visuals:
        _visuals(sm, site)

    render_site_rack(sm, site)

    panel_title("All managed sites")
    _site_table(sm)

    panel_title("Active alarms on this site")
    render_alarm_table(sm.active_alarms(site.id), sm.state.sim_time, show_site=False)

    render_guide()
