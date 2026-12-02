"""Instructor / Chaos Mode controls and Guided Mission briefing banner."""
from __future__ import annotations

from datetime import timedelta

import streamlit as st

from core.faults import FAULT_PROFILES
from core.models import MaintenanceWindow, Team, TicketStatus
from core.state_manager import StateManager
from scenarios.missions import MISSIONS, launch_mission
from .compat import stretch_button_kwargs
from .components import ROLE_LABELS, flash, note, panel_title


def _has_open_fm_ticket(sm: StateManager, site_id: str) -> bool:
    return any(
        tt.site_id == site_id
        and tt.assigned_team is Team.FIELD_MAINTENANCE
        and tt.status is not TicketStatus.CLOSED
        for tt in sm.state.tickets
    )


def render_mission_banner(sm: StateManager) -> None:
    """Display the active mission checklist across all department views when loaded."""
    active_id = st.session_state.get("active_mission_id")
    if not active_id:
        return
    mission = next((m for m in MISSIONS if m.id == active_id), None)
    if mission is None:
        return

    with st.expander(f"Active Scenario: {mission.title} ({mission.difficulty})", expanded=True):
        st.markdown(f"**Briefing:** {mission.summary}")
        st.markdown(f"**Suggested Starting Role:** {ROLE_LABELS[mission.recommended_role]}")
        steps_md = "\n".join(f"{idx}. {step}" for idx, step in enumerate(mission.steps, start=1))
        st.markdown(steps_md)
        if st.button("Clear active mission briefing", key="mission_clear_btn"):
            st.session_state.pop("active_mission_id", None)
            st.rerun()


def render_instructor_panel(sm: StateManager) -> None:
    """Instructor / Chaos Mode: fault injection, guided missions, MWs & MS TOP governance."""
    panel_title("Instructor — Guided Training Missions")
    m_cols = st.columns(len(MISSIONS))
    for col, mission in zip(m_cols, MISSIONS):
        with col:
            if st.button(
                f"{mission.id.split('_')[0]}: {mission.difficulty}",
                key=f"launch_{mission.id}",
                help=mission.title,
                **stretch_button_kwargs(),
            ):
                launch_mission(sm, mission.id)
                st.session_state["active_mission_id"] = mission.id
                flash("info", f"Loaded {mission.title}.")
                st.rerun()

    panel_title("Instructor — Chaos Mode & MS TOP Governance")
    c_chaos, c_clear, c_mw, c_gov = st.columns([2, 2, 3, 3])
    with c_chaos:
        if st.button("Inject random fault", key="chaos_inject", **stretch_button_kwargs()):
            picked = sm.inject_random_fault()
            if picked is None:
                flash("info", "Every fault is already active on every site.")
            else:
                site_id, fault = picked
                st.success(f"Injected {FAULT_PROFILES[fault].label} on {site_id}.")

    with c_clear:
        if st.button("Clear all faults", key="chaos_clear", **stretch_button_kwargs()):
            count = sm.clear_all_faults()
            flash("info", f"Cleared {count} active fault(s)." if count else "No active faults.")
    with c_mw:
        mw_site = st.selectbox("MW Site", sm.site_ids, key="inst_mw_site", label_visibility="collapsed")
        if st.button(f"Start 1h Maintenance Window ({mw_site})", key="inst_mw_add", **stretch_button_kwargs()):
            now = sm.state.sim_time
            idx = len(sm.state.maintenance_windows) + 1
            sm.add_maintenance_window(
                MaintenanceWindow(
                    mw_id=f"MW-{idx:03d}",
                    change_id=f"CHG-2026-{400 + idx}",
                    site_ids=[mw_site],
                    start=now,
                    end=now + timedelta(hours=1),
                    description=f"Instructor-scheduled maintenance window on {mw_site}",
                    approved=True,
                )
            )
            flash("info", f"Started approved 1-hour Maintenance Window on {mw_site}.")
    with c_gov:
        enforce = st.toggle(
            "Enforce MS TOP ticket dispatch",
            value=sm.dispatch_check is not None,
            key="inst_enforce_dispatch",
            help="When enabled, Field Technicians cannot start work until NOC L1 dispatches a Field Maintenance Trouble Ticket.",
        )
        sm.dispatch_check = (lambda sid: _has_open_fm_ticket(sm, sid)) if enforce else None
        note("Strict MS TOP mode: " + ("ON (NOC ticket required)" if enforce else "OFF (free lab mode)"))
