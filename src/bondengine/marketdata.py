"""Load and validate bond term sheets and price quotes from CSV.

Bad input is rejected loudly with a ``MarketDataError`` subclass naming the
file, line and column; no row is skipped or repaired.

Bonds CSV columns: ``bond_id, face, coupon_rate`` (annual decimal),
``frequency, issue_date, maturity_date`` (ISO ``YYYY-MM-DD``), ``day_count``;
optional ``eom`` (true/false), ``business_day_convention``, ``stub``.

Quotes CSV columns: ``bond_id, quote_date`` (ISO), ``clean_price`` (percent of par).
"""

from __future__ import annotations

import csv
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from types import MappingProxyType

from bondengine.calendar import BusinessDayConvention
from bondengine.daycount import DayCount
from bondengine.errors import (
    BondEngineError,
    DuplicateIdError,
    InvalidValueError,
    MissingDataError,
    StaleQuoteError,
)
from bondengine.instrument import FixedRateBond
from bondengine.schedule import StubType

DEFAULT_MAX_AGE_DAYS = 3
BOND_COLUMNS = ("bond_id", "face", "coupon_rate", "frequency", "issue_date", "maturity_date", "day_count")
OPTIONAL_BOND_COLUMNS = ("eom", "business_day_convention", "stub")
QUOTE_COLUMNS = ("bond_id", "quote_date", "clean_price")

_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


@dataclass(frozen=True, slots=True)
class Quote:
    """A validated quote. ``clean_price`` is percent of par."""

    bond_id: str
    quote_date: date
    clean_price: float


def _read_rows(path: Path, required: Sequence[str], optional: Sequence[str] = ()) -> list[tuple[str, dict[str, str]]]:
    """Rows as (location, stripped cells), after header and shape checks."""
    try:
        with open(path, newline="", encoding="utf-8-sig") as handle:
            reader = csv.reader(handle, strict=True)
            lines = [(reader.line_num, row) for row in reader]
    except FileNotFoundError:
        raise MissingDataError(f"file not found: {path}") from None
    except (UnicodeDecodeError, csv.Error) as exc:
        raise InvalidValueError(f"{path}: unreadable CSV: {exc}") from exc
    if not lines:
        raise MissingDataError(f"{path}: file is empty")
    header = [name.strip() for name in lines[0][1]]
    missing = [name for name in required if name not in header]
    if missing:
        raise MissingDataError(f"{path}: missing column(s) {missing}")
    if len(set(header)) != len(header):
        raise InvalidValueError(f"{path}: repeated column name in header")
    unknown = [name for name in header if name not in (*required, *optional)]
    if unknown:
        raise InvalidValueError(f"{path}: unknown column(s) {unknown}")
    rows = []
    for number, cells in lines[1:]:
        if not cells:
            continue
        where = f"{path} line {number}"
        if len(cells) != len(header):
            raise InvalidValueError(f"{where}: expected {len(header)} cells, got {len(cells)}")
        row = dict(zip(header, (c.strip() for c in cells)))
        for name in required:
            if not row[name]:
                raise MissingDataError(f"{where}: missing value for {name}")
        rows.append((where, row))
    if not rows:
        raise MissingDataError(f"{path}: no data rows")
    return rows


def _number(where: str, row: Mapping[str, str], name: str) -> float:
    try:
        value = float(row[name])
    except ValueError:
        raise InvalidValueError(f"{where}: {name} is not a number: {row[name]!r}") from None
    if not math.isfinite(value):
        raise InvalidValueError(f"{where}: {name} must be finite, got {row[name]!r}")
    if value < 0:
        raise InvalidValueError(f"{where}: {name} must not be negative, got {row[name]!r}")
    return value


def _date(where: str, row: Mapping[str, str], name: str) -> date:
    text = row[name]
    if _ISO_DATE.fullmatch(text):
        try:
            return date.fromisoformat(text)
        except ValueError:
            pass
    raise InvalidValueError(f"{where}: {name} is not a YYYY-MM-DD date: {text!r}")


def _choice(where: str, name: str, text: str, choices: Mapping[str, object]):
    try:
        return choices[text.upper()]
    except KeyError:
        raise InvalidValueError(f"{where}: {name} must be one of {sorted(choices)}, got {text!r}") from None


def load_bonds(path: str | Path) -> Mapping[str, FixedRateBond]:
    """Read-only mapping of bond ID -> validated bond, in file order."""
    bonds: dict[str, FixedRateBond] = {}
    for where, row in _read_rows(Path(path), BOND_COLUMNS, OPTIONAL_BOND_COLUMNS):
        bond_id = row["bond_id"]
        if bond_id in bonds:
            raise DuplicateIdError(f"{where}: duplicate bond_id {bond_id!r}")
        frequency = _number(where, row, "frequency")
        if not frequency.is_integer():
            raise InvalidValueError(f"{where}: frequency must be an integer, got {row['frequency']!r}")
        extra: dict[str, object] = {}
        if row.get("eom"):
            extra["eom"] = _choice(where, "eom", row["eom"], {"TRUE": True, "FALSE": False})
        if row.get("business_day_convention"):
            extra["business_day_convention"] = _choice(
                where, "business_day_convention", row["business_day_convention"],
                {c.value.upper(): c for c in BusinessDayConvention},
            )
        if row.get("stub"):
            extra["stub"] = _choice(where, "stub", row["stub"], {s.value.upper(): s for s in StubType})
        face = _number(where, row, "face")
        rate = _number(where, row, "coupon_rate")
        issue = _date(where, row, "issue_date")
        maturity = _date(where, row, "maturity_date")
        try:
            bonds[bond_id] = FixedRateBond(
                face=face, coupon_rate=rate, frequency=int(frequency), issue=issue,
                maturity=maturity, day_count=DayCount.parse(row["day_count"]), **extra,
            )
        except BondEngineError as exc:
            raise InvalidValueError(f"{where}: invalid term sheet for {bond_id!r}: {exc}") from exc
    return MappingProxyType(bonds)


def load_quotes(
    path: str | Path, as_of: date, max_age_days: int = DEFAULT_MAX_AGE_DAYS
) -> Mapping[str, Quote]:
    """Read-only mapping of bond ID -> validated quote.

    A quote older than ``max_age_days`` calendar days before ``as_of`` raises
    ``StaleQuoteError``; a quote dated after ``as_of`` is invalid. Prices must
    be strictly positive percent of par.
    """
    if type(max_age_days) is not int or max_age_days < 0:
        raise InvalidValueError(f"max_age_days must be a non-negative integer, got {max_age_days!r}")
    quotes: dict[str, Quote] = {}
    for where, row in _read_rows(Path(path), QUOTE_COLUMNS):
        bond_id = row["bond_id"]
        if bond_id in quotes:
            raise DuplicateIdError(f"{where}: duplicate quote for bond_id {bond_id!r}")
        quoted = _date(where, row, "quote_date")
        price = _number(where, row, "clean_price")
        if price == 0:
            raise InvalidValueError(f"{where}: clean_price must be positive")
        age = (as_of - quoted).days
        if age < 0:
            raise InvalidValueError(f"{where}: quote_date {quoted} is after as-of date {as_of}")
        if age > max_age_days:
            raise StaleQuoteError(f"{where}: quote is {age} days old (limit {max_age_days})")
        quotes[bond_id] = Quote(bond_id, quoted, price)
    return MappingProxyType(quotes)


def load_market_data(
    bonds_path: str | Path,
    quotes_path: str | Path,
    as_of: date,
    max_age_days: int = DEFAULT_MAX_AGE_DAYS,
) -> tuple[tuple[str, FixedRateBond, Quote], ...]:
    """(bond_id, bond, quote) triples sorted by ID; every bond and quote must match."""
    bonds = load_bonds(bonds_path)
    quotes = load_quotes(quotes_path, as_of, max_age_days)
    unquoted = sorted(bonds.keys() - quotes.keys())
    if unquoted:
        raise MissingDataError(f"no quote for bond(s) {unquoted}")
    unknown = sorted(quotes.keys() - bonds.keys())
    if unknown:
        raise MissingDataError(f"quote(s) without a term sheet: {unknown}")
    return tuple((i, bonds[i], quotes[i]) for i in sorted(bonds))
