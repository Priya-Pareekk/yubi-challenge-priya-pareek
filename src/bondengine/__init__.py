"""bondengine: deterministic fixed-rate bond pricing engine.

Conventions used across the package:
- Dates are ``datetime.date``; never floats or timestamps.
- Year fractions are plain ``float`` in years.
- Rates and yields are decimals (0.05 == 5%) unless a docstring says otherwise.
- Prices are percent of par (100.0 == par) unless a docstring says otherwise.
"""

from bondengine.calendar import BusinessDayConvention, HolidayCalendar, WEEKENDS_ONLY
from bondengine.cashflows import CashFlow, FlowType, accrued_interest, cash_flows, timed_flows
from bondengine.daycount import DayCount, day_count, year_fraction
from bondengine.errors import (
    BondEngineError,
    CalendarError,
    ConvergenceError,
    ConventionError,
    InstrumentError,
    PricingError,
    ScheduleError,
    SettlementError,
)
from bondengine.instrument import FixedRateBond
from bondengine.pricing import clean_price, dirty_price, yield_from_price
from bondengine.risk import RiskMeasures, risk_measures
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
    "CashFlow",
    "ConvergenceError",
    "ConventionError",
    "FixedRateBond",
    "FlowType",
    "InstrumentError",
    "PricingError",
    "RiskMeasures",
    "SettlementError",
    "accrued_interest",
    "cash_flows",
    "clean_price",
    "dirty_price",
    "risk_measures",
    "timed_flows",
    "yield_from_price",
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
