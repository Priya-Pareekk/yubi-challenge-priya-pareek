"""bondengine: deterministic fixed-rate bond pricing engine.

Conventions used across the package:
- Dates are ``datetime.date``; never floats or timestamps.
- Year fractions are plain ``float`` in years.
- Rates and yields are decimals (0.05 == 5%) unless a docstring says otherwise.
- Prices are percent of par (100.0 == par) unless a docstring says otherwise.
"""

from bondengine.calendar import BusinessDayConvention, HolidayCalendar, WEEKENDS_ONLY
from bondengine.daycount import DayCount, day_count, year_fraction
from bondengine.errors import (
    BondEngineError,
    CalendarError,
    ConventionError,
    ScheduleError,
)
from bondengine.schedule import (
    DateGenerationRule,
    Period,
    Schedule,
    StubType,
    VALID_FREQUENCIES,
    generate_schedule,
)

__all__ = [
    "BondEngineError",
    "BusinessDayConvention",
    "CalendarError",
    "ConventionError",
    "DateGenerationRule",
    "DayCount",
    "HolidayCalendar",
    "Period",
    "Schedule",
    "ScheduleError",
    "StubType",
    "VALID_FREQUENCIES",
    "WEEKENDS_ONLY",
    "day_count",
    "generate_schedule",
    "year_fraction",
]

__version__ = "0.1.0"
