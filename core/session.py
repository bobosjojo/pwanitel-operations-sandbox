"""Thin bridge between Streamlit's session and the StateManager.

This is the only module in ``core`` that imports Streamlit. Each browser
session gets its own StateManager, so students never see each other's faults.
"""
from __future__ import annotations

import streamlit as st

from .state_manager import StateManager

_KEY = "_pwanitel_state_manager"


def get_manager() -> StateManager:
    manager = st.session_state.get(_KEY)
    # isinstance guards against a stale object left over from a hot code reload.
    if not isinstance(manager, StateManager):
        manager = StateManager.with_default_network()
        st.session_state[_KEY] = manager
    return manager
