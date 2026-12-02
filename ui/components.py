"""Reusable UI pieces shared by every department view."""
from __future__ import annotations

import html
from datetime import datetime, timedelta
from typing import Iterable

import streamlit as st

from core.models import Alarm, Event, Role, Severity, SiteStatus
from core.state_manager import StateManager

ROLE_LABELS = {
    Role.NOC_L1: "Central NOC engineer (front office, L1)",
    Role.RF_RAN_L2: "RF and RAN optimization engineer (back office, L2)",
    Role.FIELD_FM: "Field and transmission maintenance engineer",
    Role.INSTRUCTOR: "Instructor (sandbox chaos mode)",
}


def esc(value: object) -> str:
    return html.escape(str(value))


def md(markup: str) -> None:
    st.markdown(markup, unsafe_allow_html=True)


# --------------------------------------------------------------------------- #
# Formatting
# --------------------------------------------------------------------------- #
def fmt_clock(moment: datetime) -> str:
    return moment.strftime("%H:%M:%S")


def fmt_date(moment: datetime) -> str:
    return moment.strftime("%a %d %b %Y")


def fmt_duration(delta: timedelta) -> str:
    total = int(abs(delta.total_seconds()))
    hours, rest = divmod(total, 3600)
    minutes = rest // 60
    if hours:
        return f"{hours} h {minutes:02d} min"
    return f"{minutes} min" if minutes else f"{total} s"


# --------------------------------------------------------------------------- #
# Pills
# --------------------------------------------------------------------------- #
def severity_pill(severity: Severity) -> str:
    return f'<span class="pt-pill pt-{severity.value.lower()}">{esc(severity.value.title())}</span>'


def status_pill(status: SiteStatus) -> str:
    return f'<span class="pt-pill pt-{status.value.lower()}">{esc(status.value.title())}</span>'


# --------------------------------------------------------------------------- #
# Banner and status bar
# --------------------------------------------------------------------------- #
def render_banner() -> None:
    md(
        '<div class="pt-banner">'
        "<h1>PwaniTel — Unified Telecom Network Operations &amp; Engineering Sandbox</h1>"
        "<p>Mombasa Island, Nyali, Changamwe and Likoni. Faults in the field become "
        "alarms in the NOC, and alarms have clocks.</p></div>"
    )


def render_status_bar(sm: StateManager) -> None:
    kpi = sm.kpis()
    state = sm.state
    in_service = len(state.sites) - kpi["sites_down"]
    speed = f"{state.time_scale:g}× speed" if state.running else "paused"
    md(
        '<div class="pt-status">'
        f'<div><div class="k">Network availability</div>'
        f'<div class="v">{kpi["availability_pct"]:.2f}%</div>'
        f'<div class="s">time-weighted since session start</div></div>'
        f'<div><div class="k">Sites in service</div>'
        f'<div class="v">{in_service} of {len(state.sites)}</div>'
        f'<div class="s">{kpi["sites_degraded"]} degraded, {kpi["sites_down"]} down</div></div>'
        f'<div><div class="k">Active critical and major alarms</div>'
        f'<div class="v"><span class="pt-crit">{kpi["critical"]}</span><small> critical</small>'
        f'<span class="pt-maj">{kpi["major"]}</span><small> major</small></div>'
        f'<div class="s">plus {kpi["minor"]} minor</div></div>'
        f'<div><div class="k">Open trouble tickets</div>'
        f'<div class="v">{kpi["open_tickets"]}</div>'
        f'<div class="s">none raised yet</div></div>'
        f'<div><div class="k">Simulation clock (EAT)</div>'
        f'<div class="v">{fmt_clock(state.sim_time)}</div>'
        f'<div class="s">{fmt_date(state.sim_time)}, {esc(speed)}</div></div>'
        "</div>"
    )


# --------------------------------------------------------------------------- #
# Tiles
# --------------------------------------------------------------------------- #
def tile_html(label: str, value: str, unit: str = "", hint: str = "", tone: str = "") -> str:
    unit_html = f'<span class="u">{esc(unit)}</span>' if unit else ""
    hint_html = f'<div class="h">{esc(hint)}</div>' if hint else "&nbsp;"
    return (
        f'<div class="pt-tile {esc(tone)}"><div class="k">{esc(label)}</div>'
        f'<div class="v">{esc(value)}{unit_html}</div>{hint_html}</div>'
    )


def render_tile(label: str, value: str, unit: str = "", hint: str = "", tone: str = "") -> None:
    md(tile_html(label, value, unit, hint, tone))


# --------------------------------------------------------------------------- #
# Alarm table (simulated ENM-style console)
# --------------------------------------------------------------------------- #
def _sla_cell(alarm: Alarm, now: datetime) -> str:
    if alarm.acknowledged:
        return "Acknowledged"
    remaining = alarm.sla_deadline - now
    if remaining.total_seconds() >= 0:
        return f"{fmt_duration(remaining)} left"
    return f'<span class="pt-late">Overdue {fmt_duration(remaining)}</span>'


def render_alarm_table(alarms: Iterable[Alarm], now: datetime, show_site: bool = True) -> None:
    rows = []
    for alarm in alarms:
        site_cell = f'<td class="num">{esc(alarm.site_id)}</td>' if show_site else ""
        rows.append(
            f'<tr class="sev-{alarm.severity.value.lower()}">'
            f'<td class="num">{esc(alarm.alarm_id)}</td>{site_cell}'
            f"<td>{severity_pill(alarm.severity)}</td>"
            f'<td>{esc(alarm.title)}<span class="sub">{esc(alarm.description)}</span></td>'
            f'<td class="num">{fmt_clock(alarm.created_at)}</td>'
            f'<td>{"Yes" if alarm.acknowledged else "No"}</td>'
            f'<td class="num">{_sla_cell(alarm, now)}</td></tr>'
        )
    if not rows:
        md('<div class="pt-empty"><h4>No active alarms</h4><p>Everything in this view is healthy.</p></div>')
        return
    site_head = "<th>Site</th>" if show_site else ""
    md(
        '<div class="pt-scroll"><table class="pt-table"><thead><tr>'
        f"<th>Alarm ID</th>{site_head}<th>Severity</th><th>Alarm</th><th>Raised</th>"
        "<th>Ack</th><th>Response SLA</th></tr></thead><tbody>"
        + "".join(rows)
        + "</tbody></table></div>"
    )


# --------------------------------------------------------------------------- #
# Event log and empty states
# --------------------------------------------------------------------------- #
def render_events(events: Iterable[Event]) -> None:
    items = [
        f'<li><span class="t">{fmt_clock(e.time)}</span>'
        f'<span class="s">{esc(e.site_id or "Network")}</span><span>{esc(e.message)}</span></li>'
        for e in events
    ]
    if not items:
        md('<p class="pt-note">Nothing has happened yet. Inject a fault or let the clock run.</p>')
        return
    md(f'<ul class="pt-events">{"".join(items)}</ul>')


def render_empty(title: str, body: str) -> None:
    md(f'<div class="pt-empty"><h4>{esc(title)}</h4><p>{esc(body)}</p></div>')


def panel_title(text: str) -> None:
    md(f'<div class="pt-panel-title">{esc(text)}</div>')


def note(text: str) -> None:
    md(f'<p class="pt-note">{esc(text)}</p>')


# --------------------------------------------------------------------------- #
# Flash messages (set in widget callbacks, shown on the next run)
# --------------------------------------------------------------------------- #
_FLASH_KEY = "_pwanitel_flash"


def flash(kind: str, message: str) -> None:
    """Queue a message; ``kind`` is one of success, info, warning, error."""
    st.session_state[_FLASH_KEY] = (kind, message)


def show_flash() -> None:
    pending = st.session_state.pop(_FLASH_KEY, None)
    if pending:
        kind, message = pending
        getattr(st, kind)(message)
