"""Main BusinessDays facade class with public API."""

from business_days.calendar import HolidayCalendar
from business_days.date_utils import (
    parse_iso_date,
    format_iso_date,
    is_weekend,
    add_business_days,
    count_business_days,
)


class BusinessDays:
    """Business-day calculator. holidays: list of ISO date strings (YYYY-MM-DD).
    All methods accept/return ISO date strings. Weekends (Sat/Sun) and provided holidays are skipped.
    """

    def __init__(self, holidays: list[str] | None = None) -> None:
        """Initialize with optional list of holiday ISO date strings."""
        self._calendar = HolidayCalendar(holidays)

    def add_days(self, start_iso: str, n: int) -> str:
        """Add n business days to start_iso (n can be negative). Returns ISO date string."""
        start_date = parse_iso_date(start_iso)
        result_date = add_business_days(start_date, n, self._calendar.holidays)
        return format_iso_date(result_date)

    def count_between(self, start_iso: str, end_iso: str) -> int:
        """Count business days in [start_iso, end_iso) half-open interval.
        Excludes weekends and holidays. Returns 0 if start >= end.
        """
        start_date = parse_iso_date(start_iso)
        end_date = parse_iso_date(end_iso)
        return count_business_days(start_date, end_date, self._calendar.holidays)

    def is_business_day(self, iso: str) -> bool:
        """Return True if iso date is a business day (not weekend, not holiday)."""
        date = parse_iso_date(iso)
        if is_weekend(date):
            return False
        if self._calendar.contains(date):
            return False
        return True
