"""Instrument definitions: frozen dataclasses, validated on construction."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, datetime

from bondengine.calendar import WEEKENDS_ONLY, BusinessDayConvention, HolidayCalendar
from bondengine.daycount import DayCount
from bondengine.errors import InstrumentError
from bondengine.schedule import VALID_FREQUENCIES, Schedule, StubType, generate_schedule


def _finite_number(name: str, value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise InstrumentError(f"{name} must be a finite number, got {value!r}")
    return float(value)


@dataclass(frozen=True, slots=True)
class FixedRateBond:
    """Option-free fixed-rate bullet bond redeeming at 100% of face.

    Units: ``face`` is a currency amount (> 0); ``coupon_rate`` is an annual
    decimal rate (0.05 == 5%, >= 0, zero for a zero-coupon bond);
    ``frequency`` is coupons per year (1, 2, 4 or 12) and also the yield
    compounding frequency. The schedule rolls backward from ``maturity``.

    Raises ``InstrumentError`` on an invalid field and ``ScheduleError`` if no
    valid coupon schedule exists.
    """

    face: float
    coupon_rate: float
    frequency: int
    issue: date
    maturity: date
    day_count: DayCount
    calendar: HolidayCalendar = WEEKENDS_ONLY
    eom: bool = False
    business_day_convention: BusinessDayConvention = BusinessDayConvention.FOLLOWING
    stub: StubType = StubType.SHORT
    # Per-instance caches of values derived from the (immutable) terms above.
    _schedule: Schedule = field(init=False, repr=False, compare=False)
    flow_cache: tuple | None = field(init=False, repr=False, compare=False)
    """Settlement-independent cash-flow table, filled on first use by ``cashflows``."""

    def __post_init__(self) -> None:
        face = _finite_number("face", self.face)
        if face <= 0:
            raise InstrumentError(f"face must be positive, got {self.face!r}")
        rate = _finite_number("coupon_rate", self.coupon_rate)
        if rate < 0:
            raise InstrumentError(f"coupon_rate must be non-negative, got {self.coupon_rate!r}")
        if type(self.frequency) is not int or self.frequency not in VALID_FREQUENCIES:
            raise InstrumentError(
                f"frequency must be one of {sorted(VALID_FREQUENCIES)}, got {self.frequency!r}"
            )
        for name in ("issue", "maturity"):
            value = getattr(self, name)
            if not isinstance(value, date) or isinstance(value, datetime):
                raise InstrumentError(f"{name} must be a datetime.date, got {value!r}")
        if self.maturity <= self.issue:
            raise InstrumentError(f"maturity {self.maturity} must be after issue {self.issue}")
        for name, kind in (
            ("day_count", DayCount),
            ("calendar", HolidayCalendar),
            ("business_day_convention", BusinessDayConvention),
            ("stub", StubType),
        ):
            if not isinstance(getattr(self, name), kind):
                raise InstrumentError(f"{name} must be a {kind.__name__}, got {getattr(self, name)!r}")
        if type(self.eom) is not bool:
            raise InstrumentError(f"eom must be a bool, got {self.eom!r}")
        object.__setattr__(self, "face", face)
        object.__setattr__(self, "coupon_rate", rate)
        object.__setattr__(self, "flow_cache", None)
        # Built here so that an invalid schedule fails at construction, not at pricing time.
        object.__setattr__(self, "_schedule", self._build_schedule())

    def schedule(self) -> Schedule:
        """Coupon schedule: unadjusted accrual dates, business-day adjusted payment dates.

        Generated once per instance.
        """
        return self._schedule

    def _build_schedule(self) -> Schedule:
        return generate_schedule(
            self.issue,
            self.maturity,
            self.frequency,
            calendar=self.calendar,
            convention=self.business_day_convention,
            stub=self.stub,
            eom=self.eom,
        )
