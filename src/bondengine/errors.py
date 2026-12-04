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
