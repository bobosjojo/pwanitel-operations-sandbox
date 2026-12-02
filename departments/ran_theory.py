"""Theory-to-Practice guide for Department 2 (RAN & RF Optimization)."""
from __future__ import annotations

import streamlit as st


def render_guide() -> None:
    with st.expander("Engineering and MS TOP theory guide"):
        a3, tradeoff, capacity, cascade = st.tabs(
            ["3GPP Event A3", "Ping-pong vs. RLF trade-off", "SINR & throughput", "Cross-department cascade"]
        )

        with a3:
            st.markdown(
                "In 4G LTE and 5G NR connected-mode mobility, the UE continuously measures the "
                "Reference Signal Received Power (RSRP) of its serving cell and neighboring cells. "
                "An intra-frequency handover is triggered when **Event A3** (*Neighbor becomes offset "
                "better than serving*) stays true for the **Time-to-Trigger (TTT)**:"
            )
            st.latex(
                r"M_n + O_{fn} + O_{cn} - \mathrm{Hys} > M_s + O_{fs} + O_{cs} + \mathrm{Off}"
            )
            st.markdown(
                "When cell-individual offsets are zero, a handover executes only if the neighbor "
                "exceeds the serving RSRP by at least the **Hysteresis margin (dB)** continuously "
                "throughout **TTT (ms)**."
            )

        with tradeoff:
            st.markdown(
                "RF optimization balances two opposing failure modes at cell borders:\n\n"
                "- **Too-Early Handover / Ping-Pong (Hysteresis too low or TTT too short):** "
                "Random shadow fading causes the UE to bounce rapidly back and forth between "
                "MSA-01 and MSA-02. Each handover consumes signaling overhead on X2/Xn and S1/NG "
                "interfaces and risks brief packet loss.\n"
                "- **Too-Late Handover / Radio Link Failure (Hysteresis too high or TTT too long):** "
                "As the UE drives away from Mombasa CBD across Nyali Bridge, the serving RSRP "
                "falls below the receiver sensitivity threshold ($Q_{out} = -108\\,\\mathrm{dBm}$) "
                "before the handover command can be delivered, resulting in a dropped call."
            )

        with capacity:
            st.markdown(
                "User throughput depends on both radio signal quality (**SINR**) and how many "
                "Physical Resource Blocks (PRBs) remain free in the serving cell:"
            )
            st.latex(
                r"\mathrm{SINR} = \frac{P_{\text{serving}}}{\sum P_{\text{neighbor}} \cdot \rho_{\text{load}} + N_0}"
                r"\qquad R_{\text{user}} \approx B_{\text{eff}} \cdot \log_2(1 + \mathrm{SINR}) \cdot (1 - \alpha \rho_{\text{load}})"
            )
            st.markdown(
                "When a neighboring tower carries heavy traffic ($\\rho_{\\text{load}} \\to 100\\%$), "
                "two effects degrade user throughput simultaneously: higher co-channel interference "
                "from loaded neighbor PRBs lowers SINR, and scheduler contention shrinks the share "
                "of bandwidth available to each handset."
            )

        with cascade:
            st.markdown(
                "**Why L2 RAN works closely with NOC L1 and Field Maintenance:**\n\n"
                "- If **Department 1** injects *Water ingress in feeder* on `MSA-01`, the radiated EIRP "
                "drops, shrinking `MSA-01`'s coverage ring on the map and shifting the handover border "
                "closer to Mombasa CBD.\n"
                "- If `MSA-01` goes completely **DOWN** (mains + battery exhaustion or backhaul cut), "
                "its traffic spills onto `MSA-02` and `MSA-03`, pushing their offered load above 100% "
                "and raising a **`CELL_KPI_DEGRADATION`** alarm in the Central NOC when Drop Call Rate "
                "exceeds **2.0%**."
            )
