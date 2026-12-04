"""Department 1: Field and Transmission Engineering.

The page is a lab bench for the physical layer. Controls on the left change the
shared network state through the StateManager; readouts on the right are
recomputed from that state on every run, so a slider, a fault toggle, a field
action and the passage of simulated time all flow through the same path.
"""
from __future__ import annotations

from datetime import timedelta

import streamlit as st

from core.faults import FAULT_PROFILES
from core.models import FaultType, PathKind, PowerSource, Site
from core.params import ADVANCED, CHOICES, PRIMARY, RAIN_PARAM, ChoiceSpec, ParamSpec
from core.power_model import estimate_autonomy_hours
from core.rf_math import FEEDER_TYPES, dbm_to_watts
from core.state_manager import SandboxError, StateManager
from core.thresholds import BATTERY_LOW_V, RSRP_TIERS, VSWR_TIERS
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
    render_events,
    status_pill,
    tile_html,
)

from ui.rack_visualizer import render_site_rack
from .field_theory import render_guide

PATH_LABELS = {
    PathKind.ACCESS.value: "RAN access (to handset)",
    PathKind.BACKHAUL.value: "Microwave backhaul (to hub)",
}
POWER_LABELS = {
    PowerSource.MAINS: "Commercial mains",
    PowerSource.GENERATOR: "Generator",
    PowerSource.BATTERY: "Battery",
    PowerSource.NONE: "No power",
}


# --------------------------------------------------------------------------- #
# Widget plumbing
# --------------------------------------------------------------------------- #
def _key(sm: StateManager, *parts: object) -> str:
    """Widget key that changes when the sandbox is reset, so widgets re-initialise."""
    return ":".join(("d1", str(sm.state.config_epoch), *map(str, parts)))


def _sync(key: str, current) -> None:
    """Push a manager-side value into a widget only when the manager changed it.

    Writing session state on every run makes Streamlit tell the browser to overwrite
    the widget each time the live fragment refreshes, which would snap a slider back
    if the timer fired in the middle of a drag. Writing only on a real change keeps
    the widget in step with the state (reset, completed field work) without that.
    """
    seen = f"{key}:seen"
    if key not in st.session_state or st.session_state.get(seen) != current:
        st.session_state[key] = current
        st.session_state[seen] = current


def _resync(key: str) -> None:
    """Force the next render to push the manager's value back into the widget."""
    st.session_state.pop(f"{key}:seen", None)


def _slider_format(step: float) -> str:
    if step >= 1:
        return "%.0f"
    return "%.2f" if step < 0.1 else "%.1f"


def _on_param(sm: StateManager, site_id: str, kind: PathKind, name: str, key: str) -> None:
    try:
        sm.set_path_param(site_id, kind, name, st.session_state[key])
    except (ValueError, KeyError) as exc:
        _resync(key)
        flash("error", f"Could not apply {name}: {exc}")


def _on_rain(sm: StateManager, site_id: str, key: str) -> None:
    try:
        sm.set_rain_rate(site_id, st.session_state[key])
    except ValueError as exc:
        _resync(key)
        flash("error", str(exc))


def _on_fault(sm: StateManager, site_id: str, fault: FaultType, key: str) -> None:
    if st.session_state[key]:
        sm.inject_fault(site_id, fault, source="field lab bench")
    else:
        sm.clear_fault(site_id, fault, reason="removed from the lab bench")


def _on_action(sm: StateManager, site_id: str, action) -> None:
    try:
        order = sm.start_field_action(site_id, action)
    except SandboxError as exc:
        flash("warning", str(exc))
        return
    minutes = (order.completes_at - order.created_at).total_seconds() / 60
    flash("success", f"{order.wo_id} dispatched to {site_id}. The technician arrives in "
                     f"about {minutes:.0f} simulated minutes.")


def _slider(sm: StateManager, site: Site, kind: PathKind, spec: ParamSpec) -> None:
    key = _key(sm, site.id, kind.value, spec.name)
    current = float(getattr(site.path(kind), spec.name))
    _sync(key, min(max(current, spec.minimum), spec.maximum))
    label = f"{spec.label} ({spec.unit})" if spec.unit else spec.label
    st.slider(
        label, spec.minimum, spec.maximum, step=spec.step, key=key,
        format=_slider_format(spec.step), help=spec.help or None,
        on_change=_on_param, args=(sm, site.id, kind, spec.name, key),
    )


def _choice_label(name: str, value) -> str:
    if name == "feeder_type":
        return FEEDER_TYPES[value].label
    if name == "freq_ghz":
        return f"{value:g} GHz"
    if name == "bandwidth_mhz":
        return f"{value:g} MHz"
    if name == "polarization":
        return {"V": "Vertical", "H": "Horizontal"}[value]
    return str(value)


def _choice(sm: StateManager, site: Site, kind: PathKind, spec: ChoiceSpec) -> None:
    key = _key(sm, site.id, kind.value, spec.name)
    current = getattr(site.path(kind), spec.name)
    options = list(spec.choices)
    if current not in options:
        options.append(current)
    _sync(key, current)
    st.selectbox(
        spec.label, options, key=key, help=spec.help or None,
        format_func=lambda v, n=spec.name: _choice_label(n, v),
        on_change=_on_param, args=(sm, site.id, kind, spec.name, key),
    )


# --------------------------------------------------------------------------- #
# Left column: controls
# --------------------------------------------------------------------------- #
def _controls(sm: StateManager, site: Site, kind: PathKind) -> None:
    cfg_result = site.access_result if kind is PathKind.ACCESS else site.backhaul_result

    panel_title("Link parameters")
    for spec in PRIMARY[kind]:
        _slider(sm, site, kind, spec)
    with st.expander("Path geometry and advanced settings"):
        for spec in ADVANCED[kind]:
            _slider(sm, site, kind, spec)
        for spec in CHOICES[kind]:
            _choice(sm, site, kind, spec)

    panel_title("Weather")
    key = _key(sm, site.id, "rain")
    _sync(key, min(max(site.rain_rate_mm_h, RAIN_PARAM.minimum), RAIN_PARAM.maximum))
    st.slider(
        f"{RAIN_PARAM.label} ({RAIN_PARAM.unit})", RAIN_PARAM.minimum, RAIN_PARAM.maximum,
        step=RAIN_PARAM.step, key=key, format="%.0f", help=RAIN_PARAM.help,
        on_change=_on_rain, args=(sm, site.id, key),
    )
    if cfg_result.rain_loss_db >= 0.05:
        note(f"Rain fade on this path: {cfg_result.rain_loss_db:.1f} dB "
             f"({cfg_result.rain_specific_db_per_km:.2f} dB/km over "
             f"{cfg_result.rain_effective_km:.1f} km of rain).")
    elif site.rain_rate_mm_h > 0:
        note("Rain fade on this path is negligible at this frequency. Switch to the microwave "
             "backhaul to see where rain bites.")
    else:
        note("Clear sky. Raise the rain rate and compare the access and backhaul paths.")

    panel_title("Fault injection")
    for fault, profile in FAULT_PROFILES.items():
        fault_key = _key(sm, site.id, "fault", fault.value)
        _sync(fault_key, fault in site.faults)
        st.toggle(
            profile.label, key=fault_key,
            on_change=_on_fault, args=(sm, site.id, fault, fault_key),
        )
        note(profile.summary)

    panel_title("Field resolution")
    offers = sm.available_field_actions(site.id)
    if not offers:
        note("No fault at this site needs a technician.")
    now = sm.state.sim_time
    for offer in offers:
        spec = offer.spec
        st.button(
            spec.label, key=_key(sm, site.id, "action", offer.action.value),
            disabled=not offer.enabled, help=offer.reason or spec.description,
            on_click=_on_action, args=(sm, site.id, offer.action), **stretch_button_kwargs(),
        )
        order = offer.work_order
        if order is None:
            note(f"{spec.description} About {spec.eta_minutes:.0f} simulated minutes.")
            continue
        total = (order.completes_at - order.created_at).total_seconds()
        done = (now - order.created_at).total_seconds()
        remaining = order.completes_at - now
        st.progress(
            min(max(done / total, 0.0), 1.0),
            text=f"Technician on the way, finished in {fmt_duration(remaining)}",
        )


# --------------------------------------------------------------------------- #
# Right column: readouts
# --------------------------------------------------------------------------- #
def _vswr_tone(vswr: float) -> str:
    if vswr > VSWR_TIERS[1].raise_at:
        return "bad"
    return "warn" if vswr > VSWR_TIERS[2].raise_at else "ok"


def _rsrp_tone(rsrp: float) -> str:
    if rsrp < RSRP_TIERS[1].raise_at:
        return "bad"
    return "warn" if rsrp < RSRP_TIERS[2].raise_at else "ok"


def _path_tiles(site: Site, kind: PathKind) -> list[str]:
    result = site.access_result if kind is PathKind.ACCESS else site.backhaul_result
    cfg = site.path(kind)
    if result.eirp_dbm is None:
        eirp = tile_html("EIRP", "off", hint=result.tx_disabled_reason, tone="bad")
    else:
        eirp = tile_html("EIRP", f"{result.eirp_dbm:.1f}", "dBm",
                         f"{dbm_to_watts(result.eirp_dbm):,.0f} W toward the far end")

    if kind is PathKind.ACCESS:
        clutter = f" plus {cfg.clutter_loss_db:.0f} dB clutter" if cfg.clutter_loss_db else ""
        fspl = tile_html("Free-space path loss", f"{result.fspl_db:.1f}", "dB",
                         f"{cfg.distance_km:.1f} km at {cfg.freq_ghz:g} GHz{clutter}")
        rsrp = tile_html("RSL reported as RSRP", f"{result.rsl_dbm:.1f}", "dBm",
                         "alarm below -95 dBm", _rsrp_tone(result.rsl_dbm))
        if site.radio_on:
            vswr = tile_html("VSWR at the radio port", f"{result.vswr:.2f}", ":1",
                             f"return loss {result.return_loss_db:.1f} dB", _vswr_tone(result.vswr))
        else:
            vswr = tile_html("VSWR at the radio port", "no reading", hint="radio is off")
        return [eirp, fspl, rsrp, vswr]

    fspl = tile_html("Free-space path loss", f"{result.fspl_db:.1f}", "dB",
                     f"{cfg.distance_km:.1f} km at {cfg.freq_ghz:g} GHz")
    rain = tile_html("Rain fade", f"{result.rain_loss_db:.1f}", "dB",
                     f"{result.rain_specific_db_per_km:.2f} dB/km")
    margin = result.fade_margin_db or 0.0
    tone = "bad" if margin < 0 else "warn" if (result.fade_depth_db or 0) > 6 else "ok"
    rsl = tile_html("RSL at the hub", f"{result.rsl_dbm:.1f}", "dBm",
                    f"fade margin {margin:.1f} dB", tone)
    return [eirp, fspl, rain, rsl]


def _power_tiles(site: Site) -> list[str]:
    power = site.power
    source_tone = {PowerSource.MAINS: "ok", PowerSource.GENERATOR: "warn",
                   PowerSource.BATTERY: "warn", PowerSource.NONE: "bad"}[power.source]
    grid = "mains healthy" if site.grid_ok else "mains failed"
    source = tile_html("Power source", POWER_LABELS[power.source], hint=grid, tone=source_tone)

    volts = site.battery_voltage
    v_tone = "bad" if volts < BATTERY_LOW_V else "warn" if power.source is PowerSource.BATTERY else "ok"
    bus = tile_html("DC bus voltage", f"{volts:.1f}", "V", f"battery alarm below {BATTERY_LOW_V:.0f} V", v_tone)

    soc = power.battery_soc_pct
    if power.source is PowerSource.BATTERY:
        hours = estimate_autonomy_hours(power)
        hint = f"about {fmt_duration(timedelta(hours=hours))} left at this load"
    elif power.source is PowerSource.NONE:
        hint = "disconnected at 42 V"
    else:
        hint = "charging" if soc < 99.5 else "full"
    soc_tone = "bad" if soc < 10 else "warn" if soc < 30 else "ok"
    charge = tile_html("Battery charge", f"{soc:.0f}", "%", hint, soc_tone)

    if power.generator_running and power.generator_fuel_pct > 0:
        gen_hint = "running"
    elif not power.generator_present:
        gen_hint = "no generator at this site"
    else:
        gen_hint = "stopped, manual start"
    fuel_tone = "bad" if power.generator_fuel_pct < 15 else "ok"
    generator = tile_html("Generator fuel", f"{power.generator_fuel_pct:.0f}", "%", gen_hint, fuel_tone)
    return [source, bus, charge, generator]


def _readouts(sm: StateManager, site: Site, kind: PathKind) -> None:
    result = site.access_result if kind is PathKind.ACCESS else site.backhaul_result
    cfg = site.path(kind)

    columns = st.columns(4)
    for column, tile in zip(columns, _path_tiles(site, kind)):
        with column:
            md(tile)
    if result.tx_disabled:
        st.warning(f"Transmitter off: {result.tx_disabled_reason}. The chart shows the budget as "
                   "if the radio were keyed on.")

    budget, power, history = st.tabs(["Link budget", "Power plant", "History"])
    samples = sm.state.history[site.id]

    with budget:
        plotly_chart(charts.link_budget_figure(result, cfg), key=f"d1-budget-{site.id}-{kind.value}")
        if kind is PathKind.ACCESS:
            note(f"RSRP is one resource element, {result.re_split_db:.1f} dB below the wideband level "
                 f"for a {cfg.bandwidth_mhz:g} MHz carrier. The VSWR at the radio is lower than at the "
                 "antenna because the feeder weakens the reflected wave on its way back.")
        else:
            note(f"Beamwidth {result.beamwidth_deg:.1f} degrees at {cfg.tx_gain_dbi:.1f} dBi. "
                 f"Pointing offset {result.pointing_offset_deg:.1f} degrees costs "
                 f"{result.pointing_loss_db:.1f} dB. A higher-gain dish has a narrower beam, so the same "
                 "twist costs more.")

    with power:
        for column, tile in zip(st.columns(4), _power_tiles(site)):
            with column:
                md(tile)
        plotly_chart(charts.battery_figure(samples), key=f"d1-battery-{site.id}")

    with history:
        plotly_chart(charts.history_figure(samples, kind), key=f"d1-history-{site.id}-{kind.value}")
        note("One sample per simulated minute, newest on the right.")


# --------------------------------------------------------------------------- #
# Page
# --------------------------------------------------------------------------- #
def _site_strip(sm: StateManager) -> None:
    """Read-only status overview. Kept out of the radio labels on purpose: a widget's
    identity depends on its labels, so live text there would reset the selection."""
    selected = st.session_state.get("d1_site", next(iter(sm.state.sites)))
    cards = []
    for site in sm.state.sites.values():
        signal = "no signal" if site.rsl_dbm <= -139.9 else f"RSRP {site.rsl_dbm:.0f} dBm"
        cards.append(
            f'<div class="pt-site{" sel" if site.id == selected else ""}">'
            f'<div class="n">{esc(site.id)}<span>{esc(site.name)}</span></div>'
            f"{status_pill(site.status)}"
            f'<div class="r">{signal}, DC {site.battery_voltage:.1f} V</div></div>'
        )
    md(f'<div class="pt-sites">{"".join(cards)}</div>')


def render(sm: StateManager) -> None:
    sites = sm.state.sites
    _site_strip(sm)
    st.radio(
        "Site", list(sites), key="d1_site", horizontal=True, label_visibility="collapsed",
        format_func=lambda sid: f"{sid} {sites[sid].name}",
    )
    site = sm.site(st.session_state["d1_site"])

    header, picker = st.columns([3, 2])
    with header:
        md(f"<h3 style='margin:.2rem 0 0'>{esc(site.id)} {esc(site.name)}</h3>"
           f"<p class='pt-note'>{esc(site.ip_address)}, homed to MSA-HUB. {status_pill(site.status)}"
           + ("&nbsp;<span class='pt-pill pt-neutral'>Maintenance window active</span>" if site.has_active_mw else "")
           + "</p>")
    with picker:
        st.radio(
            "Radio path", list(PATH_LABELS), key="d1_path", horizontal=True,
            format_func=PATH_LABELS.__getitem__,
        )
    kind = PathKind(st.session_state["d1_path"])

    controls, readouts = st.columns([4, 8], gap="large")
    with controls:
        _controls(sm, site, kind)
    with readouts:
        _readouts(sm, site, kind)

    render_site_rack(sm, site)

    panel_title(f"Active alarms at {site.id}")
    render_alarm_table(sm.active_alarms(site.id), sm.state.sim_time, show_site=False)

    panel_title("Recent events")
    render_events(sm.recent_events(12, site.id))

    render_guide()
