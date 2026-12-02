"""Alarm thresholds and sandbox constants (single source of truth).

These are *sandbox* thresholds chosen to resemble common operator practice.
Real vendor defaults differ, which is itself a useful thing to discuss in class.
"""
from __future__ import annotations

from typing import NamedTuple

from .models import Severity


class Tier(NamedTuple):
    """One severity tier with hysteresis.

    ``raise_at`` is the threshold that raises the tier; ``clear_at`` is the value
    the signal must pass back through before the tier drops (prevents chatter
    while a slider is dragged across a threshold).
    """

    severity: Severity
    raise_at: float
    clear_at: float


# --- Antenna VSWR at the radio port: alarm when VSWR is ABOVE raise_at -------
VSWR_TIERS = (
    Tier(Severity.CRITICAL, 3.5, 3.3),   # PA protection: Tx is disabled
    Tier(Severity.MAJOR, 2.0, 1.9),
    Tier(Severity.MINOR, 1.5, 1.45),     # spec: VSWR > 1.5
)
VSWR_TX_SHUTDOWN = VSWR_TIERS[0].raise_at

# --- Cell-edge RSRP (access): alarm when value is BELOW raise_at -------------
RSRP_TIERS = (
    Tier(Severity.CRITICAL, -125.0, -123.0),
    Tier(Severity.MAJOR, -105.0, -103.0),
    Tier(Severity.MINOR, -95.0, -93.0),  # spec: RSL < -95 dBm
)
RSRP_FLOOR_DBM = -140.0                  # bottom of the 3GPP RSRP reporting range

# --- Microwave backhaul ------------------------------------------------------
# Fade depth = commissioned clear-sky RSL minus current RSL. Alarm when ABOVE.
MW_DEPTH_TIERS = (
    Tier(Severity.MAJOR, 15.0, 14.0),
    Tier(Severity.MINOR, 6.0, 5.0),
)
# Link down when fade margin (RSL minus receiver threshold) is BELOW 0 dB.
MW_LINK_DOWN_TIER = Tier(Severity.CRITICAL, 0.0, 1.0)

# --- DC power ----------------------------------------------------------------
BATTERY_LOW_V = 44.0     # spec: battery voltage < 44 V
BATTERY_LVD_V = 42.0     # low-voltage disconnect (1.75 V/cell x 24 cells)
FLOAT_V_PER_CELL = 2.25  # 54.0 V float on a 24-cell string
GEN_BURN_PCT_PER_H = 4.0     # tank percent per hour while running
CHARGE_PCT_PER_H = 20.0      # battery state-of-charge percent per hour on AC

# --- RAN & RF Optimization (Department 2) ------------------------------------
# Drop Call Rate (%): alarm when DCR is ABOVE raise_at (spec: DCR > 2%).
DCR_TIERS = (
    Tier(Severity.MAJOR, 5.0, 4.5),
    Tier(Severity.MINOR, 2.0, 1.8),
)
HOSR_TARGET_PCT = 96.0
HYSTERESIS_RANGE = (0.0, 10.0)
TTT_CHOICES_MS = (0, 40, 80, 160, 320, 480, 640, 1024, 1280, 2560)
UE_SPEED_RANGE = (10.0, 120.0)

# --- Simulation clock --------------------------------------------------------
MAX_SUBSTEP_S = 30.0         # physics sub-step (simulated seconds)
MAX_REAL_DT_S = 5.0          # ignore longer gaps (browser tab asleep)
HISTORY_INTERVAL_S = 60.0    # minimum simulated gap between history samples
HISTORY_MAX = 720
ALARM_HISTORY_MAX = 1000
EVENT_LOG_MAX = 500
