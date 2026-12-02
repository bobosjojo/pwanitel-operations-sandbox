"""Plotly figures for Department 1.

The link-budget level diagram is the centrepiece: it shows the signal power as
it climbs through the transmit chain and falls through the path to the receiver,
with the alarm threshold drawn across it, so a student sees *where* a fault eats
the margin rather than only that an alarm fired.
"""
from __future__ import annotations

import math
from typing import Sequence

import plotly.graph_objects as go
from plotly.subplots import make_subplots

from core.models import PathKind, PathResult, RadioPathConfig, TelemetrySample
from core.thresholds import (
    BATTERY_LOW_V,
    BATTERY_LVD_V,
    MW_DEPTH_TIERS,
    RSRP_TIERS,
    VSWR_TIERS,
)

from .theme import FONT_STACK, PALETTE

_TONE_COLOR = {
    "gain": PALETTE["accent"],
    "loss": PALETTE["slate"],
    "impair": PALETTE["critical"],
    "neutral": PALETTE["slate"],
}
_ABSOLUTE_COLOR = {
    "start": PALETTE["ink"],
    "subtotal": "#3E5767",
    "end": PALETTE["accent_deep"],
}
_GRID = "#DDE5E9"


def _style(fig: go.Figure, height: int) -> go.Figure:
    fig.update_layout(
        height=height,
        margin=dict(l=8, r=8, t=24, b=8),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family=FONT_STACK, size=12, color=PALETTE["ink"]),
        showlegend=False,
    )
    return fig


def _end_color(result: PathResult, cfg: RadioPathConfig) -> str:
    """The final bar carries the verdict: teal when healthy, amber or red when not."""
    if cfg.kind is PathKind.ACCESS:
        if result.rsl_dbm < RSRP_TIERS[1].raise_at:
            return PALETTE["critical"]
        return PALETTE["minor"] if result.rsl_dbm < RSRP_TIERS[2].raise_at else PALETTE["accent"]
    margin = result.fade_margin_db if result.fade_margin_db is not None else 0.0
    depth = result.fade_depth_db or 0.0
    if margin < 0:
        return PALETTE["critical"]
    return PALETTE["minor"] if depth > MW_DEPTH_TIERS[-1].raise_at else PALETTE["accent"]


def link_budget_figure(result: PathResult, cfg: RadioPathConfig) -> go.Figure:
    """Horizontal level diagram: one row per budget line, top to bottom.

    Horizontal on purpose: step names stay readable at any column width, and
    the diagram reads like the budget table a student would write by hand.
    """
    steps = result.waterfall
    # (level, label, colour, which side of the line the label sits on)
    if cfg.kind is PathKind.ACCESS:
        target = RSRP_TIERS[-1].raise_at
        guides = [(target, f"Coverage target {target:.0f} dBm", PALETTE["minor"], "right")]
    else:
        guides = [(cfg.rx_threshold_dbm, f"Receiver threshold {cfg.rx_threshold_dbm:.0f} dBm",
                   PALETTE["critical"], "right")]
        if cfg.design_rsl_dbm is not None:
            guides.append((cfg.design_rsl_dbm, f"Commissioned RSL {cfg.design_rsl_dbm:.1f} dBm",
                           PALETTE["slate"], "left"))

    levels = [step.level_dbm for step in steps]
    floor = 10 * math.floor((min(levels + [g[0] for g in guides]) - 25) / 10)
    ceiling = 10 * math.ceil((max(levels) + 14) / 10)

    labels, bases, widths, colors, texts, positions, text_colors = [], [], [], [], [], [], []
    previous = steps[0].level_dbm
    for step in steps:
        labels.append(step.label)
        if step.kind in _ABSOLUTE_COLOR:
            bases.append(floor)
            widths.append(max(step.level_dbm - floor, 0.0))
            colors.append(_end_color(result, cfg) if step.kind == "end" else _ABSOLUTE_COLOR[step.kind])
            texts.append(f"<b>{step.level_dbm:.1f}</b>")
            positions.append("inside")        # long bars: the value sits inside the end
            text_colors.append("#FFFFFF")
        else:
            low, high = sorted((previous, step.level_dbm))
            bases.append(low)
            widths.append(high - low)
            colors.append(_TONE_COLOR.get(step.tone, PALETTE["slate"]))
            texts.append(f"{step.delta_db:+.1f}")
            positions.append("outside")
            text_colors.append(PALETTE["ink"])
        previous = step.level_dbm

    fig = go.Figure(go.Bar(
        y=labels, x=widths, base=bases, orientation="h", marker_color=colors, text=texts,
        textposition=positions, insidetextanchor="end", cliponaxis=False,
        textangle=0, constraintext="none",
        textfont=dict(color=text_colors, size=12), customdata=levels,
        hovertemplate="%{y}<br>Level after this step: %{customdata:.1f} dBm<extra></extra>",
    ))
    for level, text, color, side in guides:
        fig.add_vline(x=level, line_dash="dash", line_color=color, line_width=1.5, layer="below")
        fig.add_annotation(
            x=level, y=1, xref="x", yref="paper", yanchor="bottom", xanchor=side,
            text=text, showarrow=False, font=dict(color=color, size=12),
        )
    fig.update_xaxes(
        range=[floor, ceiling], title="Level (dBm)", title_standoff=8, gridcolor=_GRID,
        zeroline=False, automargin=True,
    )
    fig.update_yaxes(autorange="reversed", showgrid=False, automargin=True, tickfont=dict(size=12))
    fig.update_layout(bargap=0.22)
    _style(fig, 32 * len(steps) + 110)
    fig.update_layout(margin=dict(l=8, r=40, t=44, b=56))
    return fig


def battery_figure(samples: Sequence[TelemetrySample]) -> go.Figure:
    """DC bus voltage over simulated time, with the alarm and LVD thresholds."""
    fig = go.Figure(go.Scatter(
        x=[s.t for s in samples], y=[s.battery_voltage for s in samples], mode="lines",
        line=dict(color=PALETTE["accent"], width=2.5),
        hovertemplate="%{x|%H:%M}<br>%{y:.1f} V<extra></extra>",
    ))
    fig.add_hline(
        y=BATTERY_LOW_V, line_dash="dash", line_color=PALETTE["major"],
        annotation_text=f"Battery low alarm {BATTERY_LOW_V:.0f} V", annotation_position="top left",
        annotation_font=dict(color=PALETTE["major"], size=12),
    )
    fig.add_hline(
        y=BATTERY_LVD_V, line_dash="dash", line_color=PALETTE["critical"],
        annotation_text=f"Low-voltage disconnect {BATTERY_LVD_V:.0f} V",
        annotation_position="bottom left",
        annotation_font=dict(color=PALETTE["critical"], size=12),
    )
    fig.update_yaxes(range=[40, 56], title="DC bus (V)", title_standoff=10, gridcolor=_GRID,
                     zeroline=False, automargin=True)
    fig.update_xaxes(showgrid=False, title="Simulated time", automargin=True)
    return _style(fig, 330)


def history_figure(samples: Sequence[TelemetrySample], kind: PathKind) -> go.Figure:
    """Two stacked time series for the selected radio path."""
    if kind is PathKind.ACCESS:
        titles = ("Cell-edge RSRP (dBm)", "VSWR at the radio port")
        top = [s.rsl_dbm for s in samples]
        bottom = [s.vswr for s in samples]
        top_line = (RSRP_TIERS[-1].raise_at, PALETTE["minor"])
        bottom_line = (VSWR_TIERS[-1].raise_at, PALETTE["minor"])
    else:
        titles = ("Microwave RSL at the hub (dBm)", "Fade margin (dB)")
        top = [s.backhaul_rsl_dbm for s in samples]
        bottom = [s.fade_margin_db for s in samples]
        top_line = None
        bottom_line = (0.0, PALETTE["critical"])

    fig = make_subplots(
        rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.16, subplot_titles=titles,
    )
    times = [s.t for s in samples]
    for row, values in ((1, top), (2, bottom)):
        fig.add_trace(
            go.Scatter(
                x=times, y=values, mode="lines", connectgaps=False,
                line=dict(color=PALETTE["accent"], width=2.2),
            ),
            row=row, col=1,
        )
    for row, line in ((1, top_line), (2, bottom_line)):
        if line is not None:
            fig.add_hline(y=line[0], line_dash="dash", line_color=line[1], row=row, col=1)
    fig.update_yaxes(gridcolor=_GRID, zeroline=False, automargin=True)
    fig.update_xaxes(showgrid=False, automargin=True)
    fig.update_annotations(font=dict(size=12, color=PALETTE["muted"]))
    return _style(fig, 400)
