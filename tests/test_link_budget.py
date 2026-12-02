"""Link budget composition, fault effects and alarm classification."""
import dataclasses

import pytest

from core.alarm_rules import classify_high, classify_low
from core.faults import FaultEffects, fault_effects
from core.link_budget import compute_path
from core.models import FaultType, PathKind, RadioPathConfig, Severity
from core.thresholds import MW_DEPTH_TIERS, RSRP_TIERS, VSWR_TIERS
from core.topology import build_default_network


def _simple_access(**overrides) -> RadioPathConfig:
    cfg = RadioPathConfig(
        kind=PathKind.ACCESS, freq_ghz=1.8, tx_power_dbm=43.0, tx_gain_dbi=17.0,
        rx_gain_dbi=0.0, feeder_length_m=0.0, connector_loss_db=0.0, distance_km=1.0,
        feeder_type="7/8in", antenna_vswr=1.0, clutter_loss_db=0.0, bandwidth_mhz=20.0,
    )
    return dataclasses.replace(cfg, **overrides)


def _simple_backhaul(**overrides) -> RadioPathConfig:
    cfg = RadioPathConfig(
        kind=PathKind.BACKHAUL, freq_ghz=15.0, tx_power_dbm=20.0, tx_gain_dbi=37.5,
        rx_gain_dbi=37.5, feeder_length_m=0.0, connector_loss_db=0.0, distance_km=8.0,
        feeder_type="1/2in", antenna_vswr=1.0, rx_threshold_dbm=-80.0,
    )
    return dataclasses.replace(cfg, **overrides)


def test_eirp_is_power_minus_losses_plus_gain():
    result = compute_path(_simple_access(feeder_length_m=30.0, connector_loss_db=0.5))
    feeder = 3.9 * (1.8 ** 0.5) * 30 / 100  # 7/8in coax at 1.8 GHz
    assert result.eirp_dbm == pytest.approx(43.0 - feeder - 0.5 + 17.0, abs=1e-6)


def test_matched_load_has_no_mismatch_loss():
    result = compute_path(_simple_access())
    assert result.mismatch_loss_db == pytest.approx(0.0, abs=1e-9)
    assert result.vswr == pytest.approx(1.0)
    assert result.eirp_dbm == pytest.approx(60.0)


def test_access_rsrp_hand_calculation():
    # EIRP 60 dBm, FSPL(1 km, 1.8 GHz) 97.56 dB, RSL -37.56 dBm, minus 30.79 dB spread.
    result = compute_path(_simple_access())
    assert result.rsl_total_dbm == pytest.approx(60.0 - 97.558, abs=0.01)
    assert result.rsl_dbm == pytest.approx(60.0 - 97.558 - 30.792, abs=0.02)


def test_backhaul_rsl_hand_calculation():
    # FSPL(8 km, 15 GHz) = 92.448 + 18.062 + 23.521 = 134.03 dB
    # RSL = 20 + 37.5 + 37.5 - 134.03 = -39.03 dBm
    result = compute_path(_simple_backhaul())
    assert result.fspl_db == pytest.approx(134.03, abs=0.01)
    assert result.rsl_dbm == pytest.approx(20 + 37.5 + 37.5 - 134.03, abs=0.02)
    assert result.fade_margin_db == pytest.approx(result.rsl_dbm + 80.0)


def test_water_ingress_cuts_power_and_raises_vswr():
    cfg = _simple_access(feeder_length_m=20.0, connector_loss_db=0.5, antenna_vswr=1.15)
    healthy = compute_path(cfg)
    wet = compute_path(cfg, fx=fault_effects([FaultType.WATER_INGRESS], PathKind.ACCESS))
    assert wet.vswr > 2.0 > healthy.vswr
    assert wet.rsl_dbm < healthy.rsl_dbm - 5.0
    assert wet.feeder_loss_db == pytest.approx(healthy.feeder_loss_db + 2.0)


def test_longer_feeder_hides_the_same_fault():
    fx = fault_effects([FaultType.WATER_INGRESS], PathKind.ACCESS)
    near = compute_path(_simple_access(feeder_length_m=10.0), fx=fx)
    far = compute_path(_simple_access(feeder_length_m=80.0), fx=fx)
    assert far.vswr < near.vswr
    # ...although the radiated power is hit equally by the mismatch.
    assert far.mismatch_loss_db == pytest.approx(near.mismatch_loss_db)


def test_pa_protection_disables_transmitter():
    result = compute_path(_simple_access(antenna_vswr=3.0), fx=FaultEffects(gamma_fault=0.9))
    assert result.vswr >= 3.5
    assert result.tx_disabled
    assert result.eirp_dbm is None
    assert result.rsl_dbm == -140.0


def test_unpowered_radio_is_off():
    result = compute_path(_simple_access(), powered=False)
    assert result.tx_disabled and result.tx_disabled_reason == "no DC power"


def test_misalignment_fault_costs_12_db_on_any_dish():
    fx = fault_effects([FaultType.MW_MISALIGNMENT], PathKind.BACKHAUL)
    for gain in (31.5, 37.5, 42.0):
        cfg = _simple_backhaul(tx_gain_dbi=gain)
        assert compute_path(cfg, fx=fx).pointing_loss_db == pytest.approx(12.0)


def test_pointing_offset_parameter_depends_on_dish_size():
    small = compute_path(_simple_backhaul(tx_gain_dbi=31.5, pointing_offset_deg=2.0))
    large = compute_path(_simple_backhaul(tx_gain_dbi=37.5, pointing_offset_deg=2.0))
    assert large.pointing_loss_db > 3 * small.pointing_loss_db


def test_rain_fade_reduces_backhaul_but_not_cellular():
    backhaul = _simple_backhaul()
    clear = compute_path(backhaul)
    wet = compute_path(backhaul, rain_rate_mm_h=50.0)
    assert wet.rain_loss_db > 10.0
    assert wet.rsl_dbm == pytest.approx(clear.rsl_dbm - wet.rain_loss_db)
    cell = _simple_access(distance_km=2.0)
    assert compute_path(cell, 100.0).rain_loss_db < 0.1


def test_fade_depth_is_measured_against_commissioned_level():
    cfg = _simple_backhaul(design_rsl_dbm=-40.0)
    result = compute_path(cfg)  # actual RSL is about -39.0, stronger than design
    assert result.fade_depth_db == 0.0
    weak = compute_path(_simple_backhaul(design_rsl_dbm=-30.0))
    assert weak.fade_depth_db == pytest.approx(-30.0 - weak.rsl_dbm, abs=1e-9)
    assert weak.fade_depth_db == pytest.approx(9.03, abs=0.02)


def test_waterfall_ends_on_reported_level_and_marks_eirp():
    for cfg in (_simple_access(feeder_length_m=25.0, clutter_loss_db=20.0), _simple_backhaul()):
        result = compute_path(cfg)
        steps = result.waterfall
        assert steps[0].kind == "start" and steps[-1].kind == "end"
        assert steps[-1].level_dbm == pytest.approx(result.rsl_dbm, abs=1e-6)
        eirp_step = next(s for s in steps if s.label == "EIRP")
        assert eirp_step.level_dbm == pytest.approx(result.eirp_dbm, abs=1e-6)


# --- Default network is healthy -------------------------------------------------
def test_default_sites_are_calibrated_with_headroom():
    for site in build_default_network().sites.values():
        access = compute_path(site.access)
        backhaul = compute_path(site.backhaul)
        assert -92.0 < access.rsl_dbm < -85.0, site.id          # target is -95
        assert access.vswr < 1.3, site.id                       # alarm is 1.5
        assert 34.0 < backhaul.fade_margin_db < 40.0, site.id
        assert backhaul.fade_depth_db == pytest.approx(0.0, abs=1e-9), site.id


def test_every_default_site_alarms_on_water_ingress():
    fx = fault_effects([FaultType.WATER_INGRESS], PathKind.ACCESS)
    for site in build_default_network().sites.values():
        result = compute_path(site.access, fx=fx)
        assert result.vswr > 2.0, site.id
        assert result.rsl_dbm < -95.0, site.id


# --- Severity classification with hysteresis ----------------------------------
def test_vswr_threshold_is_strictly_greater_than_1_5():
    assert classify_high(1.50, VSWR_TIERS, None) is None
    assert classify_high(1.51, VSWR_TIERS, None) is Severity.MINOR
    assert classify_high(2.01, VSWR_TIERS, None) is Severity.MAJOR
    assert classify_high(3.6, VSWR_TIERS, None) is Severity.CRITICAL


def test_vswr_hysteresis_holds_then_releases():
    assert classify_high(1.47, VSWR_TIERS, Severity.MINOR) is Severity.MINOR  # still above 1.45
    assert classify_high(1.44, VSWR_TIERS, Severity.MINOR) is None
    assert classify_high(1.95, VSWR_TIERS, Severity.MAJOR) is Severity.MAJOR
    assert classify_high(1.60, VSWR_TIERS, Severity.MAJOR) is Severity.MINOR   # steps down a tier
    assert classify_high(3.4, VSWR_TIERS, Severity.CRITICAL) is Severity.CRITICAL
    assert classify_high(3.2, VSWR_TIERS, Severity.CRITICAL) is Severity.MAJOR


def test_rsrp_threshold_is_below_minus_95():
    assert classify_low(-95.0, RSRP_TIERS, None) is None
    assert classify_low(-95.1, RSRP_TIERS, None) is Severity.MINOR
    assert classify_low(-106.0, RSRP_TIERS, None) is Severity.MAJOR
    assert classify_low(-94.0, RSRP_TIERS, Severity.MINOR) is Severity.MINOR  # holds below -93
    assert classify_low(-92.0, RSRP_TIERS, Severity.MINOR) is None


def test_mw_fade_depth_tiers():
    assert classify_high(5.0, MW_DEPTH_TIERS, None) is None
    assert classify_high(12.0, MW_DEPTH_TIERS, None) is Severity.MINOR
    assert classify_high(16.0, MW_DEPTH_TIERS, None) is Severity.MAJOR
