"""HTTP layer for the web UI. All numbers come from the pricing core; none are computed here
except the independent cross-checks served by ``/invariants``.

Rates and yields in request and response bodies are annual decimals (0.05 == 5%);
prices, accrued interest and DV01 are percent of par unless a field says ``amount``.
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import hashlib
import io
import json
import math
import os
import tempfile
from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, File, Form, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from bondengine.batch import analyse_quotes
from bondengine.calendar import BusinessDayConvention, HolidayCalendar
from bondengine.cashflows import accrued_interest, cash_flows, timed_flows
from bondengine.cli import run_price
from bondengine.daycount import DayCount, year_fraction
from bondengine.errors import BondEngineError, InvalidValueError, PricingError
from bondengine.instrument import FixedRateBond
from bondengine.marketdata import DEFAULT_MAX_AGE_DAYS
from bondengine.pricing import clean_price, dirty_price, present_values, yield_from_price
from bondengine.risk import risk_measures
from bondengine.schedule import StubType

WEB = Path(__file__).resolve().parent / "web"
SAMPLE_DATA = Path(__file__).resolve().parents[2] / "data"
MAX_UPLOAD_BYTES = 5 * 1024 * 1024

BondDate = Annotated[date, Field(ge=date(1900, 1, 1), le=date(2200, 12, 31))]
Number = Annotated[float, Field(allow_inf_nan=False)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TermSheetIn(_Strict):
    """Term sheet. ``coupon_rate`` is an annual decimal; ``face`` a currency amount."""

    face: Number = 100.0
    coupon_rate: Number
    frequency: int
    issue_date: BondDate
    maturity_date: BondDate
    day_count: str
    eom: bool = False
    business_day_convention: str = "Following"
    stub: str = "Short"
    holidays: list[BondDate] = Field(default_factory=list, max_length=5000)

    def bond(self) -> FixedRateBond:
        """Validated instrument; raises a ``BondEngineError`` on bad terms."""
        stubs = {s.value.upper(): s for s in StubType}
        if self.stub.upper() not in stubs:
            raise InvalidValueError(f"stub must be Short or Long, got {self.stub!r}")
        return FixedRateBond(
            face=self.face,
            coupon_rate=self.coupon_rate,
            frequency=self.frequency,
            issue=self.issue_date,
            maturity=self.maturity_date,
            day_count=DayCount.parse(self.day_count),
            calendar=HolidayCalendar(holidays=frozenset(self.holidays)),
            eom=self.eom,
            business_day_convention=BusinessDayConvention.parse(self.business_day_convention),
            stub=stubs[self.stub.upper()],
        )


class QuoteIn(_Strict):
    """Term sheet, settlement and exactly one of ``yield`` (decimal) or ``clean_price`` (% of par)."""

    term_sheet: TermSheetIn
    settlement: BondDate
    yield_: Number | None = Field(default=None, alias="yield")
    clean_price: Number | None = None

    def solve(self) -> tuple[FixedRateBond, float]:
        """(bond, annual decimal yield)."""
        if (self.yield_ is None) == (self.clean_price is None):
            raise PricingError("supply exactly one of yield or clean_price")
        bond = self.term_sheet.bond()
        if self.yield_ is not None:
            return bond, self.yield_
        return bond, yield_from_price(bond, self.settlement, self.clean_price)


class CurveIn(QuoteIn):
    """Price-yield curve request: ``span_bp`` basis points either side of the quoted yield."""

    span_bp: Annotated[float, Field(gt=0, le=2000, allow_inf_nan=False)] = 300.0
    points: Annotated[int, Field(ge=3, le=401)] = 61


app = FastAPI(title="bondengine", docs_url=None, redoc_url=None)


def _error(kind: str, message: str) -> JSONResponse:
    return JSONResponse({"error": kind, "detail": message}, status_code=422)


@app.exception_handler(BondEngineError)
def _engine_error(_: Request, exc: BondEngineError) -> JSONResponse:
    return _error(type(exc).__name__, str(exc))


@app.exception_handler(RequestValidationError)
def _request_error(_: Request, exc: RequestValidationError) -> JSONResponse:
    # The offending input is not echoed back: it may not be JSON serialisable (NaN, bytes).
    parts = [
        f"{'.'.join(str(p) for p in e['loc'] if p != 'body') or 'body'}: {e['msg']}" for e in exc.errors()
    ]
    return _error("RequestValidationError", "; ".join(parts))


@app.post("/price")
def price(request: QuoteIn) -> dict:
    """Clean/dirty price, accrued (percent of par), yield (decimal) and risk measures."""
    bond, y = request.solve()
    accrued = accrued_interest(bond, request.settlement)
    risk = asdict(risk_measures(bond, request.settlement, y))
    dirty = risk.pop("dirty_price")
    return {
        "settlement": request.settlement.isoformat(),
        "yield": y,
        "clean_price": dirty - accrued,
        "dirty_price": dirty,
        "accrued": accrued,
        "accrued_amount": accrued * bond.face / 100.0,
        "dirty_amount": dirty * bond.face / 100.0,
        **risk,
    }


@app.post("/cashflows")
def cashflows(request: QuoteIn) -> dict:
    """All flows from issue (currency units). Remaining ones carry ``time`` (years) and
    ``date_pv``, the present value (percent of par) of everything due on that accrual date."""
    bond, y = request.solve()
    remaining = timed_flows(bond, request.settlement)
    pvs = present_values(remaining, y, bond.frequency)
    # timed_flows merges coupon and redemption of one date, in accrual-end order.
    ends = [p.accrual_end for p in bond.schedule().periods if p.accrual_end > request.settlement]
    discounted = {end: (f.time, pv) for end, f, pv in zip(ends, remaining, pvs, strict=True)}
    flows = []
    for flow in cash_flows(bond):
        time, pv = discounted.get(flow.accrual_end, (None, None))
        flows.append(
            {
                "accrual_end": flow.accrual_end.isoformat(),
                "payment_date": flow.payment_date.isoformat(),
                "kind": flow.kind.value,
                "amount": flow.amount,
                "remaining": flow.accrual_end in discounted,
                "time": time,
                "date_pv": pv,
            }
        )
    return {"settlement": request.settlement.isoformat(), "yield": y, "flows": flows}


@app.post("/curve")
def curve(request: CurveIn) -> dict:
    """Dirty price (percent of par) against yield (decimal), with the modified-duration tangent."""
    bond, y0 = request.solve()
    risk = risk_measures(bond, request.settlement, y0)
    slope = -risk.modified_duration * risk.dirty_price
    half = request.span_bp * 1e-4
    low = max(y0 - half, -0.9 * bond.frequency)
    step = (y0 + half - low) / (request.points - 1)
    points = []
    for i in range(request.points):
        y = low + i * step
        points.append(
            {
                "yield": y,
                "price": dirty_price(bond, request.settlement, y),
                "tangent": risk.dirty_price + slope * (y - y0),
            }
        )
    return {"yield": y0, "price": risk.dirty_price, "slope": slope, "points": points}


def _save(upload: UploadFile, path: Path) -> None:
    data = upload.file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise InvalidValueError(f"{path.name}: upload exceeds {MAX_UPLOAD_BYTES} bytes")
    path.write_bytes(data)


@app.post("/batch")
def batch(
    bonds: Annotated[UploadFile, File()],
    quotes: Annotated[UploadFile, File()],
    as_of: Annotated[BondDate | None, Form()] = None,
    settlement: Annotated[BondDate | None, Form()] = None,
    max_age_days: Annotated[int, Form(ge=0, le=36500)] = DEFAULT_MAX_AGE_DAYS,
    format: str = "json",
):
    """Run the CLI ``price`` pipeline on two uploaded CSVs; ``?format=csv`` downloads the results."""
    return _run_batch((bonds, quotes), as_of, settlement, max_age_days, format)


@app.post("/batch/sample")
def batch_sample(
    as_of: Annotated[BondDate | None, Form()] = None,
    settlement: Annotated[BondDate | None, Form()] = None,
    max_age_days: Annotated[int, Form(ge=0, le=36500)] = DEFAULT_MAX_AGE_DAYS,
    format: str = "json",
):
    """Run the same pipeline on the bundled ``data/sample_*.csv``; no upload needed."""
    return _run_batch(None, as_of, settlement, max_age_days, format)


def _run_batch(
    uploads: tuple[UploadFile, UploadFile] | None,
    as_of: date | None,
    settlement: date | None,
    max_age_days: int,
    format: str,
):
    """Price uploaded CSVs, or the bundled samples when ``uploads`` is None."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        args = argparse.Namespace(
            bonds=root / "bonds.csv", quotes=root / "quotes.csv", out=root / "out",
            as_of=as_of, settlement=settlement, max_age_days=max_age_days,
        )
        try:
            if uploads is None:
                args.bonds, args.quotes = SAMPLE_DATA / "sample_bonds.csv", SAMPLE_DATA / "sample_quotes.csv"
            else:
                _save(uploads[0], args.bonds)
                _save(uploads[1], args.quotes)
            with contextlib.redirect_stdout(io.StringIO()):
                run_price(args)
        except BondEngineError as exc:
            # Report the upload by file name, not by its temporary location.
            return _error(type(exc).__name__, str(exc).replace(f"{root}{os.sep}", ""))
        text = (args.out / "prices.csv").read_text(encoding="utf-8")
        summary = json.loads((args.out / "summary.json").read_text(encoding="utf-8"))
    if format == "csv":
        headers = {"Content-Disposition": 'attachment; filename="prices.csv"'}
        return Response(text, media_type="text/csv", headers=headers)
    return {"summary": summary, "rows": list(csv.DictReader(io.StringIO(text))), "csv": text}


# Input terms for the invariant checks; every expected value is derived at run time.
_SAMPLE = {
    "face": 100.0, "coupon_rate": 0.05, "frequency": 2, "issue": date(2024, 1, 15),
    "maturity": date(2034, 1, 15), "day_count": DayCount.THIRTY_360_US,
}
_SETTLE = date(2026, 4, 20)
_COUPON_DATE = date(2026, 7, 15)
_YIELD = 0.06


def _check(name: str, value: float, tolerance: float, detail: str, passed: bool | None = None) -> dict:
    if passed is None:
        passed = abs(value) <= tolerance
    return {"name": name, "passed": bool(passed), "value": value, "tolerance": tolerance, "detail": detail}


def _rejects(**change: object) -> bool:
    try:
        dirty_price(FixedRateBond(**{**_SAMPLE, **change}), _SETTLE, _YIELD)
    except BondEngineError:
        return True
    return False


def _digest(values: tuple[float, ...]) -> str:
    return hashlib.sha256(repr(values).encode()).hexdigest()


def _single(bond: FixedRateBond, y: float) -> tuple[float, ...]:
    r = risk_measures(bond, _SETTLE, y)
    return (r.dirty_price, r.macaulay_duration, r.modified_duration, r.convexity, r.dv01)


def run_invariants() -> list[dict]:
    """Evaluate the core invariants on the sample bond."""
    bond = FixedRateBond(**_SAMPLE)
    f, s, y = bond.frequency, _SETTLE, _YIELD
    clean, dirty, accrued = clean_price(bond, s, y), dirty_price(bond, s, y), accrued_interest(bond, s)
    risk = risk_measures(bond, s, y)
    direct = math.fsum(c.amount / (1 + y / f) ** (f * c.time) for c in timed_flows(bond, s))
    h, k = 1e-6, 1e-4
    fd_duration = -(dirty_price(bond, s, y + h) - dirty_price(bond, s, y - h)) / (2 * h * dirty)
    fd_convexity = (dirty_price(bond, s, y + k) - 2 * dirty + dirty_price(bond, s, y - k)) / (k * k * dirty)
    ladder = [dirty_price(bond, s, i / 100) for i in range(16)]
    largest_step = max(b - a for a, b in zip(ladder, ladder[1:]))
    solved = yield_from_price(bond, s, clean)
    par = clean_price(bond, _COUPON_DATE, bond.coupon_rate)
    zero = FixedRateBond(**{**_SAMPLE, "coupon_rate": 0.0})
    years = year_fraction(_COUPON_DATE, zero.maturity, zero.day_count)
    closed = 100.0 * (1 + y / f) ** (-f * years)
    result = analyse_quotes([bond], s, [clean])
    batched = tuple(
        float(a[0]) for a in (
            result.dirty_price, result.macaulay_duration, result.modified_duration,
            result.convexity, result.dv01,
        )
    )
    scalar = _digest(_single(bond, solved))
    repeat = _digest(_single(FixedRateBond(**_SAMPLE), solved))
    rejected = [_rejects(maturity=date(2025, 1, 15)), _rejects(frequency=3), _rejects(face=-100.0)]
    coupon = 100.0 * bond.coupon_rate / f
    return [
        _check("Clean + accrued = dirty", clean + accrued - dirty, 1e-10, "residual, % of par"),
        _check("Dirty = sum of discounted flows", dirty - direct, 1e-10, "residual, % of par"),
        _check("Price to yield to price round trip", clean_price(bond, s, solved) - clean, 1e-9, "residual, % of par"),
        _check("Price falls as yield rises", largest_step, 0.0, "largest step, yields 0% to 15%", largest_step < 0),
        _check("Convexity is positive", risk.convexity, 0.0, "years squared, must exceed 0", risk.convexity > 0),
        _check("Par bond prices at 100 on a coupon date", par - 100.0, 1e-9, "clean less 100"),
        _check("Accrued is zero on a coupon date", accrued_interest(bond, _COUPON_DATE), 1e-12, "% of par"),
        _check("Accrued is within one coupon", accrued, coupon, "% of par, below one coupon", 0 <= accrued < coupon),
        _check("Modified duration matches finite difference", risk.modified_duration - fd_duration, 1e-6, "years"),
        _check("Convexity matches finite difference", risk.convexity - fd_convexity, 1e-3, "years squared"),
        _check("Zero-coupon bond matches closed form", dirty_price(zero, _COUPON_DATE, y) - closed, 1e-10, "% of par"),
        _check("Batch and single-bond paths hash identically", float(_digest(batched) != scalar), 0.0,
               f"sha256 {scalar[:16]}"),
        _check("Repeat evaluation hashes identically", float(repeat != scalar), 0.0, "0 means identical"),
        _check("Invalid term sheets raise typed errors", float(rejected.count(False)), 0.0,
               ("All 3 rejected" if all(rejected) else f"{rejected.count(False)} of 3 accepted")
               + ": past maturity, frequency 3, negative face"),
    ]


@app.get("/invariants")
def invariants() -> dict:
    """Pass/fail and measured values of the core invariants on a sample bond."""
    checks = run_invariants()
    sample = (
        f"{100 * _SAMPLE['coupon_rate']:g}% semi-annual {_SAMPLE['day_count'].value}, "
        f"maturing {_SAMPLE['maturity']}, settling {_SETTLE}, yield {100 * _YIELD:g}%"
    )
    return {"sample": sample, "passed": all(c["passed"] for c in checks), "checks": checks}


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    """The single-page UI."""
    return FileResponse(WEB / "index.html")


app.mount("/static", StaticFiles(directory=WEB), name="static")
