"""Guided scenario missions (Phase 5).

Planned: "The 2:00 AM Likoni Power Outage", "Coastal Rain Fade and VSWR Spike" and
"Planned Upgrade False Alarm". Each scenario will be a function that configures a
StateManager (fault timing, maintenance windows, start time) and defines its own
scoring hooks, so a lesson is a few dozen lines of data rather than new UI code.
"""
