"""Department 2: RAN & RF Optimization (4G LTE / 5G NR Radio Access Layer).

Connects 3GPP mobility parameters (Event A3 Hysteresis & Time-to-Trigger) and
live physical-layer cell health from Department 1 to handover behavior, SINR,
user throughput, and CELL_KPI_DEGRADATION alarms in the Central NOC.
"""
from __future__ import annotations

import streamlit as st

from core.ran_math import ROUTE_WAYPOINTS, position_at_progress
from core.state_manager import StateManager
from core.thresholds import (
    DCR_TIERS,
    HOSR_TARGET_PCT,
    HYSTERESIS_RANGE,
    TTT_CHOICES_MS,
    UE_SPEED_RANGE,
)
from ui import ran_charts
from ui.compat import plotly_chart, stretch_button_kwargs
from ui.components import (
    esc,
    flash,
    md,
    note,
    panel_title,
    render_alarm_table,
    status_pill,
    tile_html,
)

from .ran_theory import render_guide


def _key(sm: StateManager, name: str) -> str:
    return f"d2:{sm.state.config_epoch}:{name}"


def _sync(key: str, current) -> None:
    seen = f"{key}:seen"
    if key not in st.session_state or st.session_state.get(seen) != current:
        st.session_state[key] = current
        st.session_state[seen] = current


def _on_hys(sm: StateManager, key: str) -> None:
    sm.set_ran_param("hysteresis_db", float(st.session_state[key]))


def _on_ttt(sm: StateManager, key: str) -> None:
    sm.set_ran_param("ttt_ms", float(st.session_state[key]))


def _on_speed(sm: StateManager, key: str) -> None:
    sm.set_ran_param("ue_speed_kmh", float(st.session_state[key]))


def _on_progress(sm: StateManager, key: str) -> None:
    sm.set_ran_param("ue_progress", float(st.session_state[key]) / 100.0)


def _on_load(sm: StateManager, site_id: str, key: str) -> None:
    sm.set_site_traffic_load(site_id, float(st.session_state[key]))


def _on_preset(sm: StateManager, hys: float, ttt: float, label: str) -> None:
    sm.set_ran_param("hysteresis_db", hys)
    sm.set_ran_param("ttt_ms", ttt)
    flash("info", f"Applied {label} (Hysteresis {hys:.1f} dB, TTT {ttt:.0f} ms).")


def _controls(sm: StateManager) -> None:
    cfg = sm.state.ran_config

    panel_title("Event A3 handover parameters")
    hys_key = _key(sm, "hys")
    _sync(hys_key, float(cfg.hysteresis_db))
    st.slider(
        "A3 Hysteresis (dB)",
        HYSTERESIS_RANGE[0], HYSTERESIS_RANGE[1], step=0.5, key=hys_key, format="%.1f",
        help="Margin by which neighbor RSRP must exceed serving RSRP before starting the TTT timer.",
        on_change=_on_hys, args=(sm, hys_key),
    )

    ttt_key = _key(sm, "ttt")
    _sync(ttt_key, int(cfg.ttt_ms))
    st.select_slider(
        "Time-to-Trigger — TTT (ms)",
        options=list(TTT_CHOICES_MS), key=ttt_key,
        help="Duration Event A3 must remain satisfied before the handover command is sent.",
        on_change=_on_ttt, args=(sm, ttt_key),
    )

    speed_key = _key(sm, "speed")
    _sync(speed_key, float(cfg.ue_speed_kmh))
    st.slider(
        "UE vehicle speed (km/h)",
        UE_SPEED_RANGE[0], UE_SPEED_RANGE[1], step=5.0, key=speed_key, format="%.0f",
        help="Higher speed shortens the time spent inside the cell overlap zone.",
        on_change=_on_speed, args=(sm, speed_key),
    )

    prog_key = _key(sm, "progress")
    _sync(prog_key, int(round(cfg.ue_progress * 100)))
    st.slider(
        "UE position along Mombasa route (%)",
        0, 100, step=1, key=prog_key, format="%d%%",
        help="Move the test handset manually along Changamwe -> CBD -> Nyali Bridge -> Nyali.",
        on_change=_on_progress, args=(sm, prog_key),
    )
    x, y, dist_km = position_at_progress(cfg.ue_progress)
    note(f"Current UE coordinates: ({x:+.2f} km, {y:+.2f} km) — {dist_km:.2f} km from {ROUTE_WAYPOINTS[0][2]}.")

    panel_title("Quick parameter presets")
    c1, c2, c3 = st.columns(3)
    with c1:
        st.button(
            "Balanced", key=_key(sm, "pre_bal"),
            on_click=_on_preset, args=(sm, 3.0, 320.0, "Balanced A3 profile"),
            **stretch_button_kwargs(),
        )
    with c2:
        st.button(
            "Too aggressive", key=_key(sm, "pre_agg"),
            help="Low hysteresis & short TTT: triggers ping-pong handovers.",
            on_click=_on_preset, args=(sm, 0.5, 40.0, "Aggressive (Ping-Pong) profile"),
            **stretch_button_kwargs(),
        )
    with c3:
        st.button(
            "Too sluggish", key=_key(sm, "pre_slg"),
            help="High hysteresis & long TTT: causes late handovers and dropped calls.",
            on_click=_on_preset, args=(sm, 8.0, 2560.0, "Sluggish (Late-HO) profile"),
            **stretch_button_kwargs(),
        )

    panel_title("Cell baseline traffic load (%)")
    note("Adjust sector traffic load or fail a tower in Field Maintenance to observe congestion.")
    for site in sm.state.sites.values():
        lkey = _key(sm, f"load_{site.id}")
        _sync(lkey, float(site.base_traffic_load_pct))
        st.slider(
            f"{site.id} {site.name}",
            10.0, 95.0, step=5.0, key=lkey, format="%.0f%%",
            on_change=_on_load, args=(sm, site.id, lkey),
        )
def _kpi_tiles(sm: StateManager) -> None:
    m = sm.state.ran_metrics
    if m is None:
        return

    hosr_tone = "ok" if m.hosr_pct >= HOSR_TARGET_PCT else ("warn" if m.hosr_pct >= 90.0 else "bad")
    dcr_tone = (
        "bad" if m.dcr_pct > DCR_TIERS[0].raise_at
        else ("warn" if m.dcr_pct > DCR_TIERS[1].raise_at else "ok")
    )
    pp_tone = "bad" if m.ping_pong_pct > 25.0 else ("warn" if m.ping_pong_pct > 10.0 else "ok")
    tput_tone = "ok" if m.avg_throughput_mbps >= 25.0 else ("warn" if m.avg_throughput_mbps >= 12.0 else "bad")

    tiles = [
        tile_html(
            "Handover success rate", f"{m.hosr_pct:.1f}", "%",
            f"{m.ho_successes}/{m.ho_attempts} attempts succeeded", hosr_tone,
        ),
        tile_html(
            "Drop call rate (DCR)", f"{m.dcr_pct:.2f}", "%",
            f"alarm above {DCR_TIERS[1].raise_at:.1f}% (worst: {m.worst_cell_id})", dcr_tone,
        ),
        tile_html(
            "Ping-pong handover rate", f"{m.ping_pong_pct:.1f}", "%",
            f"{m.ping_pong_count} rapid bounce-backs", pp_tone,
        ),
        tile_html(
            "Mean user throughput", f"{m.avg_throughput_mbps:.1f}", "Mbps",
            f"avg SINR {m.avg_sinr_db:.1f} dB (20 MHz)", tput_tone,
        ),
    ]
    for col, html_card in zip(st.columns(4), tiles):
        with col:
            md(html_card)


def _cascade_table(sm: StateManager) -> None:
    rows = []
    for site in sm.state.sites.values():
        extra = site.offered_load_pct - site.base_traffic_load_pct
        if site.status.value == "DOWN":
            detail = "Site DOWN — traffic spilled to neighbors"
        elif extra > 0.05:
            detail = f"Absorbing +{extra:.0f}% load from downed neighbor"
        else:
            detail = "Normal baseline traffic"
        congested = site.offered_load_pct > 100.0
        rsrp_str = "off" if site.rsl_dbm <= -139.9 else f"{site.rsl_dbm:.1f} dBm"
        rows.append(
            f"<tr><td class='num'>{esc(site.id)}</td><td>{esc(site.name)}</td>"
            f"<td>{status_pill(site.status)}</td>"
            f"<td class='num'>{rsrp_str}</td>"
            f"<td class='num'>{site.base_traffic_load_pct:.0f}%</td>"
            f"<td class='num'>{site.offered_load_pct:.0f}%"
            + (" <span class='pt-pill pt-critical'>Congested</span>" if congested else "")
            + f"</td><td>{esc(detail)}</td></tr>"
        )
    md(
        "<div class='pt-scroll'><table class='pt-table'><thead><tr>"
        "<th>Site</th><th>Area</th><th>Status</th><th>Cell-Edge RSRP</th>"
        "<th>Own Load</th><th>Offered Load</th><th>Cascade Status</th>"
        "</tr></thead><tbody>" + "".join(rows) + "</tbody></table></div>"
    )


def _handover_log(sm: StateManager) -> None:
    events = sm.state.ran_events
    if not events:
        note("No handover events triggered along the route with the current parameters.")
        return
    rows = []
    for ev in events:
        if ev.outcome in ("RLF_DROP", "HO_FAIL_LATE", "HO_FAIL_TARGET"):
            pill = f"<span class='pt-pill pt-critical'>{esc(ev.outcome)}</span>"
        elif ev.outcome == "PING_PONG":
            pill = f"<span class='pt-pill pt-major'>{esc(ev.outcome)}</span>"
        else:
            pill = f"<span class='pt-pill pt-up'>{esc(ev.outcome)}</span>"
        rows.append(
            f"<tr><td class='num'>{ev.distance_km:.2f} km</td>"
            f"<td class='num'>{ev.time_s:.1f} s</td>"
            f"<td class='num'>{esc(ev.from_cell)} &rarr; {esc(ev.to_cell)}</td>"
            f"<td>{pill}</td><td>{esc(ev.reason)}</td></tr>"
        )
    md(
        "<div class='pt-scroll'><table class='pt-table'><thead><tr>"
        "<th>Route Dist</th><th>Drive Time</th><th>Transition</th><th>Outcome</th><th>Diagnostic Note</th>"
        "</tr></thead><tbody>" + "".join(rows) + "</tbody></table></div>"
    )


def render(sm: StateManager) -> None:
    md(
        "<h3 style='margin:.2rem 0 0'>Department 2 — RAN &amp; RF Optimization (4G LTE / 5G NR)</h3>"
        "<p class='pt-note'>Tune 3GPP Event A3 mobility thresholds and monitor how physical faults "
        "in Department 1 cascade into coverage gaps, handovers, and dropped-call alarms.</p>"
    )

    _kpi_tiles(sm)
    st.markdown("<div style='height:.6rem'></div>", unsafe_allow_html=True)

    controls, visuals = st.columns([4, 8], gap="large")
    with controls:
        _controls(sm)
    with visuals:
        map_tab, rsrp_tab, ho_tab = st.tabs(
            ["2D Coverage & UE Route", "RSRP & Throughput Curve", "Handover Event Log"]
        )
        with map_tab:
            plotly_chart(
                ran_charts.coverage_map_figure(
                    sm.state.sites,
                    sm.state.ran_trace,
                    sm.state.ran_events,
                    sm.state.ran_config.ue_progress,
                ),
                key="d2-coverage-map",
            )
            note("Dashed/shrunk circles reflect live Department 1 EIRP or site outages. "
                 "Colored route segments show the active serving cell.")
        with rsrp_tab:
            plotly_chart(
                ran_charts.handover_rsrp_figure(sm.state.ran_trace, sm.state.ran_events),
                key="d2-rsrp-curve",
            )
            note("Dotted vertical lines mark handover executions (green), ping-pongs (orange), "
                 "and radio link failures (red).")
        with ho_tab:
            _handover_log(sm)

    panel_title("Cross-department cell load & neighbor cascade")
    _cascade_table(sm)

    panel_title("Active RAN & network alarms")
    render_alarm_table(sm.active_alarms(), sm.state.sim_time, show_site=True)

    render_guide()
