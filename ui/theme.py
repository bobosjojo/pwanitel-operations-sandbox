"""Visual theme for the sandbox: a quiet, cool-grey operations console.

Design intent
-------------
* The interface stays calm so the signal on screen (alarm severity, link
  levels, battery voltage) is the only thing that carries colour.
* Severity colours follow the telecom convention (red critical, orange major,
  yellow minor, green cleared) and always travel with a text label.
* One typeface family: Barlow for text, Barlow Semi Condensed for numbers and
  headings. If the font host is unreachable the system sans-serif takes over.
"""
from __future__ import annotations

import streamlit as st

PALETTE = {
    "ink": "#17262F",
    "muted": "#5A6B75",
    "paper": "#EDF1F3",
    "panel": "#FFFFFF",
    "rule": "#D2DBE0",
    "accent": "#0B7A75",        # monsoon teal: measured values, gains, selection
    "accent_deep": "#12333F",   # final levels in the link budget
    "slate": "#6F8391",         # ordinary losses
    "critical": "#C62828",
    "major": "#D96A0B",
    "minor": "#B38600",
    "ok": "#2E7D32",
}

SEVERITY_COLOR = {
    "CRITICAL": PALETTE["critical"],
    "MAJOR": PALETTE["major"],
    "MINOR": PALETTE["minor"],
}

FONT_STACK = "'Barlow', system-ui, -apple-system, 'Segoe UI', Roboto, 'Helvetica Neue', sans-serif"
DISPLAY_STACK = "'Barlow Semi Condensed', 'Barlow', system-ui, -apple-system, 'Segoe UI', sans-serif"

_CSS = f"""
@import url('https://fonts.googleapis.com/css2?family=Barlow:wght@400;500;600&family=Barlow+Semi+Condensed:wght@500;600;700&display=swap');

:root {{
  --ink: {PALETTE['ink']}; --muted: {PALETTE['muted']}; --paper: {PALETTE['paper']};
  --panel: {PALETTE['panel']}; --rule: {PALETTE['rule']};
  --accent: {PALETTE['accent']}; --critical: {PALETTE['critical']};
  --major: {PALETTE['major']}; --minor: {PALETTE['minor']}; --ok: {PALETTE['ok']};
  --font-body: {FONT_STACK}; --font-display: {DISPLAY_STACK};
}}

.stApp {{ background: var(--paper); color: var(--ink); font-family: var(--font-body); }}
.block-container {{ padding-top: 2rem; max-width: 1480px; }}
.stApp h1, .stApp h2, .stApp h3, .stApp h4 {{
  font-family: var(--font-display); color: var(--ink); letter-spacing: 0;
}}

/* ---- banner ---- */
.pt-banner h1 {{
  font-size: 1.95rem; font-weight: 700; line-height: 1.15; margin: 0; padding: 0;
}}
.pt-banner p {{ color: var(--muted); margin: .3rem 0 0; font-size: .95rem; }}

/* ---- global status bar ---- */
.pt-status {{
  display: grid; grid-template-columns: repeat(5, minmax(0, 1fr));
  background: var(--panel); border: 1px solid var(--rule); border-radius: 6px;
  margin: 1rem 0 1.25rem;
}}
.pt-status > div {{ padding: .65rem 1rem; border-left: 1px solid var(--rule); }}
.pt-status > div:first-child {{ border-left: 0; }}
.pt-status .k {{ font-size: .8rem; color: var(--muted); }}
.pt-status .v {{
  font-family: var(--font-display); font-size: 1.6rem; font-weight: 600; line-height: 1.2;
  font-variant-numeric: tabular-nums;
}}
.pt-status .v small {{ font-size: .9rem; font-weight: 500; color: var(--muted); margin-right: .6rem; }}
.pt-status .s {{ font-size: .8rem; color: var(--muted); }}
.pt-crit {{ color: var(--critical); }} .pt-maj {{ color: var(--major); }}
@media (max-width: 960px) {{
  .pt-status {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
  .pt-status > div {{ border-left: 0; border-top: 1px solid var(--rule); }}
}}

/* ---- headings inside panels ---- */
.pt-panel-title {{
  font-family: var(--font-display); font-weight: 600; font-size: 1.1rem; margin: 1.2rem 0 .35rem;
}}
.pt-note {{ color: var(--muted); font-size: .85rem; margin: .15rem 0 .5rem; }}

/* ---- site strip ---- */
.pt-sites {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: .6rem; margin: 0 0 .4rem; }}
.pt-site {{
  background: var(--panel); border: 1px solid var(--rule); border-radius: 6px;
  padding: .5rem .75rem; display: grid; grid-template-columns: 1fr auto; gap: .1rem .5rem;
  align-items: center;
}}
.pt-site.sel {{ box-shadow: inset 0 -3px 0 var(--accent); border-color: #9FB7BE; }}
.pt-site .n {{ font-family: var(--font-display); font-weight: 600; font-size: 1.02rem; }}
.pt-site .n span {{ font-family: var(--font-body); font-weight: 400; color: var(--muted); font-size: .85rem; margin-left: .25rem; }}
.pt-site .r {{ grid-column: 1 / -1; font-size: .8rem; color: var(--muted); font-variant-numeric: tabular-nums; }}
@media (max-width: 960px) {{ .pt-sites {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }} }}

/* ---- readout tiles ---- */
.pt-tile {{
  background: var(--panel); border: 1px solid var(--rule); border-left: 4px solid var(--rule);
  border-radius: 6px; padding: .55rem .8rem; height: 100%;
}}
.pt-tile.ok {{ border-left-color: var(--ok); }}
.pt-tile.warn {{ border-left-color: var(--minor); }}
.pt-tile.bad {{ border-left-color: var(--critical); }}
.pt-tile .k {{ font-size: .8rem; color: var(--muted); }}
.pt-tile .v {{
  font-family: var(--font-display); font-size: 1.75rem; font-weight: 600; line-height: 1.2;
  font-variant-numeric: tabular-nums;
}}
.pt-tile .u {{ font-size: .9rem; font-weight: 500; color: var(--muted); margin-left: .25rem; }}
.pt-tile .h {{ font-size: .8rem; color: var(--muted); }}

/* ---- pills ---- */
.pt-pill {{
  display: inline-block; padding: .05rem .55rem; border-radius: 999px;
  font-size: .75rem; font-weight: 600; white-space: nowrap;
}}
.pt-critical, .pt-down {{ background: #FBE3E1; color: #8E1B1B; }}
.pt-major {{ background: #FDEBD9; color: #8A3F05; }}
.pt-minor, .pt-degraded {{ background: #F8EFC4; color: #5F4900; }}
.pt-up, .pt-cleared {{ background: #DDF0DF; color: #1F5E23; }}
.pt-neutral {{ background: #E3EAED; color: #33444E; }}

/* ---- tables ---- */
.pt-scroll {{ overflow-x: auto; }}
.pt-table {{
  width: 100%; border-collapse: collapse; background: var(--panel);
  border: 1px solid var(--rule); font-size: .88rem;
}}
.pt-table th {{
  text-align: left; font-weight: 600; color: var(--muted); font-size: .78rem;
  padding: .45rem .65rem; border-bottom: 1px solid var(--rule); white-space: nowrap;
}}
.pt-table td {{ padding: .5rem .65rem; border-bottom: 1px solid #E8EDF0; vertical-align: top; }}
.pt-table td.num {{ font-variant-numeric: tabular-nums; white-space: nowrap; }}
.pt-table .sub {{ display: block; color: var(--muted); font-size: .78rem; margin-top: .1rem; }}
.pt-table tr.sev-critical td:first-child {{ box-shadow: inset 4px 0 0 var(--critical); }}
.pt-table tr.sev-major td:first-child {{ box-shadow: inset 4px 0 0 var(--major); }}
.pt-table tr.sev-minor td:first-child {{ box-shadow: inset 4px 0 0 var(--minor); }}
.pt-late {{ color: var(--critical); font-weight: 600; }}

/* ---- event list ---- */
.pt-events {{ list-style: none; margin: 0; padding: 0; font-size: .86rem; }}
.pt-events li {{
  display: grid; grid-template-columns: 4.4rem 5.2rem 1fr; gap: .6rem;
  padding: .32rem 0; border-bottom: 1px solid #E1E8EB;
}}
.pt-events .t {{ color: var(--muted); font-variant-numeric: tabular-nums; }}
.pt-events .s {{ font-weight: 600; }}

/* ---- empty state ---- */
.pt-empty {{
  background: var(--panel); border: 1px dashed #B5C3CA; border-radius: 6px;
  padding: 1.1rem 1.3rem; margin: .5rem 0 1rem;
}}
.pt-empty h4 {{ margin: 0 0 .25rem; }}
.pt-empty p {{ margin: 0; color: var(--muted); }}
"""


def inject_theme() -> None:
    st.markdown(f"<style>{_CSS}</style>", unsafe_allow_html=True)
