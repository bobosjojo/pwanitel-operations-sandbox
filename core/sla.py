"""SLA timers for Central NOC response and incident resolution."""
from __future__ import annotations

from datetime import datetime, timedelta

from .models import Severity

RESPONSE_SLA: dict[Severity, timedelta] = {
    Severity.CRITICAL: timedelta(minutes=15),
    Severity.MAJOR: timedelta(minutes=30),
    Severity.MINOR: timedelta(hours=2),
}
RESOLUTION_SLA: dict[Severity, timedelta] = {
    Severity.CRITICAL: timedelta(hours=2),
    Severity.MAJOR: timedelta(hours=4),
    Severity.MINOR: timedelta(hours=8),
}


def response_deadline(created_at: datetime, severity: Severity) -> datetime:
    return created_at + RESPONSE_SLA[severity]


def resolve_deadline(created_at: datetime, severity: Severity) -> datetime:
    return created_at + RESOLUTION_SLA[severity]
