"""Build timestamps that honour SOURCE_DATE_EPOCH."""

from __future__ import annotations

import os
from datetime import datetime, timezone

# ZIP local headers cannot represent dates before 1980.
_ZIP_EPOCH = datetime(1980, 1, 1, tzinfo=timezone.utc)


def source_datetime() -> datetime:
    """UTC time for this build.

    When ``SOURCE_DATE_EPOCH`` is set, every caller sees that instant.
    Otherwise the clock is read once per call and truncated to seconds.
    """

    raw = os.environ.get("SOURCE_DATE_EPOCH", "").strip()
    if not raw:
        return datetime.now(timezone.utc).replace(microsecond=0)
    try:
        seconds = int(raw)
    except ValueError as exc:
        raise ValueError(
            f"SOURCE_DATE_EPOCH must be an integer number of seconds, not {raw!r}."
        ) from exc
    return datetime.fromtimestamp(seconds, timezone.utc).replace(microsecond=0)


def source_stamp() -> str:
    """W3C / EPUB timestamp, ``YYYY-MM-DDThh:mm:ssZ``."""

    return source_datetime().strftime("%Y-%m-%dT%H:%M:%SZ")


def zip_date_time(moment: datetime | None = None) -> tuple[int, int, int, int, int, int]:
    """ZIP date tuple for `moment`, clamped to the 1980 ZIP epoch."""

    when = moment or source_datetime()
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    if when < _ZIP_EPOCH:
        when = _ZIP_EPOCH
    return (when.year, when.month, when.day, when.hour, when.minute, when.second)
