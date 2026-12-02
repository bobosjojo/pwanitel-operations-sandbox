"""Initial PwaniTel topology: four coastal sites homed to one aggregation hub.

Each site has an LTE access sector (reported as cell-edge RSRP) and a microwave
backhaul hop to MSA-HUB. Defaults are tuned so the healthy network raises no
alarms: cell-edge RSRP sits near -88 dBm (target -95) and every microwave hop
carries roughly 35 to 39 dB of fade margin at 15 GHz.
"""
from __future__ import annotations

from datetime import date, datetime, time

from .link_budget import compute_path
from .models import (
    NetworkState,
    PathKind,
    PowerPlant,
    RadioPathConfig,
    Site,
)

HUB_ID = "MSA-HUB"
HUB_NAME = "Mombasa aggregation hub"

# Pairs of sites whose cells overlap and can absorb each other's traffic.
ADJACENCY = (
    ("MSA-01", "MSA-02"),
    ("MSA-01", "MSA-03"),
    ("MSA-01", "MSA-04"),
    ("MSA-02", "MSA-03"),
    ("MSA-03", "MSA-04"),
)


def _access(feeder_m: float, distance_km: float, clutter_db: float) -> RadioPathConfig:
    """LTE 1800 sector: 20 W carrier, 17.5 dBi panel, handset at the cell edge."""
    return RadioPathConfig(
        kind=PathKind.ACCESS, freq_ghz=1.8, tx_power_dbm=43.0, tx_gain_dbi=17.5,
        rx_gain_dbi=0.0, feeder_length_m=feeder_m, connector_loss_db=0.5,
        distance_km=distance_km, feeder_type="7/8in", antenna_vswr=1.15,
        clutter_loss_db=clutter_db, bandwidth_mhz=20.0,
    )


def _backhaul(tx_dbm: float, dish_dbi: float, hop_km: float) -> RadioPathConfig:
    """15 GHz microwave hop to the hub with a short ODU jumper."""
    return RadioPathConfig(
        kind=PathKind.BACKHAUL, freq_ghz=15.0, tx_power_dbm=tx_dbm,
        tx_gain_dbi=dish_dbi, rx_gain_dbi=dish_dbi, feeder_length_m=2.0,
        connector_loss_db=0.3, distance_km=hop_km, feeder_type="1/2in",
        antenna_vswr=1.15, rx_losses_db=0.8, polarization="V", rx_threshold_dbm=-80.0,
    )


# (id, name, ip, access, backhaul, power, base traffic %)
def _site_specs() -> list[dict]:
    return [
        dict(
            id="MSA-01", name="Mombasa CBD", ip="10.77.1.1",
            access=_access(12, 0.6, 24.0), backhaul=_backhaul(16.0, 31.5, 1.5),
            power=PowerPlant(load_w=1400.0, battery_capacity_ah=100.0, generator_fuel_pct=85.0),
            traffic=62.0,
        ),
        dict(
            id="MSA-02", name="Nyali", ip="10.77.2.1",
            access=_access(25, 1.0, 20.0), backhaul=_backhaul(15.0, 37.5, 4.8),
            power=PowerPlant(load_w=1200.0, battery_capacity_ah=100.0, generator_fuel_pct=70.0),
            traffic=48.0,
        ),
        dict(
            id="MSA-03", name="Changamwe", ip="10.77.3.1",
            access=_access(35, 1.2, 18.0), backhaul=_backhaul(16.0, 37.5, 7.9),
            power=PowerPlant(load_w=1300.0, battery_capacity_ah=80.0, generator_fuel_pct=55.0),
            traffic=55.0,
        ),
        dict(
            id="MSA-04", name="Likoni", ip="10.77.4.1",
            access=_access(20, 1.1, 17.0), backhaul=_backhaul(12.0, 37.5, 3.4),
            power=PowerPlant(load_w=1500.0, battery_capacity_ah=80.0, generator_fuel_pct=10.0),
            traffic=40.0,
        ),
    ]


def default_start_time() -> datetime:
    """Sandbox sessions start at 09:00 on the current day (simulated EAT)."""
    return datetime.combine(date.today(), time(9, 0))


def build_default_network(start_time: datetime | None = None) -> NetworkState:
    sites: dict[str, Site] = {}
    for spec in _site_specs():
        backhaul: RadioPathConfig = spec["backhaul"]
        # Commissioned clear-sky RSL: the reference for the "RSL degraded" alarm.
        backhaul.design_rsl_dbm = compute_path(backhaul).rsl_dbm
        sites[spec["id"]] = Site(
            id=spec["id"], name=spec["name"], ip_address=spec["ip"],
            access=spec["access"], backhaul=backhaul, power=spec["power"],
            base_traffic_load_pct=spec["traffic"],
        )
    for a, b in ADJACENCY:
        sites[a].neighbors.append(b)
        sites[b].neighbors.append(a)
    return NetworkState(
        sim_time=start_time or default_start_time(),
        sites=sites,
        history={sid: [] for sid in sites},
        down_seconds={sid: 0.0 for sid in sites},
    )
