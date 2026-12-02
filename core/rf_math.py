"""Pure RF and link-budget formulas used by Department 1.

No state, no Streamlit. Every function documents the equation it implements so
the code doubles as the "Theory-to-Practice" reference.
"""
from __future__ import annotations

import bisect
import math
from dataclasses import dataclass

SPEED_OF_LIGHT = 299_792_458.0

# FSPL(dB) = 20log10(d) + 20log10(f) + 20log10(4*pi/c) with d in km and f in GHz
# gives the familiar 92.45 dB constant.
_FSPL_CONSTANT_DB = 20.0 * math.log10(4.0 * math.pi * 1e3 * 1e9 / SPEED_OF_LIGHT)


# --------------------------------------------------------------------------- #
# dB helpers
# --------------------------------------------------------------------------- #
def db_to_linear(db: float) -> float:
    return 10.0 ** (db / 10.0)


def linear_to_db(x: float) -> float:
    if x <= 0:
        raise ValueError("linear_to_db needs a positive value")
    return 10.0 * math.log10(x)


def dbm_to_watts(dbm: float) -> float:
    return 10.0 ** ((dbm - 30.0) / 10.0)


def watts_to_dbm(watts: float) -> float:
    if watts <= 0:
        raise ValueError("watts_to_dbm needs a positive value")
    return 10.0 * math.log10(watts) + 30.0


# --------------------------------------------------------------------------- #
# Free-space path loss
# --------------------------------------------------------------------------- #
def fspl_db(distance_km: float, freq_ghz: float) -> float:
    """Free-space path loss: FSPL = 92.45 + 20log10(d_km) + 20log10(f_GHz)."""
    if distance_km <= 0 or freq_ghz <= 0:
        raise ValueError("distance and frequency must be positive")
    return _FSPL_CONSTANT_DB + 20.0 * math.log10(distance_km) + 20.0 * math.log10(freq_ghz)


# --------------------------------------------------------------------------- #
# Feeder loss
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class FeederType:
    key: str
    label: str
    atten_db_per_100m_at_1ghz: float


# Typical foam-dielectric coax values (datasheets differ slightly by vendor).
FEEDER_TYPES = {
    "1/2in": FeederType("1/2in", '1/2" coax', 7.1),
    "7/8in": FeederType("7/8in", '7/8" coax', 3.9),
    "1-5/8in": FeederType("1-5/8in", '1-5/8" coax', 2.3),
}


def feeder_attenuation_db(length_m: float, feeder_type: str, freq_ghz: float) -> float:
    """Coax attenuation, scaled with sqrt(f) (skin-effect dominated)."""
    if length_m < 0:
        raise ValueError("feeder length cannot be negative")
    try:
        per_100m_1ghz = FEEDER_TYPES[feeder_type].atten_db_per_100m_at_1ghz
    except KeyError as exc:
        raise ValueError(f"unknown feeder type: {feeder_type}") from exc
    return per_100m_1ghz * math.sqrt(freq_ghz) * length_m / 100.0


# --------------------------------------------------------------------------- #
# Reflection, VSWR, return loss, mismatch loss
# --------------------------------------------------------------------------- #
_GAMMA_MAX = 0.995
_VSWR_DISPLAY_MAX = 99.0


def gamma_from_vswr(vswr: float) -> float:
    """Reflection coefficient magnitude: |G| = (VSWR - 1) / (VSWR + 1)."""
    s = max(1.0, vswr)
    return (s - 1.0) / (s + 1.0)


def vswr_from_gamma(gamma: float) -> float:
    """VSWR = (1 + |G|) / (1 - |G|), capped at 99:1 for display."""
    g = min(max(gamma, 0.0), _GAMMA_MAX)
    return min(_VSWR_DISPLAY_MAX, (1.0 + g) / (1.0 - g))


def return_loss_db(gamma: float) -> float:
    """Return loss RL = -20log10(|G|), floored at |G| = 0.001 (60 dB)."""
    return -20.0 * math.log10(max(gamma, 1e-3))


def mismatch_loss_db(gamma: float) -> float:
    """Power not delivered because of reflection: ML = -10log10(1 - |G|^2)."""
    g = min(max(gamma, 0.0), _GAMMA_MAX)
    return -10.0 * math.log10(1.0 - g * g)


def gamma_at_input(gamma_load: float, one_way_loss_db: float) -> float:
    """Reflection coefficient seen at the radio port.

    A wave reflected at the far end crosses the feeder twice, so its amplitude
    is reduced by the *round-trip* loss (2 x one-way dB, voltage ratio):
    |G_in| = |G_load| * 10^(-A/10) where A is the one-way loss in dB.
    This is why a long, lossy feeder hides antenna-end faults.
    """
    return max(0.0, gamma_load) * 10.0 ** (-max(0.0, one_way_loss_db) / 10.0)


# --------------------------------------------------------------------------- #
# Rain attenuation (ITU-R P.838-3 coefficients, simplified path reduction)
# --------------------------------------------------------------------------- #
# Frequency GHz, kH, alphaH, kV, alphaV: rows transcribed from ITU-R P.838-3
# Table 5. Intermediate frequencies are interpolated (log f and log k, linear
# alpha) as the Recommendation prescribes. Verify against the Recommendation
# before using these numbers for real link design.
RAIN_TABLE: tuple[tuple[float, float, float, float, float], ...] = (
    (1.0, 0.0000259, 0.9691, 0.0000308, 0.8592),
    (2.0, 0.0000847, 1.0664, 0.0000998, 0.9490),
    (4.0, 0.0001071, 1.6009, 0.0002461, 1.2476),
    (6.0, 0.0007056, 1.5900, 0.0004878, 1.5728),
    (7.0, 0.001915, 1.4810, 0.001425, 1.4745),
    (8.0, 0.004115, 1.3905, 0.003450, 1.3797),
    (10.0, 0.01217, 1.2571, 0.01129, 1.2156),
    (11.0, 0.01772, 1.2140, 0.01731, 1.1617),
    (12.0, 0.02386, 1.1825, 0.02455, 1.1216),
    (13.0, 0.03041, 1.1586, 0.03266, 1.0901),
    (15.0, 0.04481, 1.1233, 0.05008, 1.0440),
    (18.0, 0.07078, 1.0818, 0.07708, 1.0025),
    (20.0, 0.09164, 1.0568, 0.09611, 0.9847),
    (23.0, 0.1286, 1.0214, 0.1284, 0.9630),
    (30.0, 0.2403, 0.9485, 0.2291, 0.9129),
    (35.0, 0.3374, 0.9047, 0.3224, 0.8761),
)
_RAIN_FREQS = [row[0] for row in RAIN_TABLE]


def rain_coefficients(freq_ghz: float, polarization: str = "V") -> tuple[float, float]:
    """Return (k, alpha) for the polarization ('H' or 'V') at ``freq_ghz``."""
    pol = polarization.upper()
    if pol not in ("H", "V"):
        raise ValueError("polarization must be 'H' or 'V'")
    col_k, col_a = (1, 2) if pol == "H" else (3, 4)
    f = min(max(freq_ghz, _RAIN_FREQS[0]), _RAIN_FREQS[-1])
    i = bisect.bisect_right(_RAIN_FREQS, f) - 1
    if i >= len(RAIN_TABLE) - 1:
        row = RAIN_TABLE[-1]
        return row[col_k], row[col_a]
    lo, hi = RAIN_TABLE[i], RAIN_TABLE[i + 1]
    t = (math.log10(f) - math.log10(lo[0])) / (math.log10(hi[0]) - math.log10(lo[0]))
    k = 10.0 ** (math.log10(lo[col_k]) + t * (math.log10(hi[col_k]) - math.log10(lo[col_k])))
    alpha = lo[col_a] + t * (hi[col_a] - lo[col_a])
    return k, alpha


def rain_specific_attenuation_db_per_km(
    freq_ghz: float, rain_rate_mm_h: float, polarization: str = "V"
) -> float:
    """Specific rain attenuation: gamma_R = k * R^alpha (dB/km)."""
    if rain_rate_mm_h <= 0:
        return 0.0
    k, alpha = rain_coefficients(freq_ghz, polarization)
    return k * rain_rate_mm_h ** alpha


def rain_effective_path_km(distance_km: float, rain_rate_mm_h: float) -> float:
    """Effective path length through a rain cell (simplified ITU-R P.530 factor).

    d_eff = d / (1 + d/d0) with d0 = 35 * exp(-0.015 * R), R capped at 100 mm/h.
    Rain cells are finite, so long hops are not wet along their whole length.
    """
    r = min(max(rain_rate_mm_h, 0.0), 100.0)
    d0 = 35.0 * math.exp(-0.015 * r)
    return distance_km / (1.0 + distance_km / d0)


def rain_attenuation_db(
    freq_ghz: float, distance_km: float, rain_rate_mm_h: float, polarization: str = "V"
) -> float:
    """Total rain fade on the path: gamma_R * d_eff."""
    if rain_rate_mm_h <= 0:
        return 0.0
    gamma = rain_specific_attenuation_db_per_km(freq_ghz, rain_rate_mm_h, polarization)
    return gamma * rain_effective_path_km(distance_km, rain_rate_mm_h)


# --------------------------------------------------------------------------- #
# Dish pointing
# --------------------------------------------------------------------------- #
def beamwidth_deg(gain_dbi: float) -> float:
    """Half-power beamwidth of a pencil beam: G ~ 27000 / theta^2 (theta in degrees)."""
    return math.sqrt(27000.0 / db_to_linear(gain_dbi))


def pointing_loss_db(offset_deg: float, gain_dbi: float, cap_db: float = 30.0) -> float:
    """Gain lost to pointing error: L = 12 * (offset / HPBW)^2, capped at sidelobe level."""
    if offset_deg <= 0:
        return 0.0
    ratio = offset_deg / beamwidth_deg(gain_dbi)
    return min(cap_db, 12.0 * ratio * ratio)


# --------------------------------------------------------------------------- #
# LTE RSRP vs wideband received level
# --------------------------------------------------------------------------- #
LTE_RESOURCE_BLOCKS = {1.4: 6, 3.0: 15, 5.0: 25, 10.0: 50, 15.0: 75, 20.0: 100}


def resource_element_split_db(bandwidth_mhz: float) -> float:
    """10log10(12 x N_RB): how far RSRP sits below the wideband level.

    RSRP is the power of ONE reference-signal resource element. With power spread
    evenly over 12 subcarriers x N_RB resource blocks, per-RE power is the total
    minus 10log10(12 N_RB) (30.8 dB for a 20 MHz carrier).
    """
    try:
        n_rb = LTE_RESOURCE_BLOCKS[float(bandwidth_mhz)]
    except KeyError as exc:
        raise ValueError(f"unsupported LTE bandwidth: {bandwidth_mhz} MHz") from exc
    return 10.0 * math.log10(12 * n_rb)
