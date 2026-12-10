"""Business-day arithmetic for SOP deadlines (Day 1 / Day 2 rules, escalation "next day").

Framework-free and deterministic: the caller supplies the weekend, the holidays and the time
zone of the location whose working days count (database design §7.3, core.business_holiday).

Definitions
-----------
* A *business day* is a date that is neither a weekly off-day nor a holiday.
* A business day *ends* at ``day_end`` local time (default 18:00).
* The *effective business day* of a moment is its own date if that date is a business day and
  the moment is before the day end; otherwise the next business day. Work submitted on Friday
  evening in Dhaka therefore counts from Sunday.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

#: Upper bound on the days scanned when looking for business days. A calendar that has no
#: working day within a year is a configuration error, never a reason to loop forever.
MAX_SCAN_DAYS = 366

DEFAULT_WEEKEND: frozenset[int] = frozenset({6, 7})  # ISO weekdays: Saturday, Sunday
DEFAULT_DAY_END = time(18, 0)


class CalendarConfigurationError(ValueError):
    """The calendar cannot produce a business day (e.g. every weekday marked as weekend)."""


@dataclass(frozen=True, slots=True)
class BusinessCalendar:
    time_zone: ZoneInfo
    weekend: frozenset[int] = DEFAULT_WEEKEND
    holidays: frozenset[date] = field(default_factory=frozenset)
    day_end: time = DEFAULT_DAY_END

    def __post_init__(self) -> None:
        invalid = [d for d in self.weekend if not 1 <= d <= 7]
        if invalid:
            raise CalendarConfigurationError(f"Weekend days must be ISO weekdays 1–7, got {invalid}.")
        if len(self.weekend) >= 7:
            raise CalendarConfigurationError("A calendar needs at least one working weekday.")
        if self.day_end.tzinfo is not None:
            raise CalendarConfigurationError("day_end must be a naive local time.")

    @classmethod
    def build(
        cls,
        *,
        time_zone: str,
        weekend: Iterable[int] | None = None,
        holidays: Iterable[date] = (),
        day_end: time = DEFAULT_DAY_END,
    ) -> BusinessCalendar:
        return cls(
            time_zone=ZoneInfo(time_zone),
            weekend=frozenset(weekend) if weekend else DEFAULT_WEEKEND,
            holidays=frozenset(holidays),
            day_end=day_end,
        )

    # --- queries ----------------------------------------------------------------------------------
    def is_business_day(self, day: date) -> bool:
        return day.isoweekday() not in self.weekend and day not in self.holidays

    def next_business_day(self, day: date, *, include_self: bool = False) -> date:
        candidate = day if include_self else day + timedelta(days=1)
        for _ in range(MAX_SCAN_DAYS):
            if self.is_business_day(candidate):
                return candidate
            candidate += timedelta(days=1)
        raise CalendarConfigurationError(f"No business day within {MAX_SCAN_DAYS} days of {day}.")

    def add_business_days(self, day: date, days: int) -> date:
        """The business day ``days`` working days after ``day`` (``day`` must be a business day)."""
        if days < 0:
            raise ValueError("days must be zero or positive")
        if not self.is_business_day(day):
            raise ValueError(f"{day} is not a business day")
        result = day
        for _ in range(days):
            result = self.next_business_day(result)
        return result

    def effective_business_day(self, moment: datetime) -> date:
        if moment.tzinfo is None:
            raise ValueError("moment must be timezone-aware")
        local = moment.astimezone(self.time_zone)
        today = local.date()
        if self.is_business_day(today) and local.time() < self.day_end:
            return today
        return self.next_business_day(today)

    def end_of(self, day: date) -> datetime:
        """The aware moment the given day closes, in the calendar's time zone."""
        return datetime.combine(day, self.day_end, tzinfo=self.time_zone)

    def deadline(self, start: datetime, business_days: int) -> datetime:
        """End of the business day that is ``business_days`` after the effective day of ``start``.

        ``business_days = 0`` is the SOP "same day" rule: due at the end of the day of entry.
        """
        return self.end_of(self.add_business_days(self.effective_business_day(start), business_days))

    def deadline_after(self, deadline: datetime, business_days: int) -> datetime:
        """End of the business day that is ``business_days`` after the day of an earlier deadline."""
        day = deadline.astimezone(self.time_zone).date()
        if not self.is_business_day(day):
            day = self.next_business_day(day)
        return self.end_of(self.add_business_days(day, business_days))
