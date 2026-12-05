"""Times as ``list`` shows them: relative activity and local completion dates."""

from datetime import datetime, tzinfo

_MINUTE = 60
_HOUR = 60 * _MINUTE
_DAY = 24 * _HOUR


def relative(now: datetime, then: datetime) -> str:
    """``just now`` under a minute (and for a time in the future), then minutes, hours, days."""
    seconds = int((now - then).total_seconds())
    if seconds < _MINUTE:
        return "just now"
    if seconds < _HOUR:
        return f"{seconds // _MINUTE}m ago"
    if seconds < _DAY:
        return f"{seconds // _HOUR}h ago"
    return f"{seconds // _DAY}d ago"


def local_date(then: datetime, zone: tzinfo | None = None) -> str:
    """``D/M/YYYY`` without leading zeros, in ``zone`` or the local timezone."""
    local = then.astimezone(zone)
    return f"{local.day}/{local.month}/{local.year}"
