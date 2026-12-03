"""Co-located Rack & Board Inventory Model (Ericsson MINI-LINK + ZTE BBU + ZTE ZXDU68).

Pure Python module (no Streamlit imports). Models the three physical equipment
shelves installed inside each Mombasa cell site shelter:
  1. Microwave Transmission Sub-Rack (Ericsson MINI-LINK TN / 6600)
  2. Baseband Unit Sub-Rack (ZTE ZXSDR B8200 / B8300 — co-located)
  3. DC Power & Rack-Level System (ZTE ZXDU68 B301 -48 V DC)
"""
from __future__ import annotations

import enum
from dataclasses import dataclass, field


class RackSection(str, enum.Enum):
    MICROWAVE_IDU = "MICROWAVE_IDU"    # Ericsson MINI-LINK Sub-Rack
    ZTE_BBU = "ZTE_BBU"                # ZTE B8200 / B8300 Baseband Unit
    ZTE_POWER = "ZTE_POWER"            # ZTE ZXDU68 DC Power & Rack Modules


SECTION_TITLES: dict[RackSection, str] = {
    RackSection.MICROWAVE_IDU: "1. Microwave Transmission Sub-Rack (Ericsson MINI-LINK)",
    RackSection.ZTE_BBU: "2. Baseband Unit Sub-Rack (ZTE ZXSDR B8200/B8300 — Co-Located)",
    RackSection.ZTE_POWER: "3. DC Power & Rack-Level Modules (ZTE ZXDU68 -48 V System)",
}


class BoardFault(str, enum.Enum):
    MMU_IF_FAULT = "MMU_IF_FAULT"          # Ericsson MINI-LINK MMU IF/modem degradation
    NPU_SYNC_LOSS = "NPU_SYNC_LOSS"        # Ericsson MINI-LINK NPU SyncE clock unlock
    CPRI_OPTICAL_LOS = "CPRI_OPTICAL_LOS"  # ZTE BPC/FS CPRI SFP optical loss to RRU
    BBU_FAN_FAIL = "BBU_FAN_FAIL"          # ZTE FA fan stall -> BBU thermal rise
    CC_GPS_UNLOCK = "CC_GPS_UNLOCK"        # ZTE CC board GPS/1588v2 holdover drift
    SMR_RECTIFIER_FAIL = "SMR_RECTIFIER_FAIL"  # ZTE ZXDU68 SMR rectifier module fault


@dataclass(frozen=True)
class BoardFaultSpec:
    fault: BoardFault
    label: str
    target_board: str
    section: RackSection
    description: str
    repair_label: str
    repair_eta_min: float


BOARD_FAULT_SPECS: dict[BoardFault, BoardFaultSpec] = {
    BoardFault.MMU_IF_FAULT: BoardFaultSpec(
        fault=BoardFault.MMU_IF_FAULT,
        label="MINI-LINK MMU Modem / IF Fault",
        target_board="MMU",
        section=RackSection.MICROWAVE_IDU,
        description="Modem Unit (MMU) IF cable impedance anomaly; adaptive modulation locked to QPSK.",
        repair_label="Replace MMU IF connector & re-lock modem",
        repair_eta_min=20.0,
    ),
    BoardFault.NPU_SYNC_LOSS: BoardFaultSpec(
        fault=BoardFault.NPU_SYNC_LOSS,
        label="MINI-LINK NPU SyncE Clock Loss",
        target_board="NPU",
        section=RackSection.MICROWAVE_IDU,
        description="Node Processor Unit (NPU) lost primary SyncE reference; packet jitter elevated.",
        repair_label="Reset MINI-LINK NPU & restore SyncE clock",
        repair_eta_min=10.0,
    ),
    BoardFault.CPRI_OPTICAL_LOS: BoardFaultSpec(
        fault=BoardFault.CPRI_OPTICAL_LOS,
        label="ZTE BPC/FS CPRI Optical LOS",
        target_board="BPC",
        section=RackSection.ZTE_BBU,
        description="CPRI optical Rx power dropped below -22 dBm on Slot 2 SFP; sector Tx degraded.",
        repair_label="Clean fiber & replace BPC CPRI SFP module",
        repair_eta_min=15.0,
    ),
    BoardFault.BBU_FAN_FAIL: BoardFaultSpec(
        fault=BoardFault.BBU_FAN_FAIL,
        label="ZTE BBU Fan Array (FA) Stall",
        target_board="FA",
        section=RackSection.ZTE_BBU,
        description="BBU cooling fan tray stalled; ZTE B8200 internal temperature rising above 65 °C.",
        repair_label="Replace ZTE BBU FA fan tray unit",
        repair_eta_min=15.0,
    ),
    BoardFault.CC_GPS_UNLOCK: BoardFaultSpec(
        fault=BoardFault.CC_GPS_UNLOCK,
        label="ZTE CC Board GPS Sync Unlock",
        target_board="CC",
        section=RackSection.ZTE_BBU,
        description="Control & Clock (CC) module lost GNSS lock; running on internal oscillator holdover.",
        repair_label="Inspect GNSS surge arrestor & re-lock CC board",
        repair_eta_min=25.0,
    ),
    BoardFault.SMR_RECTIFIER_FAIL: BoardFaultSpec(
        fault=BoardFault.SMR_RECTIFIER_FAIL,
        label="ZTE ZXDU68 SMR Rectifier Fault",
        target_board="SMR",
        section=RackSection.ZTE_POWER,
        description="Switch-Mode Rectifier #2 offline; remaining SMR modules running at 85% capacity.",
        repair_label="Hot-swap faulty ZTE SMR rectifier module",
        repair_eta_min=12.0,
    ),
@dataclass
class BoardUnit:
    """One plug-in hardware board or module inside a site equipment rack."""

    slot: str
    code: str
    full_name: str
    section: RackSection
    vendor: str
    status: str = "OK"            # "OK" | "DEGRADED" | "FAULT" | "OFFLINE"
    temp_c: float = 36.0
    metric_label: str = ""
    metric_value: str = ""
    led_pattern: str = "RUN: Green 1Hz | ALM: Off"
    led_meaning: str = "1 flash/s green = normal CPU heartbeat"
    detail: str = "Nominal"


def default_site_boards() -> list[BoardUnit]:
    """Create the healthy 3-shelf co-located hardware inventory for a cell site."""
    return [
        # 1. Microwave Transmission Sub-Rack (Ericsson MINI-LINK TN / 6600)
        BoardUnit(
            slot="MW-Slot 1", code="NPU", full_name="Node Processor Unit (NPU3)",
            section=RackSection.MICROWAVE_IDU, vendor="Ericsson MINI-LINK",
            temp_c=38.0, metric_label="SyncE Clock", metric_value="LOCKED (PRC)",
            led_pattern="STS: Green Solid | FLT: Off",
            led_meaning="Solid green = node processor & SyncE clock locked",
        ),
        BoardUnit(
            slot="MW-Slot 2", code="MMU", full_name="Modem Modulation Unit (MMU2 H)",
            section=RackSection.MICROWAVE_IDU, vendor="Ericsson MINI-LINK",
            temp_c=41.0, metric_label="Modulation", metric_value="1024QAM (410 Mbps)",
            led_pattern="STS: Green Solid | TRF: Green Flicker",
            led_meaning="Solid green + fast flicker = 1024QAM radio frame lock",
        ),
        BoardUnit(
            slot="MW-Slot 3", code="ETU", full_name="Ethernet Traffic Unit (ETU2)",
            section=RackSection.MICROWAVE_IDU, vendor="Ericsson MINI-LINK",
            temp_c=37.0, metric_label="Backhaul Port", metric_value="1GbE UP",
            led_pattern="LNK: Green Solid | ACT: Green Blink",
            led_meaning="Solid green link + packet activity blink",
        ),

        # 2. Baseband Unit Sub-Rack (ZTE ZXSDR B8200 / B8300 — Co-Located)
        BoardUnit(
            slot="BBU-Slot 1", code="CC", full_name="Control & Clock Module (CC16B)",
            section=RackSection.ZTE_BBU, vendor="ZTE B8200/B8300",
            temp_c=39.0, metric_label="GNSS / 1588v2", metric_value="LOCKED (12 Sats)",
            led_pattern="RUN: Green 1Hz | ALM: Off | GNSS: Green Solid",
            led_meaning="1 flash/s green = normal O&M; solid GNSS = 1PPS locked",
        ),
        BoardUnit(
            slot="BBU-Slot 2", code="BPC", full_name="2G/3G/4G Baseband Board (BPC)",
            section=RackSection.ZTE_BBU, vendor="ZTE B8200/B8300",
            temp_c=43.0, metric_label="CPRI Optical Rx", metric_value="-6.8 dBm",
            led_pattern="RUN: Green 1Hz | ALM: Off | OPT: Green Solid",
            led_meaning="1 flash/s green + solid OPT = CPRI optical link healthy",
        ),
        BoardUnit(
            slot="BBU-Slot 3", code="BPL", full_name="LTE/5G Baseband Board (BPL1)",
            section=RackSection.ZTE_BBU, vendor="ZTE B8200/B8300",
            temp_c=44.0, metric_label="PRB / DSP Load", metric_value="38% Nominal",
            led_pattern="RUN: Green 1Hz | ALM: Off | ACT: Green Solid",
            led_meaning="1 flash/s green = DSP baseband cells active",
        ),
        BoardUnit(
            slot="BBU-Slot 4", code="FS", full_name="Fabric Switch & CPRI Mux (FS5)",
            section=RackSection.ZTE_BBU, vendor="ZTE B8200/B8300",
            temp_c=40.0, metric_label="CPRI Line Rate", metric_value="9.8 Gbps LOCK",
            led_pattern="RUN: Green 1Hz | ALM: Off",
            led_meaning="1 flash/s green = IQ baseband switching nominal",
        ),
        BoardUnit(
            slot="BBU-Slot 5", code="PM", full_name="BBU DC Power Module (PM3)",
            section=RackSection.ZTE_BBU, vendor="ZTE B8200/B8300",
            temp_c=36.0, metric_label="Input Feed", metric_value="-54.0 V DC",
            led_pattern="PWR: Green Solid | ALM: Off",
            led_meaning="Solid green = -48 V DC backplane rails regulated",
        ),
        BoardUnit(
            slot="BBU-Slot 6", code="FA", full_name="Intelligent Fan Array (FA)",
            section=RackSection.ZTE_BBU, vendor="ZTE B8200/B8300",
            temp_c=34.0, metric_label="Fan Speed", metric_value="4,200 RPM",
            led_pattern="RUN: Green 1Hz | ALM: Off",
            led_meaning="1 flash/s green = PWM fan tachometers normal",
        ),
        BoardUnit(
            slot="BBU-Slot 7", code="SA", full_name="Site Alarm & Dry-Contact Board (SA)",
            section=RackSection.ZTE_BBU, vendor="ZTE B8200/B8300",
            temp_c=33.0, metric_label="External Loops", metric_value="8/8 Normal",
            led_pattern="RUN: Green 1Hz | ALM: Off",
            led_meaning="1 flash/s green = dry-contact shelter loops clear",
        ),

        # 3. DC Power & Rack-Level Modules (ZTE ZXDU68 B301 -48 V System)
        BoardUnit(
            slot="PWR-Ctrl", code="CSU", full_name="Centralized Supervision Unit (CSU501)",
            section=RackSection.ZTE_POWER, vendor="ZTE ZXDU68",
            temp_c=34.0, metric_label="System Mode", metric_value="FLOAT CHARGE",
            led_pattern="RUN: Green 1Hz | ALM: Off",
            led_meaning="1 flash/s green = rectifier & battery supervision active",
        ),
        BoardUnit(
            slot="PWR-Rect", code="SMR", full_name="Switch-Mode Rectifier Bank (3x SMR3000)",
            section=RackSection.ZTE_POWER, vendor="ZTE ZXDU68",
            temp_c=42.0, metric_label="Active Modules", metric_value="3 / 3 Online",
            led_pattern="PWR: Green Solid | FLT: Off",
            led_meaning="Solid green on all 3 modules = balanced AC->DC output",
        ),
        BoardUnit(
            slot="PWR-LVD", code="LVD", full_name="LLVD / BLVD Contactor Unit",
            section=RackSection.ZTE_POWER, vendor="ZTE ZXDU68",
            temp_c=32.0, metric_label="Contactors", metric_value="CLOSED (42V Trip)",
            led_pattern="LLVD: Green Solid | BLVD: Green Solid",
            led_meaning="Solid green = load & battery contactors closed",
        ),
    ]
@dataclass(frozen=True)
class HardwareImpact:
    """Physical & RAN penalties caused by active hardware board faults on a site."""

    extra_access_loss_db: float = 0.0
    extra_bh_loss_db: float = 0.0
    ran_dcr_penalty_pct: float = 0.0


def evaluate_site_boards(
    boards: list[BoardUnit],
    active_board_faults: set[BoardFault],
    *,
    powered: bool,
    grid_ok: bool,
    bus_voltage: float,
    bh_fade_depth_db: float,
    cell_load_pct: float,
) -> HardwareImpact:
    """Recompute telemetry & LED blink patterns for all 3 shelves."""
    access_loss = 0.0
    bh_loss = 0.0
    dcr_penalty = 0.0

    fan_stalled = BoardFault.BBU_FAN_FAIL in active_board_faults
    bbu_temp_offset = 28.0 if fan_stalled else 0.0

    for b in boards:
        if not powered:
            b.status = "OFFLINE"
            b.temp_c = 28.0
            b.metric_value = "NO DC POWER"
            b.led_pattern = "ALL LEDs: Off"
            b.led_meaning = "All LEDs dark = -48 V DC bus disconnected (BLVD open)"
            b.detail = "De-energised (BLVD open at 42.0 V)"
            continue

        b.status = "OK"
        b.detail = "Nominal"

        if b.code == "NPU":
            b.temp_c = 38.0
            if BoardFault.NPU_SYNC_LOSS in active_board_faults:
                b.status = "FAULT"
                b.metric_value = "UNLOCKED (Holdover)"
                b.led_pattern = "STS: Green 1Hz | FLT: Amber 2Hz"
                b.led_meaning = "2 amber flashes/s = SyncE / 1588v2 reference clock lost"
                b.detail = "Primary SyncE clock lost"
                dcr_penalty += 1.4
            else:
                b.metric_value = "LOCKED (PRC)"
                b.led_pattern = "STS: Green Solid | FLT: Off"
                b.led_meaning = "Solid green = node processor & SyncE clock locked"

        elif b.code == "MMU":
            b.temp_c = 41.0
            if BoardFault.MMU_IF_FAULT in active_board_faults:
                b.status = "FAULT"
                b.metric_value = "QPSK Locked (IF Fault)"
                b.led_pattern = "STS: Green 1Hz | FLT: Red Solid | TRF: Amber 1Hz"
                b.led_meaning = "Solid red FLT + 1Hz amber TRF = ODU IF cable/modem fault"
                b.detail = "IF cable impedance mismatch"
                bh_loss += 16.0
            elif bh_fade_depth_db > 10.0:
                b.status = "DEGRADED"
                b.metric_value = "16QAM (ACM Downshift)"
                b.led_pattern = "STS: Green Solid | FLT: Amber 1Hz"
                b.led_meaning = "1 amber flash/s = Adaptive Coding & Modulation downshift"
                b.detail = f"Rain fade {bh_fade_depth_db:.1f} dB"
            else:
                b.metric_value = "1024QAM (410 Mbps)"
                b.led_pattern = "STS: Green Solid | TRF: Green Flicker"
                b.led_meaning = "Solid green + fast flicker = 1024QAM radio frame lock"

        elif b.code == "ETU":
            b.temp_c = 37.0
            b.metric_value = "1GbE UP"
            b.led_pattern = "LNK: Green Solid | ACT: Green Blink"
            b.led_meaning = "Solid green link + packet activity blink"

        elif b.code == "CC":
            b.temp_c = 39.0 + bbu_temp_offset
            if BoardFault.CC_GPS_UNLOCK in active_board_faults:
                b.status = "FAULT"
                b.metric_value = "HOLDOVER (No GNSS)"
                b.led_pattern = "RUN: Green 1Hz | ALM: Red 2Hz | GNSS: Red 1Hz"
                b.led_meaning = "2 red flashes/s on ALM = GNSS/1PPS sync unlock (holdover)"
                b.detail = "GNSS antenna/sync lost"
                dcr_penalty += 2.2
            else:
                b.metric_value = "LOCKED (12 Sats)"
                b.led_pattern = "RUN: Green 1Hz | ALM: Off | GNSS: Green Solid"
                b.led_meaning = "1 flash/s green = normal O&M; solid GNSS = 1PPS locked"

        elif b.code == "BPC":
            b.temp_c = 43.0 + bbu_temp_offset
            if BoardFault.CPRI_OPTICAL_LOS in active_board_faults:
                b.status = "FAULT"
                b.metric_value = "-26.4 dBm (LOS)"
                b.led_pattern = "RUN: Green 1Hz | ALM: Red Solid | OPT: Red 4Hz"
                b.led_meaning = "4 red flashes/s on OPT = CPRI optical Rx Loss of Signal to RRU"
                b.detail = "Slot 2 CPRI SFP optical loss"
                access_loss += 18.0
                dcr_penalty += 2.5
            else:
                b.metric_value = "-6.8 dBm (OK)"
                b.led_pattern = "RUN: Green 1Hz | ALM: Off | OPT: Green Solid"
                b.led_meaning = "1 flash/s green + solid OPT = CPRI optical link healthy"

        elif b.code == "BPL":
            b.temp_c = 44.0 + bbu_temp_offset + (cell_load_pct * 0.06)
            if fan_stalled:
                b.status = "DEGRADED"
                b.metric_value = f"Throttled ({b.temp_c:.0f}°C)"
                b.led_pattern = "RUN: Green 4Hz | ALM: Amber 1Hz"
                b.led_meaning = "4 green flashes/s + 1 amber/s = high board temp (>65°C) throttle"
                b.detail = "Thermal protection active"
                dcr_penalty += 1.6
            else:
                b.metric_value = f"{cell_load_pct:.0f}% DSP Load"
                b.led_pattern = "RUN: Green 1Hz | ALM: Off | ACT: Green Solid"
                b.led_meaning = "1 flash/s green = DSP baseband cells active"

        elif b.code == "FS":
            b.temp_c = 40.0 + bbu_temp_offset
            b.metric_value = "9.8 Gbps LOCK"
            b.led_pattern = "RUN: Green 1Hz | ALM: Off"
            b.led_meaning = "1 flash/s green = IQ baseband switching nominal"

        elif b.code == "PM":
            b.temp_c = 36.0 + (bbu_temp_offset * 0.5)
            b.metric_value = f"-{bus_voltage:.1f} V DC"
            b.led_pattern = "PWR: Green Solid | ALM: Off"
            b.led_meaning = "Solid green = -48 V DC backplane rails regulated"

        elif b.code == "FA":
            b.temp_c = 34.0 + (bbu_temp_offset * 0.6)
            if fan_stalled:
                b.status = "FAULT"
                b.metric_value = "0 RPM (STALLED)"
                b.led_pattern = "RUN: Off | ALM: Red Solid"
                b.led_meaning = "RUN off + solid red ALM = fan rotor stalled (replace FA tray)"
                b.detail = "BBU Fan Array failure"
            else:
                b.metric_value = "4,200 RPM"
                b.led_pattern = "RUN: Green 1Hz | ALM: Off"
                b.led_meaning = "1 flash/s green = PWM fan tachometers normal"

        elif b.code == "SA":
            b.temp_c = 33.0
            ext_alarms = (0 if grid_ok else 1) + (1 if fan_stalled else 0)
            b.metric_value = f"{8 - ext_alarms}/8 Normal"
            b.led_pattern = "RUN: Green 1Hz | ALM: Amber 1Hz" if ext_alarms else "RUN: Green 1Hz | ALM: Off"
            b.led_meaning = "1 amber flash/s = external shelter dry-contact alarm active" if ext_alarms else "1 flash/s green = shelter loops clear"

        elif b.code == "CSU":
            b.temp_c = 34.0
            b.metric_value = "FLOAT CHARGE" if grid_ok else "BATTERY DISCHARGE"
            b.led_pattern = "RUN: Green 1Hz | ALM: Off" if grid_ok else "RUN: Green 1Hz | ALM: Amber 2Hz"
            b.led_meaning = "2 amber flashes/s = AC mains lost, running on VRLA battery" if not grid_ok else "1 flash/s green = rectifier float charge"

        elif b.code == "SMR":
            b.temp_c = 42.0
            if not grid_ok:
                b.status = "DEGRADED"
                b.metric_value = "0 / 3 (No AC Mains)"
                b.led_pattern = "PWR: Off | FLT: Amber 1Hz"
                b.led_meaning = "1 amber flash/s = AC input undervoltage (waiting for KPLC/genset)"
                b.detail = "Waiting for KPLC grid or genset"
            elif BoardFault.SMR_RECTIFIER_FAIL in active_board_faults:
                b.status = "FAULT"
                b.metric_value = "2 / 3 Online (SMR-2 Fail)"
                b.led_pattern = "PWR: Green 1Hz | FLT: Red 2Hz"
                b.led_meaning = "2 red flashes/s = SMR rectifier module #2 internal fault"
                b.detail = "Rectifier module #2 fault"
            else:
                b.metric_value = "3 / 3 Online"
                b.led_pattern = "PWR: Green Solid | FLT: Off"
                b.led_meaning = "Solid green on all 3 modules = balanced AC->DC output"

        elif b.code == "LVD":
            b.temp_c = 32.0
            b.metric_value = "CLOSED (42V Trip)"
            b.led_pattern = "LLVD: Green Solid | BLVD: Green Solid"
            b.led_meaning = "Solid green = load & battery contactors closed"

    return HardwareImpact(
        extra_access_loss_db=access_loss,
        extra_bh_loss_db=bh_loss,
        ran_dcr_penalty_pct=dcr_penalty,
    )
