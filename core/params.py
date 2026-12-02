"""Editable engineering parameters: ranges, steps and labels.

The UI builds its sliders from these specs and ``StateManager.set_path_param``
validates against the same specs, so the two can never disagree.
"""
from __future__ import annotations

from dataclasses import dataclass

from .models import PathKind


@dataclass(frozen=True)
class ParamSpec:
    name: str
    label: str
    unit: str
    minimum: float
    maximum: float
    step: float
    help: str = ""


@dataclass(frozen=True)
class ChoiceSpec:
    name: str
    label: str
    choices: tuple
    unit: str = ""
    help: str = ""


RAIN_PARAM = ParamSpec(
    "rain_rate_mm_h", "Rain rate", "mm/h", 0.0, 150.0, 1.0,
    "Instantaneous rain rate over the site. Tropical downpours reach 100 mm/h or more.",
)

# Sliders shown first (the spec's required controls) -------------------------
ACCESS_PRIMARY = (
    ParamSpec("tx_power_dbm", "Transmit power (Ptx)", "dBm", 20.0, 49.0, 0.5,
              "Carrier power at the radio output port. 43 dBm is 20 W."),
    ParamSpec("tx_gain_dbi", "Sector antenna gain (Gt)", "dBi", 10.0, 22.0, 0.5),
    ParamSpec("rx_gain_dbi", "Handset antenna gain (Gr)", "dBi", -6.0, 6.0, 0.5),
    ParamSpec("feeder_length_m", "Feeder cable length", "m", 0.0, 120.0, 1.0,
              "Radio to antenna. Long feeders add loss and also hide antenna-end faults."),
    ParamSpec("connector_loss_db", "Connector and jumper loss", "dB", 0.0, 3.0, 0.1),
)
ACCESS_ADVANCED = (
    ParamSpec("distance_km", "Cell-edge distance", "km", 0.2, 5.0, 0.1),
    ParamSpec("clutter_loss_db", "Clutter and shadowing loss", "dB", 0.0, 45.0, 1.0,
              "Extra loss over free space from buildings and trees."),
    ParamSpec("antenna_vswr", "Installed antenna VSWR", ":1", 1.0, 3.0, 0.05,
              "VSWR of a healthy antenna system. Good installs sit near 1.1 to 1.3."),
)
ACCESS_CHOICES = (
    ChoiceSpec("freq_ghz", "Carrier frequency", (0.8, 1.8, 2.1, 2.6, 3.5), "GHz"),
    ChoiceSpec("bandwidth_mhz", "Channel bandwidth", (5.0, 10.0, 15.0, 20.0), "MHz",
               "Sets how many subcarriers the power is spread over (RSRP vs RSL)."),
    ChoiceSpec("feeder_type", "Feeder type", ("1/2in", "7/8in", "1-5/8in")),
)

BACKHAUL_PRIMARY = (
    ParamSpec("tx_power_dbm", "Transmit power (Ptx)", "dBm", 0.0, 30.0, 0.5,
              "Radio output power. Microwave radios usually run well below maximum (ATPC)."),
    ParamSpec("tx_gain_dbi", "Site dish gain (Gt)", "dBi", 25.0, 45.0, 0.5,
              "Higher gain means a narrower beam, so alignment matters more."),
    ParamSpec("rx_gain_dbi", "Hub dish gain (Gr)", "dBi", 25.0, 45.0, 0.5),
    ParamSpec("feeder_length_m", "Feeder cable length", "m", 0.0, 30.0, 0.5),
    ParamSpec("connector_loss_db", "Connector and jumper loss", "dB", 0.0, 3.0, 0.1),
)
BACKHAUL_ADVANCED = (
    ParamSpec("distance_km", "Hop length", "km", 0.5, 25.0, 0.1),
    ParamSpec("antenna_vswr", "Installed antenna VSWR", ":1", 1.0, 3.0, 0.05),
    ParamSpec("pointing_offset_deg", "Dish pointing offset", "deg", 0.0, 5.0, 0.1,
              "Angular error from boresight. Compare the same offset on a small and a large dish."),
)
BACKHAUL_CHOICES = (
    ChoiceSpec("freq_ghz", "Carrier frequency", (7.0, 11.0, 13.0, 15.0, 18.0, 23.0, 26.0), "GHz"),
    ChoiceSpec("polarization", "Polarization", ("V", "H")),
    ChoiceSpec("feeder_type", "Feeder type", ("1/2in", "7/8in", "1-5/8in")),
)

PRIMARY = {PathKind.ACCESS: ACCESS_PRIMARY, PathKind.BACKHAUL: BACKHAUL_PRIMARY}
ADVANCED = {PathKind.ACCESS: ACCESS_ADVANCED, PathKind.BACKHAUL: BACKHAUL_ADVANCED}
CHOICES = {PathKind.ACCESS: ACCESS_CHOICES, PathKind.BACKHAUL: BACKHAUL_CHOICES}

# name -> spec, per path kind, for validation --------------------------------
PARAM_INDEX: dict[PathKind, dict[str, ParamSpec | ChoiceSpec]] = {
    kind: {s.name: s for s in (*PRIMARY[kind], *ADVANCED[kind], *CHOICES[kind])}
    for kind in (PathKind.ACCESS, PathKind.BACKHAUL)
}
