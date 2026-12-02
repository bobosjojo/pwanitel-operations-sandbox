"""Pure 3GPP LTE/5G RAN mobility, Event A3 handover, and KPI physics (Department 2)."""
from __future__ import annotations

import math
from dataclasses import dataclass

from .models import (
    HandoverEvent,
    PathKind,
    RanConfig,
    RanMetrics,
    RanTracePoint,
    Site,
    SiteStatus,
)
from .rf_math import fspl_db, resource_element_split_db
from .thresholds import RSRP_FLOOR_DBM

TOWER_COORDS_KM: dict[str, tuple[float, float]] = {
    "MSA-01": (0.0, 0.0),    # Mombasa CBD (Island)
    "MSA-02": (2.4, 1.4),    # Nyali (across Nyali Bridge)
    "MSA-03": (-2.6, 1.8),   # Changamwe (Makupa Causeway / West)
    "MSA-04": (0.2, -2.5),   # Likoni (South across ferry channel)
}

ROUTE_WAYPOINTS: tuple[tuple[float, float, str], ...] = (
    (-2.4, 1.6, "Changamwe Industrial"),
    (-1.4, 0.9, "Makupa Causeway"),
    (-0.2, 0.1, "Mombasa CBD"),
    (1.1, 0.7, "Nyali Bridge"),
    (2.3, 1.35, "Nyali Centre"),
)

RLF_RSRP_DBM = -103.5
THERMAL_NOISE_DBM = -104.5
PING_PONG_WINDOW_S = 8.0


@dataclass(frozen=True)
class RouteGeometry:
    points: list[tuple[float, float]]
    cumulative_km: list[float]
    total_km: float


def build_route_geometry(samples: int = 240) -> RouteGeometry:
    """Discretise the piecewise-linear Mombasa drive route into ``samples`` steps."""
    seg_lengths: list[float] = []
    for (x0, y0, _), (x1, y1, _) in zip(ROUTE_WAYPOINTS, ROUTE_WAYPOINTS[1:]):
        seg_lengths.append(math.hypot(x1 - x0, y1 - y0))
    total_km = sum(seg_lengths)

    points: list[tuple[float, float]] = []
    cumulative_km: list[float] = []
    for i in range(samples):
        target_d = total_km * i / max(samples - 1, 1)
        acc = 0.0
        for idx, seg_len in enumerate(seg_lengths):
            if acc + seg_len >= target_d or idx == len(seg_lengths) - 1:
                t = 0.0 if seg_len <= 0 else min(max((target_d - acc) / seg_len, 0.0), 1.0)
                x0, y0, _ = ROUTE_WAYPOINTS[idx]
                x1, y1, _ = ROUTE_WAYPOINTS[idx + 1]
                points.append((x0 + t * (x1 - x0), y0 + t * (y1 - y0)))
                cumulative_km.append(target_d)
                break
            acc += seg_len
    return RouteGeometry(points=points, cumulative_km=cumulative_km, total_km=total_km)


def position_at_progress(progress: float, geom: RouteGeometry | None = None) -> tuple[float, float, float]:
    """Return (x_km, y_km, distance_km) for normalised route progress in [0.0, 1.0]."""
    g = geom or build_route_geometry()
    p = min(max(progress, 0.0), 1.0)
    idx = min(int(round(p * (len(g.points) - 1))), len(g.points) - 1)
    x, y = g.points[idx]
    return x, y, g.cumulative_km[idx]


def _shadow_fading_db(x_km: float, y_km: float, site_id: str) -> float:
    """Deterministic spatially correlated shadow fading (+/- 3.8 dB) per cell."""
    phase = sum(ord(ch) for ch in site_id) * 0.37
    wave1 = math.sin(2.9 * x_km + 1.7 * y_km + phase)
    wave2 = math.cos(4.3 * x_km - 3.1 * y_km - 0.5 * phase)
    return 2.4 * wave1 + 1.4 * wave2


def compute_point_rsrp(site: Site, x_km: float, y_km: float) -> float:
    """Instantaneous RSRP (dBm) received by a UE at (x_km, y_km) from ``site``."""
    if site.status is SiteStatus.DOWN or not site.radio_on:
        return RSRP_FLOOR_DBM
    access = site.access_result
    if access is None or access.tx_disabled or access.eirp_dbm is None:
        return RSRP_FLOOR_DBM

    tx_x, tx_y = TOWER_COORDS_KM.get(site.id, (0.0, 0.0))
    dist_km = max(0.08, math.hypot(x_km - tx_x, y_km - tx_y))
    cfg = site.path(PathKind.ACCESS)

    eff_clutter = cfg.clutter_loss_db * min(1.35, max(0.55, dist_km / max(cfg.distance_km, 0.2)))
    path_loss = fspl_db(dist_km, cfg.freq_ghz) + eff_clutter + access.rain_loss_db
    wideband_rx = access.eirp_dbm - path_loss + cfg.rx_gain_dbi - cfg.rx_losses_db
    re_split = resource_element_split_db(cfg.bandwidth_mhz)
    shadow = _shadow_fading_db(x_km, y_km, site.id)
    return max(RSRP_FLOOR_DBM, wideband_rx - re_split + shadow)
def simulate_drive_test(
    sites: dict[str, Site],
    ran_cfg: RanConfig,
) -> tuple[list[RanTracePoint], list[HandoverEvent], RanMetrics]:
    """Run a full drive-test pass along the Mombasa route and compute RAN KPIs."""
    cluster_ids = [sid for sid in ("MSA-03", "MSA-01", "MSA-02") if sid in sites]
    geom = build_route_geometry(samples=240)
    speed_km_s = max(ran_cfg.ue_speed_kmh, 5.0) / 3600.0
    dt_step_s = (geom.total_km / max(len(geom.points) - 1, 1)) / speed_km_s
    ttt_s = ran_cfg.ttt_ms / 1000.0
    hys_db = ran_cfg.hysteresis_db

    x0, y0 = geom.points[0]
    init_rsrps = {sid: compute_point_rsrp(sites[sid], x0, y0) for sid in cluster_ids}
    serving_id = max(init_rsrps, key=init_rsrps.__getitem__)

    a3_candidate: str | None = None
    a3_timer_s = 0.0
    sim_elapsed_s = 0.0

    trace: list[RanTracePoint] = []
    events: list[HandoverEvent] = []
    last_ho_from: str | None = None
    last_ho_time: float = -1e9

    ho_attempts = 0
    ho_successes = 0
    ho_failures = 0
    ping_pong_count = 0
    sinr_samples: list[float] = []
    throughput_samples: list[float] = []

    for idx, (x, y) in enumerate(geom.points):
        dist_km = geom.cumulative_km[idx]
        rsrps = {sid: compute_point_rsrp(sites[sid], x, y) for sid in cluster_ids}

        if sites[serving_id].status is SiteStatus.DOWN or rsrps[serving_id] <= RSRP_FLOOR_DBM + 1.0:
            ho_attempts += 1
            ho_failures += 1
            best_alive = max(cluster_ids, key=rsrps.__getitem__)
            events.append(
                HandoverEvent(
                    distance_km=dist_km,
                    time_s=sim_elapsed_s,
                    from_cell=serving_id,
                    to_cell=best_alive,
                    outcome="RLF_DROP",
                    reason=f"{serving_id} outage caused sudden radio link drop",
                )
            )
            serving_id = best_alive
            a3_candidate = None
            a3_timer_s = 0.0

        s_rsrp = rsrps[serving_id]
        neighbors = [sid for sid in cluster_ids if sid != serving_id]
        best_nbr = max(neighbors, key=rsrps.__getitem__)
        n_rsrp = rsrps[best_nbr]

        if n_rsrp - hys_db > s_rsrp:
            if a3_candidate == best_nbr:
                a3_timer_s += dt_step_s
            else:
                a3_candidate = best_nbr
                a3_timer_s = dt_step_s

            if s_rsrp < RLF_RSRP_DBM and a3_timer_s < ttt_s:
                ho_attempts += 1
                ho_failures += 1
                events.append(
                    HandoverEvent(
                        distance_km=dist_km,
                        time_s=sim_elapsed_s,
                        from_cell=serving_id,
                        to_cell=best_nbr,
                        outcome="HO_FAIL_LATE",
                        reason=f"Serving RSRP ({s_rsrp:.1f} dBm) dropped below Q_out before TTT ({ran_cfg.ttt_ms:.0f} ms) expired",
                    )
                )
                serving_id = best_nbr
                a3_candidate = None
                a3_timer_s = 0.0
            elif a3_timer_s >= ttt_s:
                ho_attempts += 1
                target_site = sites[best_nbr]
                if target_site.status is SiteStatus.DOWN or n_rsrp < RLF_RSRP_DBM:
                    ho_failures += 1
                    events.append(
                        HandoverEvent(
                            distance_km=dist_km,
                            time_s=sim_elapsed_s,
                            from_cell=serving_id,
                            to_cell=best_nbr,
                            outcome="HO_FAIL_TARGET",
                            reason=f"Target cell {best_nbr} unavailable during execution",
                        )
                    )
                else:
                    ho_successes += 1
                    is_ping_pong = (
                        last_ho_from == best_nbr
                        and (sim_elapsed_s - last_ho_time) <= PING_PONG_WINDOW_S
                    )
                    if is_ping_pong:
                        ping_pong_count += 1
                    events.append(
                        HandoverEvent(
                            distance_km=dist_km,
                            time_s=sim_elapsed_s,
                            from_cell=serving_id,
                            to_cell=best_nbr,
                            outcome="PING_PONG" if is_ping_pong else "HO_SUCCESS",
                            reason=(
                                f"Rapid bounce back to {best_nbr} within {sim_elapsed_s - last_ho_time:.1f} s"
                                if is_ping_pong
                                else f"Event A3 satisfied (Hys {hys_db:.1f} dB, TTT {ran_cfg.ttt_ms:.0f} ms)"
                            ),
                        )
                    )
                    last_ho_from = serving_id
                    last_ho_time = sim_elapsed_s
                    serving_id = best_nbr
                a3_candidate = None
                a3_timer_s = 0.0
        else:
            a3_candidate = None
            a3_timer_s = 0.0

        s_rsrp = rsrps[serving_id]
        serving_site = sites[serving_id]
        n_rb = max(6.0, serving_site.access.bandwidth_mhz * 5.0)
        subcarrier_factor = 12.0 * n_rb
        sig_mw = (10.0 ** (s_rsrp / 10.0)) * subcarrier_factor

        interf_mw = 0.0
        for nid in cluster_ids:
            if nid != serving_id and sites[nid].status is not SiteStatus.DOWN:
                load_factor = max(0.15, sites[nid].cell_load_pct / 100.0)
                interf_mw += (10.0 ** (rsrps[nid] / 10.0)) * subcarrier_factor * load_factor * 0.45

        noise_mw = 10.0 ** (THERMAL_NOISE_DBM / 10.0)
        sinr_lin = sig_mw / max(interf_mw + noise_mw, 1e-15)
        sinr_db = 10.0 * math.log10(max(sinr_lin, 1e-4))

        bw_mhz = serving_site.access.bandwidth_mhz
        congestion_share = max(0.12, 1.0 - 0.78 * (serving_site.cell_load_pct / 100.0))
        if serving_site.offered_load_pct > 100.0:
            congestion_share *= 100.0 / serving_site.offered_load_pct
        spectral_eff = min(5.2, 0.72 * math.log2(1.0 + max(0.0, sinr_lin)))
        tput_mbps = 0.0 if s_rsrp < RLF_RSRP_DBM else bw_mhz * spectral_eff * congestion_share

        sinr_samples.append(sinr_db)
        throughput_samples.append(tput_mbps)

        trace.append(
            RanTracePoint(
                distance_km=dist_km,
                x_km=x,
                y_km=y,
                serving_cell=serving_id,
                rsrp_by_cell=rsrps,
                sinr_db=sinr_db,
                throughput_mbps=tput_mbps,
            )
        )
        sim_elapsed_s += dt_step_s

    hosr_pct = 100.0 if ho_attempts == 0 else (100.0 * ho_successes / ho_attempts)
    ping_pong_pct = 0.0 if ho_successes == 0 else (100.0 * ping_pong_count / ho_successes)

    low_sinr_ratio = sum(1 for s in sinr_samples if s < -3.0) / max(len(sinr_samples), 1)
    overload_penalty = sum(
        max(0.0, (s.offered_load_pct - 100.0) * 0.08) for s in sites.values()
    )
    dcr_pct = min(
        100.0,
        (ho_failures * 1.35) + (low_sinr_ratio * 6.5) + overload_penalty,
    )

    avg_tput = sum(throughput_samples) / max(len(throughput_samples), 1)
    avg_sinr = sum(sinr_samples) / max(len(sinr_samples), 1)

    worst_cell = max(
        cluster_ids,
        key=lambda sid: (
            1 if sites[sid].status is SiteStatus.DOWN else 0,
            sites[sid].offered_load_pct,
            -sites[sid].rsl_dbm,
        ),
    )

    metrics = RanMetrics(
        hosr_pct=hosr_pct,
        dcr_pct=dcr_pct,
        ping_pong_pct=ping_pong_pct,
        avg_throughput_mbps=avg_tput,
        avg_sinr_db=avg_sinr,
        ho_attempts=ho_attempts,
        ho_successes=ho_successes,
        ho_failures=ho_failures,
        ping_pong_count=ping_pong_count,
        worst_cell_id=worst_cell,
    )
    return trace, events, metrics
