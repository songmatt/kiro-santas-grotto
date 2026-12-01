"""Shared timestamp formatting: UTC ISO 8601 with a Z suffix."""
from datetime import datetime, timezone


def iso_utc(moment: datetime) -> str:
    """Format as UTC with a Z suffix. A naive datetime is treated as UTC."""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
