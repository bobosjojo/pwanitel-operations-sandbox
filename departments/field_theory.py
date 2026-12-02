"""Theory-to-Practice guide for Department 1 (Field & Transmission)."""
from __future__ import annotations

import streamlit as st


def render_guide() -> None:
    with st.expander("Engineering and MS TOP theory guide"):
        link, vswr, rain, power, itil = st.tabs(
            ["Link budget", "VSWR and the feeder", "Rain and fade margin", "DC power", "ITIL and MS TOP"]
        )

        with link:
            st.markdown(
                "A link budget follows the signal from the transmitter output to the receiver, "
                "adding gains and subtracting losses in dB."
            )
            st.latex(r"\mathrm{EIRP} = P_{tx} - L_{feeder} - L_{mismatch} + G_t")
            st.latex(
                r"\mathrm{RSL} = \mathrm{EIRP} - \mathrm{FSPL} - L_{clutter} - L_{rain} + G_r - L_{rx}"
            )
            st.latex(
                r"\mathrm{FSPL\,(dB)} = 92.45 + 20\log_{10} d_{km} + 20\log_{10} f_{GHz}"
            )
            st.markdown(
                "Free-space loss grows 6 dB for every doubling of distance or frequency. Real urban "
                "paths lose more, which the sandbox adds as a clutter term on the access link.\n\n"
                "**RSL versus RSRP.** On the access link the handset reports RSRP, the power of a "
                "single reference-signal resource element, not the whole carrier."
            )
            st.latex(r"\mathrm{RSRP} = \mathrm{RSL} - 10\log_{10}(12\,N_{RB})")
            st.markdown(
                "A 20 MHz LTE carrier has 100 resource blocks, so 1200 subcarriers, and RSRP sits "
                "30.8 dB below the wideband level. The sandbox alarms when cell-edge RSRP falls "
                "below **-95 dBm**."
            )

        with vswr:
            st.markdown(
                "VSWR measures how much power the antenna system reflects instead of radiating."
            )
            st.latex(
                r"|\Gamma| = \frac{\mathrm{VSWR}-1}{\mathrm{VSWR}+1}"
                r"\qquad \mathrm{VSWR} = \frac{1+|\Gamma|}{1-|\Gamma|}"
            )
            st.latex(
                r"\mathrm{RL} = -20\log_{10}|\Gamma|"
                r"\qquad L_{mismatch} = -10\log_{10}\!\left(1-|\Gamma|^{2}\right)"
            )
            st.markdown(
                "A VSWR of 1.5:1 is a return loss of 14 dB and wastes about 0.18 dB. The sandbox raises "
                "a minor alarm above **1.5:1**, major above 2:1, and critical above 3.5:1, where the "
                "power amplifier protects itself by switching off.\n\n"
                "**Why the feeder hides faults.** A reflection from the antenna end travels down the "
                "feeder and is attenuated on the way, so the radio sees a smaller reflection than the "
                "antenna really produces:"
            )
            st.latex(r"|\Gamma_{in}| = |\Gamma_{load}| \cdot 10^{-A/10}")
            st.markdown(
                "where *A* is the one-way feeder loss in dB. Behind about 3 dB of feeder, the VSWR at the "
                "radio can never read above 3:1 even if the antenna is a dead short. A remote radio unit "
                "mounted beside the antenna has almost no feeder, sees the whole mismatch, and trips its "
                "protection. Try the same water-ingress fault with a 0 m and a 60 m feeder."
            )

        with rain:
            st.markdown(
                "Rain absorbs and scatters microwave energy. Attenuation per kilometre follows a power "
                "law in rain rate, with coefficients from ITU-R P.838-3:"
            )
            st.latex(
                r"\gamma_R = k\,R^{\alpha}\ \mathrm{(dB/km)}"
                r"\qquad L_{rain} = \gamma_R \, d_{eff}"
                r"\qquad d_{eff} = \frac{d}{1 + d/d_0},\ d_0 = 35\,e^{-0.015R}"
            )
            st.markdown(
                "The effective length *d<sub>eff</sub>* is shorter than the hop because rain cells are "
                "finite. At 15 GHz and 50 mm/h the specific attenuation is about 3 dB/km, while at "
                "1.8 GHz it is negligible, which is why rain fade is a backhaul problem, not an access "
                "problem.",
                unsafe_allow_html=True,
            )
            st.latex(r"\text{Fade margin} = \mathrm{RSL} - P_{threshold}")
            st.latex(
                r"L_{pointing} = 12\left(\frac{\theta}{\theta_{3\,dB}}\right)^{2}"
                r"\qquad \theta_{3\,dB} \approx \sqrt{\frac{27000}{G}}"
            )
            st.markdown(
                "Fade margin is the safety buffer between the received level and the level at which the "
                "link drops. A misaligned dish quietly eats it: a dish knocked off by one beamwidth loses "
                "12 dB, and a high-gain dish has a narrower beam so the same twist costs far more. The "
                "sandbox raises a **minor** alarm when the level is 6 dB below the commissioned value, "
                "**major** at 15 dB, and **critical** (link down) when the fade margin reaches 0 dB. "
                "Rain coefficients are tabulated at selected frequencies and interpolated; check them "
                "against the Recommendation before real design work."
            )

        with power:
            st.markdown(
                "A site runs on a -48 V DC plant: rectifiers feed the load and float-charge a battery "
                "bank (24 lead-acid cells, 54 V on charge). When mains fail the battery carries the "
                "load and its voltage falls along the discharge curve."
            )
            st.latex(
                r"t_{autonomy} \approx \frac{C_{Ah}\,\bar{V}}{P_{load}}"
            )
            st.markdown(
                "The battery-low alarm fires below **44 V**, only a few minutes before the "
                "low-voltage disconnect opens at 42 V and the site goes dark, so the real warning is the "
                "mains-failure alarm that arrives first. A generator restores service and recharges the "
                "battery, but the utility outage is still open until KPLC restores supply. Sandbox time "
                "is compressed (60 simulated seconds per real second by default) and the model ignores "
                "temperature and capacity loss at high discharge rates."
            )

        with itil:
            st.markdown(
                "**Event, incident, problem, change.** These are different records.\n\n"
                "- An **event** is anything the monitoring notices, such as a VSWR alarm.\n"
                "- An **incident** is an unplanned interruption to a service or a drop in its quality. "
                "The goal is to restore service quickly: replace the jumper and the alarm clears.\n"
                "- A **problem** is the underlying cause of one or more incidents. Water ingress at the "
                "same site three times in a month is a problem, and the fix might be a new weatherproofing "
                "standard rather than another visit.\n"
                "- A **change** is any planned addition, modification or removal that could affect "
                "services, for example swapping an antenna. Approved changes run inside a maintenance "
                "window, and alarms raised by planned work must not become incident tickets.\n\n"
                "**Front office, back office, field.** In a managed-services operation (Ericsson's MS TOP "
                "is one example) the NOC front office triages and routes, the back office resolves radio "
                "and core issues remotely, and field maintenance fixes anything physical. This view is "
                "the field: power, feeders, connectors and dishes."
            )
