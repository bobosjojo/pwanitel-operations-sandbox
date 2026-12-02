"""RF formulas checked against hand-calculated reference values."""
import math

import pytest

from core import rf_math as rf


def test_fspl_reference_point():
    # 1 km at 1 GHz is the textbook 92.45 dB.
    assert rf.fspl_db(1.0, 1.0) == pytest.approx(92.448, abs=0.01)


def test_fspl_scaling_is_6db_per_doubling():
    base = rf.fspl_db(2.0, 1.8)
    assert rf.fspl_db(4.0, 1.8) - base == pytest.approx(6.02, abs=0.01)
    assert rf.fspl_db(2.0, 3.6) - base == pytest.approx(6.02, abs=0.01)


def test_fspl_15ghz_10km():
    # 92.448 + 20log10(10) + 20log10(15) = 92.448 + 20 + 23.52
    assert rf.fspl_db(10.0, 15.0) == pytest.approx(135.97, abs=0.02)


def test_fspl_rejects_bad_inputs():
    with pytest.raises(ValueError):
        rf.fspl_db(0.0, 1.8)
    with pytest.raises(ValueError):
        rf.fspl_db(1.0, -1.0)


def test_dbm_watt_round_trip():
    assert rf.dbm_to_watts(43.0) == pytest.approx(19.95, abs=0.01)
    assert rf.watts_to_dbm(1.0) == pytest.approx(30.0)
    assert rf.watts_to_dbm(rf.dbm_to_watts(37.3)) == pytest.approx(37.3)


@pytest.mark.parametrize(
    "vswr, gamma, return_loss, mismatch",
    [
        (1.0, 0.0, 60.0, 0.0),
        (1.5, 0.2, 13.98, 0.177),
        (2.0, 1 / 3, 9.54, 0.512),
        (3.0, 0.5, 6.02, 1.249),
    ],
)
def test_reflection_family(vswr, gamma, return_loss, mismatch):
    g = rf.gamma_from_vswr(vswr)
    assert g == pytest.approx(gamma, abs=1e-6)
    assert rf.vswr_from_gamma(g) == pytest.approx(vswr, abs=1e-6)
    assert rf.return_loss_db(g) == pytest.approx(return_loss, abs=0.01)
    assert rf.mismatch_loss_db(g) == pytest.approx(mismatch, abs=0.01)


def test_vswr_is_capped_for_display():
    assert rf.vswr_from_gamma(1.0) == 99.0


def test_feeder_loss_masks_far_end_reflection():
    # 10 dB one-way loss -> reflected wave arrives at 1/10 amplitude.
    assert rf.gamma_at_input(0.8, 10.0) == pytest.approx(0.08)
    assert rf.gamma_at_input(0.8, 0.0) == pytest.approx(0.8)
    # So the same antenna fault reads a lower VSWR behind a longer feeder.
    short = rf.vswr_from_gamma(rf.gamma_at_input(0.8, 1.0))
    long_ = rf.vswr_from_gamma(rf.gamma_at_input(0.8, 4.0))
    assert short > long_


def test_feeder_attenuation_scales_with_length_and_sqrt_frequency():
    assert rf.feeder_attenuation_db(100.0, "7/8in", 1.0) == pytest.approx(3.9)
    assert rf.feeder_attenuation_db(100.0, "7/8in", 4.0) == pytest.approx(7.8)
    assert rf.feeder_attenuation_db(0.0, "7/8in", 1.8) == 0.0
    with pytest.raises(ValueError):
        rf.feeder_attenuation_db(10.0, "nonsense", 1.8)


# --- Rain ------------------------------------------------------------------
def test_rain_coefficients_at_table_points():
    k, alpha = rf.rain_coefficients(15.0, "V")
    assert k == pytest.approx(0.05008, rel=1e-9) and alpha == pytest.approx(1.0440)
    k, alpha = rf.rain_coefficients(15.0, "H")
    assert k == pytest.approx(0.04481, rel=1e-9) and alpha == pytest.approx(1.1233)


def test_rain_specific_attenuation_15ghz():
    gamma = rf.rain_specific_attenuation_db_per_km(15.0, 50.0, "V")
    assert gamma == pytest.approx(0.05008 * 50.0 ** 1.0440)
    assert 2.5 < gamma < 3.5  # about 3 dB/km at 50 mm/h


def test_rain_interpolation_stays_between_neighbours():
    k13, a13 = rf.rain_coefficients(13.0, "V")
    k14, a14 = rf.rain_coefficients(14.0, "V")
    k15, a15 = rf.rain_coefficients(15.0, "V")
    assert k13 < k14 < k15
    assert min(a13, a15) <= a14 <= max(a13, a15)


def test_rain_clamps_outside_table():
    assert rf.rain_coefficients(0.5, "V") == pytest.approx(rf.rain_coefficients(1.0, "V"))
    assert rf.rain_coefficients(60.0, "H") == pytest.approx(rf.rain_coefficients(35.0, "H"))


def test_rain_grows_with_rate_and_frequency():
    low = rf.rain_specific_attenuation_db_per_km(15.0, 25.0)
    high = rf.rain_specific_attenuation_db_per_km(15.0, 100.0)
    assert high > low > 0
    a7 = rf.rain_specific_attenuation_db_per_km(7.0, 50.0)
    a15 = rf.rain_specific_attenuation_db_per_km(15.0, 50.0)
    a23 = rf.rain_specific_attenuation_db_per_km(23.0, 50.0)
    assert a7 < a15 < a23


def test_no_rain_no_attenuation():
    assert rf.rain_specific_attenuation_db_per_km(15.0, 0.0) == 0.0
    assert rf.rain_attenuation_db(15.0, 8.0, 0.0) == 0.0


def test_rain_is_negligible_for_cellular_bands():
    assert rf.rain_attenuation_db(1.8, 2.0, 100.0) < 0.1


def test_rain_rejects_bad_polarization():
    with pytest.raises(ValueError):
        rf.rain_coefficients(15.0, "X")


def test_effective_path_shorter_than_geometric_path():
    d_eff = rf.rain_effective_path_km(8.0, 50.0)
    assert d_eff == pytest.approx(8.0 / (1 + 8.0 / (35 * math.exp(-0.75))), abs=1e-9)
    assert d_eff < 8.0
    # Very short paths are almost entirely inside the rain cell.
    assert rf.rain_effective_path_km(0.5, 50.0) > 0.48


def test_rain_rate_above_100_uses_capped_cell_size():
    d100 = rf.rain_effective_path_km(8.0, 100.0)
    assert rf.rain_effective_path_km(8.0, 150.0) == pytest.approx(d100)


# --- Dish pointing ------------------------------------------------------------
def test_beamwidth_shrinks_as_gain_rises():
    assert rf.beamwidth_deg(37.5) == pytest.approx(2.19, abs=0.01)
    assert rf.beamwidth_deg(31.5) == pytest.approx(4.37, abs=0.02)
    assert rf.beamwidth_deg(40.0) < rf.beamwidth_deg(30.0)


def test_pointing_loss_is_3db_at_half_beamwidth():
    gain = 37.5
    hpbw = rf.beamwidth_deg(gain)
    assert rf.pointing_loss_db(hpbw / 2, gain) == pytest.approx(3.0)
    assert rf.pointing_loss_db(hpbw, gain) == pytest.approx(12.0)
    assert rf.pointing_loss_db(0.0, gain) == 0.0
    assert rf.pointing_loss_db(10 * hpbw, gain) == 30.0  # capped


def test_same_offset_hurts_big_dish_more():
    assert rf.pointing_loss_db(2.0, 37.5) > rf.pointing_loss_db(2.0, 31.5)


# --- RSRP ------------------------------------------------------------------
@pytest.mark.parametrize("bandwidth, expected", [(5.0, 24.77), (10.0, 27.78), (20.0, 30.79)])
def test_resource_element_split(bandwidth, expected):
    assert rf.resource_element_split_db(bandwidth) == pytest.approx(expected, abs=0.01)


def test_resource_element_split_rejects_unknown_bandwidth():
    with pytest.raises(ValueError):
        rf.resource_element_split_db(7.0)
