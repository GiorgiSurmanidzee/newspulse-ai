"""Time helpers. All timestamps are stored in UTC; Georgia is UTC+4 (no DST)."""

from datetime import UTC, date, datetime, timedelta, timezone

TBILISI = timezone(timedelta(hours=4), name="Asia/Tbilisi")


def utcnow() -> datetime:
    return datetime.now(UTC)


def to_utc(dt: datetime, assume: timezone = TBILISI) -> datetime:
    """Convert to UTC. Naive datetimes are assumed to be Tbilisi local time,
    because Georgian sites publish local times without an offset."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=assume)
    return dt.astimezone(UTC)


def tbilisi_today() -> date:
    return datetime.now(TBILISI).date()


def tbilisi_day_bounds_utc(day: date) -> tuple[datetime, datetime]:
    start = datetime(day.year, day.month, day.day, tzinfo=TBILISI)
    return start.astimezone(UTC), (start + timedelta(days=1)).astimezone(UTC)
