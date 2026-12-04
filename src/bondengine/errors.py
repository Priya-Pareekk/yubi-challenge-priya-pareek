"""Typed exceptions. Invalid input always raises one of these; it never yields a number.

Every class also subclasses ``ValueError`` so generic callers that catch
``ValueError`` still see bad input as bad input.
"""


class BondEngineError(Exception):
    """Base class for every error raised deliberately by bondengine."""


class ConventionError(BondEngineError, ValueError):
    """Unknown/ambiguous convention name, or inputs a convention cannot accept."""


class CalendarError(BondEngineError, ValueError):
    """Invalid holiday calendar definition."""


class ScheduleError(BondEngineError, ValueError):
    """Coupon schedule cannot be generated from the given term-sheet dates."""


class InstrumentError(BondEngineError, ValueError):
    """Invalid instrument / term-sheet field."""


class SettlementError(BondEngineError, ValueError):
    """Settlement date outside the bond's life (before issue, or on/after maturity)."""


class PricingError(BondEngineError, ValueError):
    """Yield or price outside the domain on which pricing is defined."""


class ConvergenceError(BondEngineError, ArithmeticError):
    """The yield solver did not converge within its iteration bounds."""
