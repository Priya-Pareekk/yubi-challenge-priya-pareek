"""Bad market data is rejected loudly with a typed error."""

from datetime import date

import pytest

from bondengine.errors import (
    DuplicateIdError,
    InvalidValueError,
    MarketDataError,
    MissingDataError,
    StaleQuoteError,
)
from bondengine.marketdata import load_bonds, load_market_data, load_quotes

AS_OF = date(2026, 3, 3)
BOND_HEADER = "bond_id,face,coupon_rate,frequency,issue_date,maturity_date,day_count"
BOND = {
    "bond_id": "A", "face": "100", "coupon_rate": "0.06", "frequency": "2",
    "issue_date": "2024-01-15", "maturity_date": "2034-01-15", "day_count": "30/360 US",
}
QUOTE_HEADER = "bond_id,quote_date,clean_price"
QUOTE = {"bond_id": "A", "quote_date": "2026-03-02", "clean_price": "101.25"}


def write(tmp_path, name, header, *rows):
    path = tmp_path / name
    path.write_text("\n".join([header, *rows]) + "\n", encoding="utf-8")
    return path


def bonds_file(tmp_path, **changes):
    return write(tmp_path, "b.csv", BOND_HEADER, ",".join({**BOND, **changes}.values()))


def quotes_file(tmp_path, **changes):
    return write(tmp_path, "q.csv", QUOTE_HEADER, ",".join({**QUOTE, **changes}.values()))


def test_valid_files_load(tmp_path):
    [(bond_id, bond, quote)] = load_market_data(bonds_file(tmp_path), quotes_file(tmp_path), AS_OF)
    assert (bond_id, bond.frequency, quote.clean_price) == ("A", 2, 101.25)


def test_optional_columns(tmp_path):
    path = write(
        tmp_path, "b.csv", BOND_HEADER + ",eom,business_day_convention,stub",
        ",".join(BOND.values()) + ",true,Modified Following,long",
    )
    bond = load_bonds(path)["A"]
    assert (bond.eom, bond.stub.value, bond.business_day_convention.value.upper()) == (
        True, "Long", "MODIFIED FOLLOWING",
    )


@pytest.mark.parametrize("column", list(BOND))
def test_missing_bond_value(tmp_path, column):
    with pytest.raises(MissingDataError, match=column):
        load_bonds(bonds_file(tmp_path, **{column: ""}))


@pytest.mark.parametrize("column", list(QUOTE))
def test_missing_quote_value(tmp_path, column):
    with pytest.raises(MissingDataError, match=column):
        load_quotes(quotes_file(tmp_path, **{column: "  "}), AS_OF)


@pytest.mark.parametrize(
    "column, value",
    [
        ("face", "-100"), ("face", "0"), ("face", "abc"), ("coupon_rate", "-0.01"),
        ("coupon_rate", "nan"), ("coupon_rate", "6%"), ("frequency", "3"), ("frequency", "2.5"),
        ("issue_date", "15/01/2024"), ("maturity_date", "2034-02-30"),
        ("maturity_date", "2020-01-15"), ("day_count", "30/360"),
    ],
)
def test_invalid_bond_value(tmp_path, column, value):
    with pytest.raises(InvalidValueError):
        load_bonds(bonds_file(tmp_path, **{column: value}))


@pytest.mark.parametrize("value", ["-1", "0", "abc", "inf", "nan"])
def test_invalid_price(tmp_path, value):
    with pytest.raises(InvalidValueError):
        load_quotes(quotes_file(tmp_path, clean_price=value), AS_OF)


def test_stale_quote_boundary(tmp_path):
    assert load_quotes(quotes_file(tmp_path, quote_date="2026-02-28"), AS_OF, max_age_days=3)
    with pytest.raises(StaleQuoteError):
        load_quotes(quotes_file(tmp_path, quote_date="2026-02-27"), AS_OF, max_age_days=3)


def test_future_quote_rejected(tmp_path):
    with pytest.raises(InvalidValueError):
        load_quotes(quotes_file(tmp_path, quote_date="2026-03-04"), AS_OF)


def test_duplicate_ids(tmp_path):
    row = ",".join(BOND.values())
    with pytest.raises(DuplicateIdError):
        load_bonds(write(tmp_path, "b.csv", BOND_HEADER, row, row))
    row = ",".join(QUOTE.values())
    with pytest.raises(DuplicateIdError):
        load_quotes(write(tmp_path, "q.csv", QUOTE_HEADER, row, row), AS_OF)


def test_unmatched_ids(tmp_path):
    with pytest.raises(MissingDataError):
        load_market_data(bonds_file(tmp_path), quotes_file(tmp_path, bond_id="B"), AS_OF)


@pytest.mark.parametrize(
    "content",
    ["", "bond_id,quote_date\nA,2026-03-02\n", QUOTE_HEADER + "\n"],
    ids=["empty", "no-column", "no-rows"],
)
def test_structurally_missing(tmp_path, content):
    path = tmp_path / "q.csv"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(MissingDataError):
        load_quotes(path, AS_OF)


@pytest.mark.parametrize("row", ["A,2026-03-02", "A,2026-03-02,101,extra"])
def test_ragged_row(tmp_path, row):
    with pytest.raises(InvalidValueError):
        load_quotes(write(tmp_path, "q.csv", QUOTE_HEADER, row), AS_OF)


def test_missing_file_is_typed(tmp_path):
    with pytest.raises(MarketDataError):
        load_bonds(tmp_path / "nope.csv")
