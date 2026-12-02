"""Small helpers that keep the UI working across Streamlit versions."""
from __future__ import annotations

import inspect
from typing import Any

import streamlit as st


def _stretch(fn: Any) -> dict:
    """Full-width kwargs: newer Streamlit uses width='stretch', older use_container_width."""
    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return {"use_container_width": True}
    return {"width": "stretch"} if "width" in params else {"use_container_width": True}


def plotly_chart(fig: Any, key: str | None = None) -> None:
    st.plotly_chart(fig, key=key, **_stretch(st.plotly_chart), config={"displayModeBar": False})


def stretch_button_kwargs() -> dict:
    return _stretch(st.button)
