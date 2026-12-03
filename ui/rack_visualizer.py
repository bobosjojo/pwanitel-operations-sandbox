"""Interactive 19-inch Co-Located Rack & Animated Faceplate LED Visualizer."""
from __future__ import annotations

import streamlit as st

from core.hardware_boards import (
    BOARD_FAULT_SPECS,
    SECTION_TITLES,
    BoardFault,
    BoardUnit,
    RackSection,
)
from core.models import Site
from core.state_manager import StateManager
from .compat import stretch_button_kwargs
from .components import esc, flash, md, note, panel_title

_RACK_CSS = """
<style>
@keyframes pt-blink-1hz { 0%, 49% { opacity: 1; } 50%, 100% { opacity: 0.18; } }
@keyframes pt-blink-2hz { 0%, 49% { opacity: 1; } 50%, 100% { opacity: 0.15; } }
@keyframes pt-blink-4hz { 0%, 49% { opacity: 1; } 50%, 100% { opacity: 0.10; } }
@keyframes pt-flicker   { 0%, 100% { opacity: 1; } 35% { opacity: 0.45; } 70% { opacity: 0.95; } }
@keyframes pt-spin      { 0% { transform: rotate(0deg); } 100% { transform: rotate(360deg); } }

.pt-rack-shelf {
  background: #161E27;
  border: 2px solid #2D3B48;
  border-radius: 8px;
  padding: 10px 12px;
  margin-bottom: 12px;
  color: #E6EDF3;
  box-shadow: inset 0 1px 0 rgba(255,255,255,0.06);
}
.pt-rack-hdr {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-size: 0.78rem;
  font-weight: 700;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  color: #9FB1C1;
  border-bottom: 1px solid #283542;
  padding-bottom: 6px;
  margin-bottom: 8px;
}
.pt-board-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
  gap: 8px;
}
.pt-board-card {
  background: #1F2A36;
  border: 1px solid #334354;
  border-left: 4px solid #22C55E;
  border-radius: 6px;
  padding: 8px 10px;
  font-size: 0.78rem;
}
.pt-board-card.degraded { border-left-color: #F59E0B; background: #26231D; }
.pt-board-card.fault    { border-left-color: #EF4444; background: #2B1C20; }
.pt-board-card.offline  { border-left-color: #64748B; opacity: 0.65; }
.pt-board-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
  font-weight: 700;
  color: #F8FAFC;
}
.pt-led-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin: 6px 0 4px 0;
  align-items: center;
}
.pt-led-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  background: #111820;
  border: 1px solid #2B3846;
  border-radius: 999px;
  padding: 2px 7px;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 0.69rem;
  color: #CBD5E1;
}
.pt-led-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  display: inline-block;
}
.pt-led-green { background: #22C55E; box-shadow: 0 0 6px #22C55E; }
.pt-led-red   { background: #EF4444; box-shadow: 0 0 7px #EF4444; }
.pt-led-amber { background: #F59E0B; box-shadow: 0 0 6px #F59E0B; }
.pt-led-off   { background: #475569; }
.pt-anim-1hz  { animation: pt-blink-1hz 1.0s infinite; }
.pt-anim-2hz  { animation: pt-blink-2hz 0.5s infinite; }
.pt-anim-4hz  { animation: pt-blink-4hz 0.25s infinite; }
.pt-anim-flk  { animation: pt-flicker 0.35s infinite; }
.pt-fan-spin  { display: inline-block; animation: pt-spin 1.1s linear infinite; }
</style>
"""


def _render_led_chips(led_pattern: str) -> str:
    chips: list[str] = []
    for seg in led_pattern.split("|"):
        part = seg.strip()
        if not part:
            continue
        low = part.lower()
        color_cls = "pt-led-off"
        if "green" in low:
            color_cls = "pt-led-green"
        elif "red" in low:
            color_cls = "pt-led-red"
        elif "amber" in low:
            color_cls = "pt-led-amber"

        anim_cls = ""
        if "4hz" in low:
            anim_cls = "pt-anim-4hz"
        elif "2hz" in low:
            anim_cls = "pt-anim-2hz"
        elif "1hz" in low or "blink" in low:
            anim_cls = "pt-anim-1hz"
        elif "flicker" in low:
            anim_cls = "pt-anim-flk"

        chips.append(
            f'<span class="pt-led-chip">'
            f'<span class="pt-led-dot {color_cls} {anim_cls}"></span>{esc(part)}'
            f"</span>"
        )
    return "".join(chips)
def _board_card_html(b: BoardUnit) -> str:
    tone = b.status.lower()
    fan_badge = ""
    if b.code == "FA":
        if b.status == "OK":
            fan_badge = ' <span class="pt-fan-spin" title="Fan spinning">&#10052;</span>'
        else:
            fan_badge = ' <span title="Fan stalled">&#9888;</span>'

    leds_html = _render_led_chips(b.led_pattern)
    return (
        f'<div class="pt-board-card {esc(tone)}">'
        f'<div class="pt-board-top">'
        f'<span>{esc(b.slot)} &middot; {esc(b.code)}{fan_badge}</span>'
        f'<span>{b.temp_c:.0f}&deg;C &middot; {esc(b.status)}</span>'
        f'</div>'
        f'<div style="color:#94A3B8;font-size:0.72rem;margin-top:2px">{esc(b.full_name)}</div>'
        f'<div class="pt-led-row">{leds_html}</div>'
        f'<div style="color:#E2E8F0;font-size:0.73rem"><b>{esc(b.metric_label)}:</b> {esc(b.metric_value)}</div>'
        f'<div style="color:#94A3B8;font-size:0.69rem;margin-top:2px"><i>LED Guide: {esc(b.led_meaning)}</i></div>'
        f'</div>'
    )


def render_site_rack(sm: StateManager, site: Site) -> None:
    """Render the 3-shelf co-located hardware rack + board fault/repair controls."""
    panel_title(f"Co-located shelter equipment rack — {site.id} ({site.name})")
    md(_RACK_CSS)

    for sec in (RackSection.MICROWAVE_IDU, RackSection.ZTE_BBU, RackSection.ZTE_POWER):
        boards = [b for b in site.boards if b.section is sec]
        cards = "".join(_board_card_html(b) for b in boards)
        md(
            f'<div class="pt-rack-shelf">'
            f'<div class="pt-rack-hdr"><span>{esc(SECTION_TITLES[sec])}</span>'
            f'<span>{len(boards)} Modules</span></div>'
            f'<div class="pt-board-grid">{cards}</div>'
            f'</div>'
        )

    panel_title(f"Board-level fault simulation & hot-swap repair — {site.id}")
    note("Inject a specific board fault to inspect live faceplate LED blink codes, then hot-swap/repair the module.")

    cols = st.columns(3)
    for idx, (bf, spec) in enumerate(BOARD_FAULT_SPECS.items()):
        with cols[idx % 3]:
            active = bf in site.board_faults
            if active:
                if st.button(
                    f"Repair: {spec.target_board} ({spec.repair_label.split()[0]})",
                    key=f"bf-fix-{site.id}-{bf.value}",
                    help=spec.repair_label,
                    **stretch_button_kwargs(),
                ):
                    sm.clear_board_fault(site.id, bf, reason=spec.repair_label)
                    flash("success", f"Replaced/repaired {spec.target_board} on {site.id}.")
                    st.rerun()
            else:
                if st.button(
                    f"Fault: {spec.label}",
                    key=f"bf-inj-{site.id}-{bf.value}",
                    help=spec.description,
                    **stretch_button_kwargs(),
                ):
                    sm.inject_board_fault(site.id, bf, source="field rack lab")
                    flash("warning", f"Injected {spec.label} on {site.id}.")
                    st.rerun()
