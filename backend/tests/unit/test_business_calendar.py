from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

import pytest

from fortunex.shared_kernel.domain.business_calendar import BusinessCalendar, CalendarConfigurationError

DHAKA = ZoneInfo("Asia/Dhaka")


def dhaka(holidays=()):
    # Dhaka liaison office: Friday–Saturday weekend, day ends 18:00.
    return BusinessCalendar.build(time_zone="Asia/Dhaka", weekend=[5, 6], holidays=holidays)


def at(y, m, d, hh, mm=0):
    return datetime(y, m, d, hh, mm, tzinfo=DHAKA)


def test_weekend_and_holidays_are_not_business_days():
    cal = dhaka(holidays=[date(2026, 12, 16)])  # Victory Day
    assert not cal.is_business_day(date(2026, 12, 11))  # Friday
    assert not cal.is_business_day(date(2026, 12, 12))  # Saturday
    assert not cal.is_business_day(date(2026, 12, 16))
    assert cal.is_business_day(date(2026, 12, 13))  # Sunday is a working day in Dhaka


def test_same_day_rule_is_due_at_day_end():
    cal = dhaka()
    assert cal.deadline(at(2026, 12, 10, 10), 0) == at(2026, 12, 10, 18)  # Thursday morning


def test_submission_after_day_end_counts_from_next_business_day():
    cal = dhaka()
    # Thursday 19:00 → next working day is Sunday (Fri–Sat weekend).
    assert cal.deadline(at(2026, 12, 10, 19), 0) == at(2026, 12, 13, 18)


def test_submission_on_weekend_counts_from_next_business_day():
    cal = dhaka()
    assert cal.deadline(at(2026, 12, 11, 9), 0) == at(2026, 12, 13, 18)


def test_business_days_skip_weekend_and_holidays():
    cal = dhaka(holidays=[date(2026, 12, 16)])
    # Tuesday 15 Dec + 1 business day skips Wednesday 16 (holiday) → Thursday 17.
    assert cal.deadline(at(2026, 12, 15, 9), 1) == at(2026, 12, 17, 18)
    # Thursday + 1 → Sunday.
    assert cal.deadline(at(2026, 12, 10, 9), 1) == at(2026, 12, 13, 18)


def test_escalation_is_end_of_next_business_day_after_deadline():
    cal = dhaka()
    due = at(2026, 12, 10, 18)  # Thursday
    assert cal.deadline_after(due, 1) == at(2026, 12, 13, 18)
    assert cal.deadline_after(due, 0) == due


def test_deadline_accepts_any_time_zone_input():
    cal = dhaka()
    utc_moment = datetime(2026, 12, 10, 4, 0, tzinfo=UTC)  # 10:00 in Dhaka
    assert cal.deadline(utc_moment, 0) == at(2026, 12, 10, 18)


def test_default_weekend_is_saturday_sunday():
    cal = BusinessCalendar.build(time_zone="Asia/Hong_Kong")
    assert not cal.is_business_day(date(2026, 12, 12))  # Saturday
    assert cal.is_business_day(date(2026, 12, 11))  # Friday


def test_custom_day_end():
    cal = BusinessCalendar.build(time_zone="Asia/Dhaka", weekend=[5, 6], day_end=time(17, 30))
    assert cal.deadline(at(2026, 12, 10, 17, 45), 0) == at(2026, 12, 13, 17, 30)


@pytest.mark.parametrize("weekend", [[0], [8], [1, 2, 3, 4, 5, 6, 7]])
def test_invalid_weekends_are_rejected(weekend):
    with pytest.raises(CalendarConfigurationError):
        BusinessCalendar.build(time_zone="UTC", weekend=weekend)


def test_naive_moment_is_rejected():
    naive = datetime(2026, 12, 10, 10)  # noqa: DTZ001 — deliberately naive
    with pytest.raises(ValueError, match="timezone-aware"):
        dhaka().deadline(naive, 0)


def test_calendar_without_business_days_in_a_year_fails_fast():
    year = [date(2027, 1, 1).fromordinal(date(2027, 1, 1).toordinal() + i) for i in range(400)]
    cal = BusinessCalendar.build(time_zone="UTC", holidays=year)
    with pytest.raises(CalendarConfigurationError):
        cal.next_business_day(date(2027, 1, 1))
