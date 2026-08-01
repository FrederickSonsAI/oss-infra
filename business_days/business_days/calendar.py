"""Holiday calendar management."""

from __future__ import annotations

import datetime
from business_days.date_utils import parse_iso_date


class HolidayCalendar:
    """Immutable set of holiday dates parsed from ISO strings. Provides O(1) membership test."""

    def __init__(self, holidays: list[str] | None = None) -> None:
        """Initialize with optional list of ISO date strings (YYYY-MM-DD)."""
        if holidays is None:
            self._holidays: frozenset[datetime.date] = frozenset()
        else:
            self._holidays = frozenset(parse_iso_date(h) for h in holidays)

    def contains(self, d: datetime.date) -> bool:
        """Return True if the given date is a holiday."""
        return d in self._holidays

    @property
    def holidays(self) -> frozenset[datetime.date]:
        """Return the immutable set of holiday dates."""
        return self._holidays
