"""Headless UI tests using Streamlit's AppTest.

These drive the real app script, so they cover the widget plumbing (callbacks,
controlled widget state, fragments) that the pure-core tests cannot.
"""
from datetime import timedelta
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from core.models import AlarmType, FaultType, FieldAction, PathKind, Role, SiteStatus
from core.session import _KEY as MANAGER_KEY


APP_PATH = Path(__file__).resolve().parent.parent / "app.py"


def fresh_app() -> AppTest:
    at = AppTest.from_file(str(APP_PATH), default_timeout=30)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def manager(at: AppTest):
    return at.session_state[MANAGER_KEY]


def key(site: str, *parts: str, epoch: int = 0) -> str:
    return ":".join(("d1", str(epoch), site, *parts))


def pick_role(at: AppTest, role: Role) -> None:
    at.sidebar.radio(key="role").set_value(role.value).run()
    assert not at.exception, [e.value for e in at.exception]


def pick_site(at: AppTest, site_id: str) -> None:
    at.radio(key="d1_site").set_value(site_id).run()
    assert not at.exception, [e.value for e in at.exception]


def page_text(at: AppTest) -> str:
    return " ".join(m.value for m in at.markdown)


def test_app_loads_healthy():
    at = fresh_app()
    assert not at.error
    sm = manager(at)
    assert sm.active_alarms() == []
    text = page_text(at)
    assert "PwaniTel" in text and "Network availability" in text
    assert "100.00%" in text
    assert at.radio(key="role").value == Role.FIELD_FM.value
    assert at.radio(key="d1_site").value == "MSA-01"


def test_slider_changes_flow_into_shared_state():
    at = fresh_app()
    sm = manager(at)
    before = sm.site("MSA-01").rsl_dbm
    at.slider(key=key("MSA-01", "ACCESS", "tx_power_dbm")).set_value(37.0).run()
    assert not at.exception
    assert sm.site("MSA-01").access.tx_power_dbm == 37.0
    assert sm.site("MSA-01").rsl_dbm == pytest.approx(before - 6.0)
    # The widget still shows the manager's value after the rerun.
    assert at.slider(key=key("MSA-01", "ACCESS", "tx_power_dbm")).value == 37.0


def test_fault_toggle_raises_alarms_and_updates_the_page():
    at = fresh_app()
    pick_site(at, "MSA-02")
    at.toggle(key=key("MSA-02", "fault", "WATER_INGRESS")).set_value(True).run()
    assert not at.exception
    sm = manager(at)
    assert FaultType.WATER_INGRESS in sm.site("MSA-02").faults
    assert {a.alarm_type for a in sm.active_alarms("MSA-02")} == {AlarmType.VSWR_HIGH, AlarmType.LOW_RSL}
    text = page_text(at)
    assert "Antenna VSWR High" in text
    assert "1 critical" not in text  # sanity: status bar is rendered with live counts
    assert at.toggle(key=key("MSA-02", "fault", "WATER_INGRESS")).value is True

    # Toggling off clears it again.
    at.toggle(key=key("MSA-02", "fault", "WATER_INGRESS")).set_value(False).run()
    assert not at.exception
    assert sm.active_alarms("MSA-02") == []


def test_dispatch_button_starts_a_work_order_and_time_completes_it():
    at = fresh_app()
    sm = manager(at)
    pick_site(at, "MSA-03")
    at.toggle(key=key("MSA-03", "fault", "WATER_INGRESS")).set_value(True).run()

    button = at.button(key=key("MSA-03", "action", "REPLACE_JUMPER"))
    assert not button.disabled
    button.click().run()
    assert not at.exception
    assert len(sm.state.work_orders) == 1
    assert at.button(key=key("MSA-03", "action", "REPLACE_JUMPER")).disabled  # already under way
    assert any("dispatched" in s.value for s in at.success)

    sm.tick(61 * 60)
    at.run()
    assert not at.exception
    assert FaultType.WATER_INGRESS not in sm.site("MSA-03").faults
    assert sm.active_alarms("MSA-03") == []


def test_mains_failure_on_the_page_and_generator_dispatch():
    at = fresh_app()
    sm = manager(at)
    pick_site(at, "MSA-04")
    at.toggle(key=key("MSA-04", "fault", "MAINS_FAIL")).set_value(True).run()
    assert not at.exception
    assert sm.site("MSA-04").status is SiteStatus.UP
    assert "Commercial Mains Failure" in page_text(at)

    sm.tick(3 * 3600)
    at.run()
    assert not at.exception
    assert sm.site("MSA-04").status is SiteStatus.DOWN
    assert "Node Unreachable" in page_text(at)

    at.button(key=key("MSA-04", "action", "START_GENERATOR")).click().run()
    sm.tick(46 * 60)
    at.run()
    assert not at.exception
    assert sm.site("MSA-04").status is SiteStatus.UP


def test_backhaul_path_view_and_rain_slider():
    at = fresh_app()
    sm = manager(at)
    pick_site(at, "MSA-03")
    at.radio(key="d1_path").set_value(PathKind.BACKHAUL.value).run()
    assert not at.exception
    text = page_text(at)
    assert "RSL at the hub" in text and "Rain fade" in text

    sm.inject_fault("MSA-03", FaultType.MW_MISALIGNMENT)
    at.slider(key=key("MSA-03", "rain")).set_value(100.0).run()
    assert not at.exception
    assert sm.site("MSA-03").status is SiteStatus.DOWN
    assert "Microwave Link Down" in page_text(at)


def test_choice_selector_changes_the_carrier_frequency():
    at = fresh_app()
    at.selectbox(key=key("MSA-01", "ACCESS", "freq_ghz")).set_value(2.6).run()
    assert not at.exception
    assert manager(at).site("MSA-01").access.freq_ghz == 2.6


@pytest.mark.parametrize("role", list(Role))
def test_every_role_renders(role):
    at = fresh_app()
    pick_role(at, role)
    assert not at.error
    assert "Network availability" in page_text(at)


def test_other_roles_see_the_cascade():
    at = fresh_app()
    sm = manager(at)
    sm.inject_fault("MSA-03", FaultType.MW_MISALIGNMENT)
    sm.set_rain_rate("MSA-03", 100.0)

    pick_role(at, Role.NOC_L1)
    text = page_text(at)
    assert "Node Unreachable" in text and "MSA-03" in text

    pick_role(at, Role.RF_RAN_L2)
    text = page_text(at)
    assert "absorbing 18 points from neighbours" in text
    assert "carrying no traffic" in text


def test_instructor_chaos_and_clear():
    at = fresh_app()
    pick_role(at, Role.INSTRUCTOR)
    at.button(key="chaos_inject").click().run()
    assert not at.exception
    sm = manager(at)
    assert sum(len(s.faults) for s in sm.state.sites.values()) == 1
    assert any("Injected" in s.value for s in at.success)

    at.button(key="chaos_clear").click().run()
    assert not at.exception
    assert sum(len(s.faults) for s in sm.state.sites.values()) == 0


def test_reset_button_rebuilds_state_and_widgets():
    at = fresh_app()
    sm = manager(at)
    sm.inject_fault("MSA-02", FaultType.WATER_INGRESS)
    at.slider(key=key("MSA-01", "ACCESS", "tx_power_dbm")).set_value(35.0).run()
    at.button(key="sim_reset").click().run()
    assert not at.exception
    assert sm.state.config_epoch == 1
    assert sm.active_alarms() == []
    # Widgets are re-created under the new epoch and show the default again.
    assert at.slider(key=key("MSA-01", "ACCESS", "tx_power_dbm", epoch=1)).value == 43.0


def test_clock_controls():
    at = fresh_app()
    sm = manager(at)
    at.sidebar.toggle(key="sim_running").set_value(False).run()
    assert not at.exception and sm.state.running is False
    at.sidebar.selectbox(key="sim_speed").set_value(300).run()
    assert not at.exception and sm.state.time_scale == 300
    assert "paused" in page_text(at)


def test_sandbox_stays_consistent_across_many_interactions():
    """Smoke test: a scripted lesson, ending with a clean network."""
    at = fresh_app()
    sm = manager(at)
    pick_site(at, "MSA-02")
    at.toggle(key=key("MSA-02", "fault", "WATER_INGRESS")).set_value(True).run()
    at.slider(key=key("MSA-02", "ACCESS", "feeder_length_m")).set_value(60.0).run()
    at.button(key=key("MSA-02", "action", "REPLACE_JUMPER")).click().run()
    sm.tick(timedelta(minutes=61).total_seconds())
    at.run()
    assert not at.exception
    assert sm.active_alarms("MSA-02") == []
    cleared = [a for a in sm.state.alarms if a.site_id == "MSA-02"]
    assert cleared and all(a.cleared_at is not None for a in cleared)
    assert FieldAction.REPLACE_JUMPER in {w.action for w in sm.state.work_orders}


def test_widgets_follow_changes_made_outside_them():
    """A completed field job must flip its toggle and reset its slider on screen."""
    at = fresh_app()
    sm = manager(at)
    pick_site(at, "MSA-01")
    at.radio(key="d1_path").set_value(PathKind.BACKHAUL.value).run()

    offset = key("MSA-01", "BACKHAUL", "pointing_offset_deg")
    at.slider(key=offset).set_value(3.0).run()
    at.toggle(key=key("MSA-01", "fault", "MW_MISALIGNMENT")).set_value(True).run()
    assert at.slider(key=offset).value == 3.0

    at.button(key=key("MSA-01", "action", "REALIGN_DISH")).click().run()
    sm.tick(121 * 60)   # the technician finishes while nobody touches the page
    at.run()
    assert not at.exception
    assert at.toggle(key=key("MSA-01", "fault", "MW_MISALIGNMENT")).value is False
    assert at.slider(key=offset).value == 0.0


def test_a_refresh_does_not_overwrite_a_pending_slider_move():
    """Re-running the page (the live timer) must not push the old value back into a
    slider the user has just moved but whose callback has not been applied yet."""
    at = fresh_app()
    sm = manager(at)
    power = key("MSA-01", "ACCESS", "tx_power_dbm")
    at.slider(key=power).set_value(40.0).run()
    assert sm.site("MSA-01").access.tx_power_dbm == 40.0
    for _ in range(3):          # simulated timer refreshes with nothing changed
        at.run()
        assert not at.exception
        assert at.slider(key=power).value == 40.0
