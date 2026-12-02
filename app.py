"""PwaniTel Operations Sandbox: Streamlit entry point.

Run locally with:

    py -m streamlit run app.py

The page is a banner, a sidebar for role, missions, and clock, and one live
fragment that advances the simulation clock, redraws the global status bar and
renders the view for the selected role.
"""
from __future__ import annotations

import time

import streamlit as st

from core.models import Role
from core.session import get_manager
from core.state_manager import StateManager
from departments import central_noc, field_transmission, ran_optimization
from scenarios.missions import MISSIONS, launch_mission
from ui.compat import stretch_button_kwargs
from ui.components import ROLE_LABELS, flash, render_banner, render_status_bar, show_flash
from ui.previews import render_instructor_panel, render_mission_banner
from ui.theme import inject_theme

REFRESH_SECONDS = 2
SPEEDS = (1, 10, 60, 300, 600)


# --------------------------------------------------------------------------- #
# Sidebar callbacks
# --------------------------------------------------------------------------- #
def _speed_label(speed: int) -> str:
    if speed == 1:
        return "Real time (1×)"
    if speed % 60 == 0:
        return f"{speed}× (1 s = {speed // 60} min)"
    return f"{speed}×"


def _on_running(sm: StateManager) -> None:
    sm.set_running(st.session_state["sim_running"])


def _on_speed(sm: StateManager) -> None:
    sm.set_time_scale(st.session_state["sim_speed"])


def _on_reset(sm: StateManager) -> None:
    sm.reset()
    st.session_state.pop("active_mission_id", None)
    flash("info", "Sandbox reset to the healthy default network.")


def _on_load_mission(sm: StateManager) -> None:
    sel_mission = st.session_state["sidebar_mission_select"]
    m = launch_mission(sm, sel_mission)
    st.session_state["active_mission_id"] = m.id
    st.session_state["role"] = m.recommended_role.value
    flash("info", f"Started {m.title}.")


def render_sidebar(sm: StateManager) -> None:
    with st.sidebar:
        st.markdown("### Role")
        st.session_state.setdefault("role", Role.FIELD_FM.value)
        st.radio(
            "Viewing the network as", [role.value for role in Role], key="role",
            format_func=lambda value: ROLE_LABELS[Role(value)],
        )

        st.markdown("### Guided missions")
        mission_map = {m.id: f"{m.id.split('_')[0]}: {m.title.split('—')[-1].strip()}" for m in MISSIONS}
        st.selectbox(
            "Select training scenario",
            list(mission_map),
            format_func=mission_map.__getitem__,
            key="sidebar_mission_select",
            label_visibility="collapsed",
        )
        st.button(
            "Load mission",
            key="sidebar_mission_launch",
            on_click=_on_load_mission,
            args=(sm,),
            **stretch_button_kwargs(),
        )

        st.markdown("### Simulation clock")
        st.session_state["sim_running"] = sm.state.running
        st.toggle("Clock running", key="sim_running", on_change=_on_running, args=(sm,))
        speeds = sorted({*SPEEDS, int(sm.state.time_scale)})
        st.session_state["sim_speed"] = int(sm.state.time_scale)
        st.selectbox("Speed", speeds, key="sim_speed", format_func=_speed_label,
                     on_change=_on_speed, args=(sm,))
        st.button("Reset sandbox", on_click=_on_reset, args=(sm,), key="sim_reset",
                  **stretch_button_kwargs())


# --------------------------------------------------------------------------- #
# Live view
# --------------------------------------------------------------------------- #
def route(sm: StateManager) -> None:
    show_flash()
    render_mission_banner(sm)
    role = Role(st.session_state.get("role", Role.FIELD_FM.value))
    if role is Role.INSTRUCTOR:
        render_instructor_panel(sm)
    if role in (Role.FIELD_FM, Role.INSTRUCTOR):
        field_transmission.render(sm)
    elif role is Role.NOC_L1:
        central_noc.render(sm)
    else:
        ran_optimization.render(sm)


def main() -> None:
    st.set_page_config(
        page_title="PwaniTel Operations Sandbox", page_icon="📡", layout="wide",
        initial_sidebar_state="expanded",
    )
    sm = get_manager()
    inject_theme()
    render_sidebar(sm)
    render_banner()

    run_every = REFRESH_SECONDS if sm.state.running else None

    @st.fragment(run_every=run_every)
    def live() -> None:
        sm.advance_realtime(time.monotonic())
        render_status_bar(sm)
        route(sm)

    live()


main()
