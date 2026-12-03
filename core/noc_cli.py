"""Simulated NOC Diagnostic CLI Terminal (Department 3).

Supports Ericsson ENM, MINI-LINK, ZTE NetNumen BBU, and ZXDU68 power commands:
`ping`, `traceroute`, `get_alarm_log`, `check_power_status`, `show_rack`, `show_leds`.
"""
from __future__ import annotations

from .hardware_boards import SECTION_TITLES, RackSection
from .models import NetworkState, PowerSource, Site


def _find_site(state: NetworkState, token: str) -> Site | None:
    target = token.strip().upper()
    for site in state.sites.values():
        if site.id.upper() == target or site.ip_address == token.strip():
            return site
    return None


def _is_reachable(site: Site) -> tuple[bool, str]:
    if site.power.source is PowerSource.NONE:
        return False, "Site DC power disconnected (BLVD open at 42 V)"
    bh = site.backhaul_result
    if bh is not None and bh.fade_margin_db is not None and bh.fade_margin_db < 0.0:
        return False, "Microwave backhaul LOS to MSA-HUB (fade margin < 0 dB)"
    return True, "OK"


def run_cli_command(state: NetworkState, raw_cmd: str) -> str:
    """Execute one diagnostic CLI command against the live ``NetworkState``."""
    parts = raw_cmd.strip().split()
    if not parts:
        return ""
    cmd = parts[0].lower()

    if cmd in ("help", "?"):
        return (
            "PwaniTel ENM / ZTE NetNumen Diagnostic Shell — Available Commands:\n"
            "  ping <site_ip | site_id>          Test ICMP reachability to eNodeB/gNodeB\n"
            "  traceroute <site_ip | site_id>    Trace IP backhaul hops via MSA-HUB\n"
            "  get_alarm_log <site_id>           Fetch active & recent alarms on node\n"
            "  check_power_status <site_id>      Query ZTE ZXDU68 -48 V DC & battery\n"
            "  show_rack <site_id>               Inspect MINI-LINK, ZTE BBU & ZXDU68 boards\n"
            "  show_leds <site_id>               Read faceplate LED flash rates & meanings\n"
            "  show_sites                        List managed Mombasa site IDs and IPs"
        )

    if cmd == "show_sites":
        lines = ["SITE_ID   NAME             MGMT_IP       STATUS     MW_ACTIVE"]
        for s in state.sites.values():
            mw = "YES" if s.has_active_mw else "NO"
            lines.append(f"{s.id:<9} {s.name:<16} {s.ip_address:<13} {s.status.value:<10} {mw}")
        return "\n".join(lines)

    if len(parts) < 2:
        return f"Usage error: '{cmd}' requires a <site_id> or <site_ip>. Type 'help' for syntax."

    site = _find_site(state, parts[1])
    if site is None:
        return f"Error: Unknown host or site '{parts[1]}'. Run 'show_sites' to list valid targets."

    reachable, fail_reason = _is_reachable(site)

    if cmd == "ping":
        header = f"PING {site.id} ({site.ip_address}) 56(84) bytes of data."
        if not reachable:
            return (
                f"{header}\n"
                f"Request timeout for icmp_seq 1\n"
                f"Request timeout for icmp_seq 2\n"
                f"Request timeout for icmp_seq 3\n"
                f"--- {site.ip_address} ping statistics ---\n"
                f"3 packets transmitted, 0 received, 100% packet loss [{fail_reason}]"
            )
        bh = site.backhaul_result
        degraded_bh = bh is not None and (bh.fade_depth_db or 0.0) > 6.0
        rtt = 18.4 if degraded_bh else 6.2
        loss = "0% packet loss" if not degraded_bh else "0% packet loss (high microwave jitter)"
        return (
            f"{header}\n"
            f"64 bytes from {site.ip_address}: icmp_seq=1 ttl=62 time={rtt:.1f} ms\n"
            f"64 bytes from {site.ip_address}: icmp_seq=2 ttl=62 time={rtt + 0.4:.1f} ms\n"
            f"64 bytes from {site.ip_address}: icmp_seq=3 ttl=62 time={rtt - 0.2:.1f} ms\n"
            f"--- {site.ip_address} ping statistics ---\n"
            f"3 packets transmitted, 3 received, {loss}"
        )

    if cmd == "traceroute":
        lines = [
            f"traceroute to {site.id} ({site.ip_address}), 30 hops max",
            "  1  10.77.0.1 (MSA-CORE-GW)      1.1 ms   1.0 ms   1.1 ms",
            "  2  10.77.0.14 (MSA-HUB-AGG)     3.4 ms   3.3 ms   3.5 ms",
        ]
        if not reachable:
            lines.append(f"  3  * * *  [Hop 3 unreachable: {fail_reason}]")
        else:
            lines.append(f"  3  {site.ip_address} ({site.id}-BBU-CC)   6.3 ms   6.1 ms   6.4 ms")
        return "\n".join(lines)

    if cmd == "get_alarm_log":
        site_alarms = [a for a in state.alarms if a.site_id == site.id]
        if not site_alarms:
            return f"[{site.id}] No alarms recorded in node buffer."
        lines = [f"[{site.id}] Node Alarm Log ({len(site_alarms)} entries):"]
        for a in site_alarms[-10:]:
            ts = a.created_at.strftime("%H:%M:%S")
            mw_tag = " [IN_MW]" if a.during_mw else ""
            lines.append(
                f"  {ts} | {a.alarm_id} | {a.severity.value:<8} | {a.status.value:<7} | "
                f"{a.alarm_type.value}{mw_tag} — {a.title}"
            )
        return "\n".join(lines)

    if cmd == "check_power_status":
        p = site.power
        grid_str = "HEALTHY (230V AC)" if site.grid_ok else "FAILED (0V AC)"
        gen_str = (
            "RUNNING" if (p.generator_running and p.generator_fuel_pct > 0)
            else ("NOT INSTALLED" if not p.generator_present else "STANDBY / STOPPED")
        )
        return (
            f"=== {site.id} ({site.name}) ZTE ZXDU68 -48V DC Plant ===\n"
            f"  Active Source   : {p.source.value}\n"
            f"  KPLC Grid Mains : {grid_str}\n"
            f"  DC Bus Voltage  : {site.battery_voltage:.2f} V (Low alarm < 44.0 V, BLVD = 42.0 V)\n"
            f"  Battery SoC     : {p.battery_soc_pct:.1f}% ({p.battery_capacity_ah:.0f} Ah bank)\n"
            f"  Backup Genset   : {gen_str} (Fuel: {p.generator_fuel_pct:.0f}%)\n"
            f"  Site Load       : {p.load_w:.0f} W"
        )

    if cmd in ("show_rack", "show_leds"):
        lines = [f"=== {site.id} ({site.name}) Co-Located Equipment Rack ==="]
        for sec in (RackSection.MICROWAVE_IDU, RackSection.ZTE_BBU, RackSection.ZTE_POWER):
            lines.append(f"\n[{SECTION_TITLES[sec]}]")
            for b in [x for x in site.boards if x.section is sec]:
                if cmd == "show_leds":
                    lines.append(f"  {b.slot:<10} {b.code:<4} [{b.status:<8}] {b.led_pattern} -> {b.led_meaning}")
                else:
                    lines.append(f"  {b.slot:<10} {b.code:<4} [{b.status:<8}] {b.temp_c:4.1f}°C | {b.metric_value} | {b.led_pattern}")
        return "\n".join(lines)

    return f"Unknown command '{cmd}'. Type 'help' to see supported NOC diagnostic commands."
