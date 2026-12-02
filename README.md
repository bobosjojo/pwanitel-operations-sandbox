# PwaniTel Operations Sandbox

An interactive, end-to-end **Telecom Network Operations & RF Engineering Sandbox** modeled on a coastal mobile network in **Mombasa, Kenya** (`MSA-01 Mombasa CBD`, `MSA-02 Nyali`, `MSA-03 Changamwe`, and `MSA-04 Likoni`).

Built in Python and Streamlit with a strict headless physics/operations engine (`core/`) decoupled from the UI (`departments/`, `ui/`), the sandbox simulates how physical-layer faults cascade across three interdependent telecom departments in real time.

## Architecture & Three-Department Workflow

### 1. Field & Transmission Maintenance (Department 1)
* **RF & Microwave Link Budget Engine (`core/link_budget.py`, `core/rf_math.py`):** Computes EIRP, feeder attenuation, antenna return loss / VSWR mismatch loss, free-space path loss, urban clutter, ITU-R P.838 coastal rain fade, and dish pointing loss.
* **DC Power Plant Simulation (`core/power_model.py`):** Models -48 V DC rectifiers, VRLA battery discharge curves, Low-Voltage Disconnect (LVD at 42 V), and backup diesel generator fuel burn/refuelling.
* **Field Dispatch & Repair:** Technicians execute timed work orders (`REPLACE_JUMPER`, `START_GENERATOR`, `REALIGN_DISH`) that clear physical faults upon completion.

### 2. RAN & RF Optimization — 4G LTE / 5G NR (Department 2)
* **2D Mobility & Event A3 Handover Engine (`core/ran_math.py`):** Simulates a UE moving along a 2D Mombasa drive route (`Changamwe` → `Mombasa CBD` → `Nyali Bridge` → `Nyali`), evaluating 3GPP Event A3 entering conditions (`Hysteresis` in dB and `Time-to-Trigger` in ms) against live site EIRP and traffic load.
* **KPI & Congestion Cascade:** Tracks Handover Success Rate (HOSR), Ping-Pong Rate, SINR, user throughput, and Drop Call Rate (DCR), raising `CELL_KPI_DEGRADATION` alarms when DCR exceeds 2.0%.

### 3. Central NOC — MS TOP & ITIL Service Operations (Department 3)
* **Ericsson ENM-Style Alarm Console & SLA Governance (`core/alarm_rules.py`, `core/sla.py`):** Tracks active alarms with live Response and Resolution SLA timers.
* **Diagnostic CLI Terminal (`core/noc_cli.py`):** Interactive shell supporting `ping`, `traceroute`, `get_alarm_log`, `check_power_status`, and `show_sites` backed by live node telemetry.
* **Change Management & Trouble Ticketing (`core/noc_workflow.py`):** Enforces Maintenance Window checks, routes tickets to `Field Maintenance` or `Back Office RF`, generates downloadable **Post-Incident Root Cause Analysis (RCA)** reports, and grades L1 performance (**MTTR**, **SLA Compliance %**, **Escalation Routing Accuracy %**, and **False MW Tickets**).

## Quick Start

```bash
pip install -r requirements.txt
py -m streamlit run app.py
```

Run the automated unit test suite (111 tests):

```bash
py -m pytest -v
```
