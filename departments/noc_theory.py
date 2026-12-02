"""Theory-to-Practice guide for Department 3 (Central NOC — MS TOP & ITIL v4)."""
from __future__ import annotations

import streamlit as st


def render_guide() -> None:
    with st.expander("Engineering and MS TOP theory guide"):
        workflow, mw, routing, sla = st.tabs(
            ["MS TOP L1 Workflow", "Change & Maintenance Windows", "Escalation Matrix", "SLA & MTTR Governance"]
        )

        with workflow:
            st.markdown(
                "In **Ericsson's Managed Services Telecom Operations Practice (MS TOP)** and "
                "**TM Forum eTOM**, the Central NOC Front Office (L1) owns end-to-end incident "
                "lifecycle governance:\n\n"
                "1. **Alarm Surveillance & Acknowledgment:** Acknowledge incoming ENM alarms within "
                "the initial Response SLA window so no fault goes unnoticed.\n"
                "2. **Change Correlation (Maintenance Window Check):** Always check whether the "
                "affected site is inside an approved Change Management window before raising an Incident.\n"
                "3. **First-Level Diagnostics (CLI Triage):** Run `ping`, `traceroute`, `get_alarm_log`, "
                "and `check_power_status` to isolate power/backhaul outages from radio KPI degradation.\n"
                "4. **Trouble Ticket Dispatch & Verification:** Route to the right resolving group, "
                "verify alarm clearance after repair, and close with a **Root Cause Analysis (RCA)**."
            )

        with mw:
            st.markdown(
                "**ITIL v4 Incident vs. Change Enablement:**\n\n"
                "- An **Approved Change** (e.g., antenna swap or rectifier upgrade) runs inside a "
                "scheduled **Maintenance Window (MW)**.\n"
                "- Planned work routinely triggers transient `VSWR_HIGH` or `NODE_UNREACHABLE` alarms. "
                "Raising a Trouble Ticket during an active MW creates false incident noise and penalizes "
                "your NOC scorecard."
            )

        with routing:
            st.markdown(
                "**MS TOP Escalation Boundaries:**\n\n"
                "- **Field Maintenance (FM):** Physical layer and site infrastructure — commercial mains "
                "failures, low DC battery voltage, diesel generator refuelling, high antenna VSWR / "
                "water ingress, and microwave dish realignment.\n"
                "- **Back Office — RF & RAN Optimization (L2):** Logical radio parameters and mobility — "
                "`CELL_KPI_DEGRADATION`, Event A3 Hysteresis/TTT tuning, and handover failures."
            )

        with sla:
            st.markdown(
                "**Service Level Agreements (SLAs) & KPIs:**\n\n"
                "- **Response SLA:** Time from alarm creation until L1 NOC acknowledges the event "
                "(Critical: 5 min, Major: 15 min, Minor: 30 min).\n"
                "- **Resolution SLA & MTTR:** Mean Time to Repair measures total elapsed time from "
                "ticket creation to verified service restoration and closure."
            )
            st.latex(
                r"\mathrm{MTTR} = \frac{\sum (t_{\text{closed}} - t_{\text{opened}})}{N_{\text{closed}}}"
                r"\qquad \mathrm{Availability\,(\%)} = \left(1 - \frac{\text{Downtime}}{\text{Total Time}}\right)\times 100"
            )
