"""Compose the RF formulas into a full link budget for one radio path.

    EIRP = Ptx - feeder_loss - mismatch_loss + Gt - pointing_loss
    RSL  = EIRP - FSPL - clutter - rain + Gr - rx_losses
    RSRP = RSL - 10log10(12 N_RB)        (access path only)

The access path is the BTS sector reaching a handset at the cell edge, so its
received level is reported as RSRP. The backhaul path is a microwave hop from
the site to the aggregation hub, reported as RSL with a fade margin.
"""
from __future__ import annotations

from .faults import NO_EFFECTS, FaultEffects
from .models import LevelStep, PathKind, PathResult, RadioPathConfig
from .rf_math import (
    beamwidth_deg,
    feeder_attenuation_db,
    fspl_db,
    gamma_at_input,
    gamma_from_vswr,
    mismatch_loss_db,
    pointing_loss_db,
    rain_effective_path_km,
    rain_specific_attenuation_db_per_km,
    resource_element_split_db,
    return_loss_db,
    vswr_from_gamma,
)
from .thresholds import RSRP_FLOOR_DBM, VSWR_TX_SHUTDOWN

_GAMMA_MAX = 0.995


def compute_path(
    cfg: RadioPathConfig,
    rain_rate_mm_h: float = 0.0,
    fx: FaultEffects = NO_EFFECTS,
    powered: bool = True,
) -> PathResult:
    """Evaluate one radio path for the given configuration, weather and faults."""
    # ---- Transmit chain -----------------------------------------------------
    feeder_loss = (
        feeder_attenuation_db(cfg.feeder_length_m, cfg.feeder_type, cfg.freq_ghz)
        + cfg.connector_loss_db
        + fx.extra_feeder_loss_db
    )
    gamma_load = min(_GAMMA_MAX, gamma_from_vswr(cfg.antenna_vswr) + fx.gamma_fault)
    gamma_in = gamma_at_input(gamma_load, feeder_loss)
    vswr_in = vswr_from_gamma(gamma_in)
    rl = return_loss_db(gamma_in)
    mismatch = mismatch_loss_db(gamma_load)

    if cfg.kind is PathKind.BACKHAUL:
        hpbw = beamwidth_deg(cfg.tx_gain_dbi)
        offset = cfg.pointing_offset_deg + fx.pointing_hpbw_fraction * hpbw
        pointing = pointing_loss_db(offset, cfg.tx_gain_dbi)
    else:
        hpbw = offset = pointing = 0.0

    tx_disabled, reason = False, ""
    if not powered:
        tx_disabled, reason = True, "no DC power"
    elif vswr_in >= VSWR_TX_SHUTDOWN:
        tx_disabled, reason = True, f"PA protection at VSWR {vswr_in:.1f}:1"

    eirp = cfg.tx_power_dbm - feeder_loss - mismatch + cfg.tx_gain_dbi - pointing

    # ---- Path and receive chain --------------------------------------------
    fspl = fspl_db(cfg.distance_km, cfg.freq_ghz)
    clutter = cfg.clutter_loss_db
    rain_gamma = rain_specific_attenuation_db_per_km(cfg.freq_ghz, rain_rate_mm_h, cfg.polarization)
    rain_eff = rain_effective_path_km(cfg.distance_km, rain_rate_mm_h) if rain_rate_mm_h > 0 else 0.0
    rain_loss = rain_gamma * rain_eff

    re_split = (
        resource_element_split_db(cfg.bandwidth_mhz) if cfg.kind is PathKind.ACCESS else 0.0
    )
    rsl_total = eirp - fspl - clutter - rain_loss + cfg.rx_gain_dbi - cfg.rx_losses_db
    rsl_reported = RSRP_FLOOR_DBM if tx_disabled else max(RSRP_FLOOR_DBM, rsl_total - re_split)

    fade_margin = fade_depth = None
    if cfg.kind is PathKind.BACKHAUL:
        fade_margin = rsl_reported - cfg.rx_threshold_dbm
        design = cfg.design_rsl_dbm
        fade_depth = max(0.0, design - rsl_reported) if design is not None else 0.0

    return PathResult(
        kind=cfg.kind,
        powered=powered,
        tx_disabled=tx_disabled,
        tx_disabled_reason=reason,
        feeder_loss_db=feeder_loss,
        mismatch_loss_db=mismatch,
        pointing_loss_db=pointing,
        beamwidth_deg=hpbw,
        pointing_offset_deg=offset,
        eirp_dbm=None if tx_disabled else eirp,
        fspl_db=fspl,
        clutter_loss_db=clutter,
        rain_specific_db_per_km=rain_gamma,
        rain_effective_km=rain_eff,
        rain_loss_db=rain_loss,
        rx_gain_dbi=cfg.rx_gain_dbi,
        rx_losses_db=cfg.rx_losses_db,
        rsl_total_dbm=rsl_total if not tx_disabled else RSRP_FLOOR_DBM,
        re_split_db=re_split,
        rsl_dbm=rsl_reported,
        vswr=vswr_in,
        gamma_load=gamma_load,
        gamma_input=gamma_in,
        return_loss_db=rl,
        fade_margin_db=fade_margin,
        fade_depth_db=fade_depth,
        waterfall=_level_steps(cfg, fx, feeder_loss, mismatch, pointing, fspl, rain_loss, re_split),
    )


def _level_steps(
    cfg: RadioPathConfig,
    fx: FaultEffects,
    feeder_loss: float,
    mismatch: float,
    pointing: float,
    fspl: float,
    rain_loss: float,
    re_split: float,
) -> list[LevelStep]:
    """Build the level diagram assuming the transmitter is keyed on.

    Terms below 0.05 dB are folded into the neighbouring bar rather than drawn
    or dropped, so the diagram always sums exactly to the reported level.
    """
    show_mismatch = mismatch >= 0.05
    show_pointing = pointing >= 0.05
    show_rain = rain_loss >= 0.05

    steps: list[LevelStep] = []
    level = cfg.tx_power_dbm
    steps.append(LevelStep("Radio output", "start", 0.0, level))

    def delta(label: str, change: float, tone: str) -> None:
        nonlocal level
        level += change
        steps.append(LevelStep(label, "delta", change, level, tone))

    delta(
        "Feeder and connectors",
        -(feeder_loss + (0.0 if show_mismatch else mismatch)),
        "impair" if fx.extra_feeder_loss_db > 0 else "loss",
    )
    if show_mismatch:
        delta("Antenna mismatch", -mismatch, "impair" if mismatch >= 0.5 else "loss")
    delta("Antenna gain", cfg.tx_gain_dbi - (0.0 if show_pointing else pointing), "gain")
    if show_pointing:
        delta("Dish misalignment", -pointing, "impair")
    steps.append(LevelStep("EIRP", "subtotal", 0.0, level))

    delta("Free-space loss", -(fspl + (0.0 if show_rain else rain_loss)), "loss")
    if cfg.clutter_loss_db > 0:
        delta("Clutter and shadowing", -cfg.clutter_loss_db, "loss")
    if show_rain:
        delta("Rain fade", -rain_loss, "impair" if rain_loss >= 3.0 else "loss")
    delta("Receive antenna gain", cfg.rx_gain_dbi, "gain")
    if cfg.rx_losses_db > 0:
        delta("Receive-side losses", -cfg.rx_losses_db, "loss")

    if cfg.kind is PathKind.ACCESS:
        delta("Spread over subcarriers", -re_split, "loss")
        steps.append(LevelStep("RSRP", "end", 0.0, level))
    else:
        steps.append(LevelStep("RSL", "end", 0.0, level))
    return steps
