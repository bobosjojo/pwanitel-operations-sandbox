"""Department 3: Central Network Operations Center — NOC (MS TOP & ITIL Layer).

Provides L1 Front Office engineers with an Ericsson ENM-style active alarm
console, Change Management / Maintenance Window calendar verification, an
interactive diagnostic CLI terminal, Trouble Ticket routing, RCA generation,
and a live MS TOP performance scorecard.
"""
from __future__ import annotations

import streamlit as st

from core.models import AlarmStatus, Severity, Team, TicketStatus
from core.state_manager import SandboxError, StateManager
from ui.compat import stretch_button_kwargs
from ui.components import esc, flash, fmt_duration, md, note, panel_title, tile_html

from .noc_theory import render_guide

TEAM_LABELS = {
    Team.FIELD_MAINTENANCE: "Field Maintenance (FM — Dept 1)",
    Team.BACK_OFFICE_RF: "Back Office — RF & RAN Optimization (L2 — Dept 2)",
    Team.NOC_FO: "NOC Front Office (L1 Internal)",
}


def _sev_pill(sev: Severity) -> str:
    cls = {
        Severity.CRITICAL: "pt-critical",
        Severity.MAJOR: "pt-major",
        Severity.MINOR: "pt-minor",
    }[sev]
    return f'<span class="pt-pill {cls}">{esc(sev.value)}</span>'


def _scorecard_tiles(sm: StateManager) -> None:
    sc = sm.noc_scorecard()
    mttr_val = "—" if sc.mttr_minutes is None else f"{sc.mttr_minutes:.1f}"
    mttr_unit = "" if sc.mttr_minutes is None else "min"
    mttr_hint = (
        "close a resolved ticket to record MTTR"
        if sc.mttr_minutes is None
        else f"across {sc.closed_tickets} closed ticket(s)"
    )

    sla_tone = "ok" if sc.sla_compliance_pct >= 90.0 else ("warn" if sc.sla_compliance_pct >= 70.0 else "bad")
    route_tone = "ok" if sc.routing_accuracy_pct >= 90.0 else ("warn" if sc.routing_accuracy_pct >= 70.0 else "bad")
    false_tone = "ok" if sc.false_tickets_raised == 0 else "bad"

    tiles = [
        tile_html("Mean Time to Repair (MTTR)", mttr_val, mttr_unit, mttr_hint, "ok"),
        tile_html(
            "Response SLA compliance", f"{sc.sla_compliance_pct:.0f}", "%",
            "acknowledge alarms before SLA timer expires", sla_tone,
        ),
        tile_html(
            "Escalation routing accuracy", f"{sc.routing_accuracy_pct:.0f}", "%",
            f"{sc.total_tickets} total trouble ticket(s) raised", route_tone,
        ),
        tile_html(
            "False MW tickets", str(sc.false_tickets_raised), "",
            "0 target — check Maintenance Windows first", false_tone,
        ),
    ]
    for col, card in zip(st.columns(4), tiles):
        with col:
            md(card)


def _alarm_console(sm: StateManager) -> None:
    alarms = sm.active_alarms()
    if not alarms:
        note("All clear — no active alarms in the ENM console.")
        return

    now = sm.state.sim_time
    st.caption("Acknowledge incoming alarms immediately to stop the Response SLA clock.")
    for alarm in alarms:
        rem = alarm.sla_deadline - now
        if alarm.acknowledged:
            sla_str = "Acked (SLA met)"
        elif rem.total_seconds() <= 0:
            sla_str = f"BREACHED ({fmt_duration(rem)})"
        else:
            sla_str = f"{fmt_duration(rem)} left"

        mw_badge = " `[MW ACTIVE]`" if alarm.during_mw else ""
        c_info, c_sla, c_btn = st.columns([6, 3, 2])
        with c_info:
            md(
                f"{_sev_pill(alarm.severity)} <b>{esc(alarm.alarm_id)}</b> · "
                f"<b>{esc(alarm.site_id)}</b> — {esc(alarm.title)}{esc(mw_badge)}<br>"
                f"<span class='pt-note'>{esc(alarm.description)}</span>"
            )
        with c_sla:
            tone = "bad" if (not alarm.acknowledged and rem.total_seconds() <= 0) else "neutral"
            md(f"<span class='pt-pill pt-{tone}'>SLA: {esc(sla_str)}</span>")
        with c_btn:
            if alarm.acknowledged:
                st.button("Acknowledged", key=f"noc-ack-{alarm.alarm_id}", disabled=True, **stretch_button_kwargs())
            else:
                if st.button("Acknowledge", key=f"noc-ack-{alarm.alarm_id}", **stretch_button_kwargs()):
                    sm.acknowledge_alarm(alarm.alarm_id)
                    flash("info", f"Acknowledged {alarm.alarm_id}.")
                    st.rerun()


def _maintenance_schedule(sm: StateManager) -> None:
    windows = sm.state.maintenance_windows
    if not windows:
        note("No scheduled Maintenance Windows in the Change Management calendar.")
        return
    now = sm.state.sim_time
    rows = []
    for w in windows:
        active = w.approved and w.start <= now < w.end
        state_pill = (
            "<span class='pt-pill pt-major'>ACTIVE NOW</span>"
            if active
            else ("<span class='pt-pill pt-neutral'>UPCOMING</span>" if now < w.start else "<span class='pt-pill pt-up'>COMPLETED</span>")
        )
        rows.append(
            f"<tr><td class='num'>{esc(w.mw_id)}</td>"
            f"<td class='num'>{esc(w.change_id)}</td>"
            f"<td class='num'>{esc(', '.join(w.site_ids))}</td>"
            f"<td class='num'>{w.start.strftime('%H:%M')} – {w.end.strftime('%H:%M')} EAT</td>"
            f"<td>{state_pill}</td>"
            f"<td>{esc(w.description)}</td></tr>"
        )
    md(
        "<div class='pt-scroll'><table class='pt-table'><thead><tr>"
        "<th>MW ID</th><th>Change ID</th><th>Site(s)</th><th>Window</th><th>Status</th><th>Planned Work</th>"
        "</tr></thead><tbody>" + "".join(rows) + "</tbody></table></div>"
    )
def _diagnostic_cli(sm: StateManager) -> None:
    st.session_state.setdefault(
        "noc_cli_history",
        ["PwaniTel ENM Diagnostic Shell v2.4 — Type 'help' or click a quick command below."],
    )
    q1, q2, q3, q4 = st.columns(4)
    quick_cmds = [
        ("show_sites", "Show Sites"),
        ("ping MSA-01", "Ping MSA-01"),
        ("check_power_status MSA-01", "Power MSA-01"),
        ("get_alarm_log MSA-01", "Logs MSA-01"),
    ]
    for col, (cmd_text, label) in zip((q1, q2, q3, q4), quick_cmds):
        with col:
            if st.button(label, key=f"noc-qcmd-{label}", **stretch_button_kwargs()):
                out = sm.execute_noc_cli(cmd_text)
                st.session_state["noc_cli_history"].append(f"$ {cmd_text}\n{out}")

    with st.form("noc_cli_form", clear_on_submit=True):
        cmd_input = st.text_input(
            "Diagnostic Command",
            placeholder="e.g. ping 10.77.1.1 | traceroute MSA-02 | check_power_status MSA-04 | get_alarm_log MSA-01",
            label_visibility="collapsed",
        )
        submitted = st.form_submit_button("Run Command")
        if submitted and cmd_input.strip():
            out = sm.execute_noc_cli(cmd_input.strip())
            st.session_state["noc_cli_history"].append(f"$ {cmd_input.strip()}\n{out}")

    transcript = "\n\n".join(st.session_state["noc_cli_history"][-8:])
    st.code(transcript, language="bash")


def _ticketing_workbench(sm: StateManager) -> None:
    alarms = sm.active_alarms()
    if alarms:
        alarm_map = {a.alarm_id: a for a in alarms}
        sel_alarm_id = st.selectbox(
            "Select Active Alarm to Escalate",
            list(alarm_map),
            format_func=lambda aid: f"{aid} · {alarm_map[aid].site_id} — {alarm_map[aid].title} ({alarm_map[aid].severity.value})",
            key="noc_tt_alarm",
        )
        selected_alarm = alarm_map[sel_alarm_id]
        if selected_alarm.during_mw:
            st.warning(
                f"Maintenance Window active at {selected_alarm.site_id}! "
                "Under ITIL Change Enablement, planned work alarms should NOT become Incident tickets."
            )
        team = st.selectbox(
            "Assign Resolving Team",
            [Team.FIELD_MAINTENANCE, Team.BACK_OFFICE_RF, Team.NOC_FO],
            format_func=TEAM_LABELS.__getitem__,
            key="noc_tt_team",
        )
        notes = st.text_area(
            "L1 Triage & CLI Diagnostic Notes",
            placeholder="Record ping/traceroute/power findings before dispatching...",
            height=80,
            key="noc_tt_notes",
        )
        if st.button("Create & Dispatch Trouble Ticket", key="noc_tt_create", **stretch_button_kwargs()):
            try:
                tt = sm.create_trouble_ticket(sel_alarm_id, team, notes)
                flash("success", f"Created {tt.tt_id} and routed to {TEAM_LABELS[team]}.")
                st.rerun()
            except SandboxError as exc:
                flash("warning", str(exc))
    else:
        note("No active alarms requiring new Trouble Tickets.")
    st.divider()
    tickets = list(reversed(sm.state.tickets))
    if not tickets:
        note("No Trouble Tickets raised yet in this session.")
        return

    alarms_by_id = {a.alarm_id: a for a in sm.state.alarms}
    for tt in tickets:
        alarm = alarms_by_id.get(tt.alarm_id)
        alarm_cleared = alarm is not None and alarm.status is AlarmStatus.CLEARED
        status_pill = (
            "<span class='pt-pill pt-up'>CLOSED</span>"
            if tt.status is TicketStatus.CLOSED
            else ("<span class='pt-pill pt-up'>READY TO CLOSE (ALARM CLEARED)</span>" if alarm_cleared else "<span class='pt-pill pt-major'>IN PROGRESS</span>")
        )
        md(
            f"<b>{esc(tt.tt_id)}</b> · Site <b>{esc(tt.site_id)}</b> · "
            f"Alarm <b>{esc(tt.alarm_id)}</b> &rarr; {esc(TEAM_LABELS[tt.assigned_team])} {status_pill}"
        )
        if tt.status is not TicketStatus.CLOSED:
            if alarm_cleared:
                if st.button(f"Verify Service Restored & Close {tt.tt_id}", key=f"noc-close-{tt.tt_id}"):
                    try:
                        sm.close_trouble_ticket(tt.tt_id)
                        flash("success", f"{tt.tt_id} closed and Post-Incident RCA generated.")
                        st.rerun()
                    except SandboxError as exc:
                        flash("warning", str(exc))
            else:
                note("Awaiting resolution in target department before ticket can be verified & closed.")
        elif tt.rca_summary:
            with st.expander(f"View / Download RCA Report — {tt.tt_id}"):
                st.code(tt.rca_summary, language="text")
                st.download_button(
                    f"Download {tt.tt_id} RCA (.txt)",
                    data=tt.rca_summary,
                    file_name=f"{tt.tt_id}_RCA.txt",
                    mime="text/plain",
                    key=f"noc-dl-{tt.tt_id}",
                )


def render(sm: StateManager) -> None:
    md(
        "<h3 style='margin:.2rem 0 0'>Department 3 — Central NOC (MS TOP &amp; ITIL Service Operations)</h3>"
        "<p class='pt-note'>Monitor live ENM alarms, verify Maintenance Windows, run CLI diagnostics, "
        "route Trouble Tickets, and close restored incidents with an RCA report.</p>"
    )

    _scorecard_tiles(sm)
    st.markdown("<div style='height:.6rem'></div>", unsafe_allow_html=True)

    left, right = st.columns([6, 6], gap="large")
    with left:
        panel_title("Ericsson ENM — Active Alarm Console")
        _alarm_console(sm)

        panel_title("Change Management — Maintenance Window Schedule")
        _maintenance_schedule(sm)

    with right:
        panel_title("Diagnostic CLI Terminal")
        _diagnostic_cli(sm)

        panel_title("Trouble Ticketing, Escalation & RCA")
        _ticketing_workbench(sm)

    render_guide()
