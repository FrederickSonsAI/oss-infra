"""End-to-end tests for business_days.core.BusinessDays facade."""

from business_days import BusinessDays


def test_add_days_skips_weekend():
    # Fri -> Mon (skip weekend)
    assert BusinessDays([]).add_days('2024-01-05', 1) == '2024-01-08'


def test_add_days_skips_holiday():
    # Mon is holiday -> Tue
    assert BusinessDays(['2024-01-08']).add_days('2024-01-05', 1) == '2024-01-09'


def test_count_between_excludes_weekend():
    # Mon-Fri, excludes weekend
    assert BusinessDays([]).count_between('2024-01-01', '2024-01-08') == 5


def test_count_between_excludes_holiday():
    # Wed holiday excluded
    assert BusinessDays(['2024-01-03']).count_between('2024-01-01', '2024-01-05') == 3


def test_is_business_day_false_for_saturday():
    # Saturday
    assert BusinessDays([]).is_business_day('2024-01-06') is False


def test_is_business_day_false_for_holiday():
    # Holiday
    assert BusinessDays(['2024-01-01']).is_business_day('2024-01-01') is False


def test_add_days_negative_goes_backward():
    # Negative n goes backward
    assert BusinessDays([]).add_days('2024-01-05', -1) == '2024-01-04'


def test_count_between_empty_interval():
    # Empty interval
    assert BusinessDays([]).count_between('2024-01-05', '2024-01-05') == 0
