import datetime


def parse_iso_date(iso: str) -> datetime.date:
    """Parse YYYY-MM-DD string to date. Raises ValueError on invalid format."""
    try:
        return datetime.date.fromisoformat(iso)
    except ValueError as e:
        raise ValueError(f"Invalid ISO date format: {iso!r}") from e


def format_iso_date(d: datetime.date) -> str:
    """Format date as YYYY-MM-DD string."""
    return d.isoformat()


def is_weekend(d: datetime.date) -> bool:
    """True if date is Saturday or Sunday."""
    return d.weekday() >= 5  # 5 = Saturday, 6 = Sunday


def add_business_days(
    start: datetime.date, n: int, holidays: frozenset[datetime.date]
) -> datetime.date:
    """Add n business days to start (n can be negative). Skips weekends and holidays. Deterministic, no side effects."""
    if n == 0:
        return start

    current = start
    step = 1 if n > 0 else -1
    remaining = abs(n)

    while remaining > 0:
        current += datetime.timedelta(days=step)
        if not is_weekend(current) and current not in holidays:
            remaining -= 1

    return current


def count_business_days(
    start: datetime.date, end: datetime.date, holidays: frozenset[datetime.date]
) -> int:
    """Count business days in [start, end) half-open interval. Excludes weekends and holidays. Returns 0 if start >= end."""
    if start >= end:
        return 0

    count = 0
    current = start
    while current < end:
        if not is_weekend(current) and current not in holidays:
            count += 1
        current += datetime.timedelta(days=1)

    return count
