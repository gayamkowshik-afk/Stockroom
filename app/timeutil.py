"""Time helpers."""

from datetime import UTC, datetime


def as_utc(value: datetime) -> datetime:
    """Return ``value`` as a timezone-aware UTC datetime.

    Everything is stored in UTC, but databases hand it back differently: SQLite returns naive
    datetimes (already UTC, the zone is just missing), while PostgreSQL returns aware ones in
    the session's time zone. Both are normalised here so the API always reports UTC.
    """
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)
