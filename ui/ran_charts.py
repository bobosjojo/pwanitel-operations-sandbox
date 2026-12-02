"""Plotly figures for Department 2: RAN & RF Optimization."""
from __future__ import annotations

import plotly.graph_objects as go
from plotly.subplots import make_subplots

from core.models import HandoverEvent, RanTracePoint, Site, SiteStatus
from core.ran_math import RLF_RSRP_DBM, ROUTE_WAYPOINTS, TOWER_COORDS_KM
from .theme import FONT_STACK, PALETTE

_CELL_COLORS = {
    "MSA-01": "#0B7A75",  # Monsoon teal (Mombasa CBD)
    "MSA-02": "#2563EB",  # Coastal blue (Nyali)
    "MSA-03": "#7C3AED",  # Violet (Changamwe)
    "MSA-04": "#6F8391",  # Slate (Likoni)
}
_GRID = "#DDE5E9"


def _style(fig: go.Figure, height: int) -> go.Figure:
    fig.update_layout(
        height=height,
        margin=dict(l=10, r=14, t=32, b=12),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family=FONT_STACK, size=12, color=PALETTE["ink"]),
    )
    return fig


def coverage_map_figure(
    sites: dict[str, Site],
    trace: list[RanTracePoint],
    events: list[HandoverEvent],
    ue_progress: float,
) -> go.Figure:
    """2D Mombasa site map showing cell coverage rings, UE drive route, and HO points."""
    fig = go.Figure()

    # Cell coverage footprints (radius scales with live cell-edge RSRP)
    for sid, (tx, ty) in TOWER_COORDS_KM.items():
        site = sites.get(sid)
        if site is None:
            continue
        is_down = site.status is SiteStatus.DOWN or not site.radio_on
        radius_km = 0.25 if is_down else max(0.6, min(2.3, 1.55 + (site.rsl_dbm + 89.0) * 0.04))
        color = PALETTE["critical"] if is_down else _CELL_COLORS.get(sid, PALETTE["accent"])
        fig.add_shape(
            type="circle",
            xref="x", yref="y",
            x0=tx - radius_km, y0=ty - radius_km,
            x1=tx + radius_km, y1=ty + radius_km,
            fillcolor=color,
            opacity=0.08 if is_down else 0.11,
            line=dict(color=color, width=1.5, dash="dot" if is_down else "solid"),
        )

    # Drive-test route colored by active serving cell
    if trace:
        for sid in ("MSA-03", "MSA-01", "MSA-02"):
            seg_x = [p.x_km if p.serving_cell == sid else None for p in trace]
            seg_y = [p.y_km if p.serving_cell == sid else None for p in trace]
            fig.add_trace(
                go.Scatter(
                    x=seg_x, y=seg_y, mode="lines",
                    name=f"Served by {sid}",
                    line=dict(color=_CELL_COLORS[sid], width=4.5),
                    hovertemplate=f"Serving: {sid}<br>x=%{{x:.2f}} km, y=%{{y:.2f}} km<extra></extra>",
                )
            )

    # Route landmarks
    fig.add_trace(
        go.Scatter(
            x=[w[0] for w in ROUTE_WAYPOINTS],
            y=[w[1] for w in ROUTE_WAYPOINTS],
            mode="markers+text",
            text=[w[2] for w in ROUTE_WAYPOINTS],
            textposition="bottom center",
            textfont=dict(size=10, color=PALETTE["muted"]),
            marker=dict(size=6, color=PALETTE["slate"]),
            showlegend=False,
            hoverinfo="skip",
        )
    )

    # Handover & RLF markers on the map
    if trace and events:
        for ev in events:
            nearest = min(trace, key=lambda p: abs(p.distance_km - ev.distance_km))
            is_bad = ev.outcome in ("RLF_DROP", "HO_FAIL_LATE", "HO_FAIL_TARGET")
            is_pp = ev.outcome == "PING_PONG"
            marker_color = PALETTE["critical"] if is_bad else (PALETTE["major"] if is_pp else PALETTE["ok"])
            symbol = "x" if is_bad else ("diamond" if is_pp else "circle")
            fig.add_trace(
                go.Scatter(
                    x=[nearest.x_km], y=[nearest.y_km],
                    mode="markers",
                    marker=dict(size=10, color=marker_color, symbol=symbol, line=dict(width=1.5, color="#FFFFFF")),
                    name=ev.outcome,
                    showlegend=False,
                    hovertemplate=(
                        f"<b>{ev.outcome}</b> at {ev.distance_km:.2f} km<br>"
                        f"{ev.from_cell} -> {ev.to_cell}<br>{ev.reason}<extra></extra>"
                    ),
                )
            )

    # Tower markers
    for sid, (tx, ty) in TOWER_COORDS_KM.items():
        site = sites.get(sid)
        if site is None:
            continue
        is_down = site.status is SiteStatus.DOWN
        fig.add_trace(
            go.Scatter(
                x=[tx], y=[ty],
                mode="markers+text",
                text=[f"<b>{sid}</b> ({site.status.value})"],
                textposition="top center",
                textfont=dict(size=11, color=PALETTE["critical"] if is_down else PALETTE["ink"]),
                marker=dict(
                    size=14,
                    symbol="triangle-up",
                    color=PALETTE["critical"] if is_down else _CELL_COLORS.get(sid, PALETTE["accent"]),
                    line=dict(width=1.5, color="#FFFFFF"),
                ),
                showlegend=False,
                hovertemplate=(
                    f"<b>{sid} {site.name}</b><br>"
                    f"Status: {site.status.value}<br>"
                    f"Load: {site.offered_load_pct:.0f}%<extra></extra>"
                ),
            )
        )

    # Current UE position marker
    if trace:
        idx = min(int(round(min(max(ue_progress, 0.0), 1.0) * (len(trace) - 1))), len(trace) - 1)
        cur = trace[idx]
        fig.add_trace(
            go.Scatter(
                x=[cur.x_km], y=[cur.y_km],
                mode="markers+text",
                text=["UE"],
                textposition="middle right",
                textfont=dict(size=11, color=PALETTE["ink"]),
                marker=dict(size=13, color="#111827", symbol="circle-dot", line=dict(width=2, color="#FACC15")),
                name="Active UE",
                hovertemplate=(
                    f"<b>Active UE</b> ({cur.distance_km:.2f} km)<br>"
                    f"Serving: {cur.serving_cell}<br>"
                    f"SINR: {cur.sinr_db:.1f} dB | Tput: {cur.throughput_mbps:.1f} Mbps<extra></extra>"
                ),
            )
        )

    fig.update_xaxes(title="East–West offset from Mombasa CBD (km)", gridcolor=_GRID, zeroline=False, range=[-3.8, 3.8])
    fig.update_yaxes(title="North–South offset (km)", gridcolor=_GRID, zeroline=False, range=[-3.4, 3.0], scaleanchor="x", scaleratio=1)
    fig.update_layout(
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
    )
    return _style(fig, 410)


def handover_rsrp_figure(trace: list[RanTracePoint], events: list[HandoverEvent]) -> go.Figure:
    """Stacked RSRP handover curves (top) and user throughput along route (bottom)."""
    fig = make_subplots(
        rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.14,
        row_heights=[0.62, 0.38],
        subplot_titles=("Serving & Neighbor Cell RSRP along Route (dBm)", "User Throughput (Mbps)"),
    )
    if not trace:
        return _style(fig, 440)

    dists = [p.distance_km for p in trace]
    for sid, label in (("MSA-03", "MSA-03 Changamwe"), ("MSA-01", "MSA-01 Mombasa CBD"), ("MSA-02", "MSA-02 Nyali")):
        fig.add_trace(
            go.Scatter(
                x=dists,
                y=[p.rsrp_by_cell.get(sid, -140.0) for p in trace],
                mode="lines",
                name=label,
                line=dict(color=_CELL_COLORS[sid], width=2.2),
                hovertemplate=f"{label}<br>d=%{{x:.2f}} km: %{{y:.1f}} dBm<extra></extra>",
            ),
            row=1, col=1,
        )

    fig.add_hline(
        y=RLF_RSRP_DBM, line_dash="dash", line_color=PALETTE["critical"],
        annotation_text="RLF threshold (-108 dBm)", annotation_position="bottom right",
        annotation_font=dict(size=11, color=PALETTE["critical"]),
        row=1, col=1,
    )

    # Vertical markers for handover events
    for ev in events:
        is_bad = ev.outcome in ("RLF_DROP", "HO_FAIL_LATE", "HO_FAIL_TARGET")
        color = PALETTE["critical"] if is_bad else (PALETTE["major"] if ev.outcome == "PING_PONG" else PALETTE["ok"])
        fig.add_vline(
            x=ev.distance_km, line_dash="dot", line_color=color, line_width=1.5, row=1, col=1,
        )

    # Throughput trace
    fig.add_trace(
        go.Scatter(
            x=dists,
            y=[p.throughput_mbps for p in trace],
            mode="lines",
            name="User Throughput",
            fill="tozeroy",
            fillcolor="rgba(11, 122, 117, 0.14)",
            line=dict(color=PALETTE["accent"], width=2.2),
            hovertemplate="d=%{x:.2f} km: %{y:.1f} Mbps<extra></extra>",
        ),
        row=2, col=1,
    )

    fig.update_yaxes(range=[-135, -55], title="RSRP (dBm)", gridcolor=_GRID, zeroline=False, row=1, col=1)
    fig.update_yaxes(title="Mbps", gridcolor=_GRID, zeroline=False, row=2, col=1)
    fig.update_xaxes(title="Distance along Mombasa drive route (km)", showgrid=False, row=2, col=1)
    fig.update_annotations(font=dict(size=12, color=PALETTE["muted"]))
    fig.update_layout(legend=dict(orientation="h", yanchor="bottom", y=1.04, xanchor="left", x=0))
    return _style(fig, 460)