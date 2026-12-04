"""Every HTTP endpoint, including bad input -> 422."""

import copy
from pathlib import Path

import pytest

_REASON = "web dependencies are not in the lean core image; run in the UI image (make ui)"
pytest.importorskip("fastapi", reason=_REASON)
pytest.importorskip("httpx", reason=_REASON)

from fastapi.testclient import TestClient  # noqa: E402

from bondengine.api import app  # noqa: E402

client = TestClient(app)
DATA = Path(__file__).resolve().parents[1] / "data"

BODY = {
    "term_sheet": {
        "face": 1000, "coupon_rate": 0.05, "frequency": 2, "issue_date": "2024-01-15",
        "maturity_date": "2034-01-15", "day_count": "30/360 US",
    },
    "settlement": "2026-04-20",
    "yield": 0.06,
}
NO_QUOTE = {k: v for k, v in BODY.items() if k != "yield"}


def _body(**terms):
    body = copy.deepcopy(BODY)
    body["term_sheet"].update(terms)
    return body


def test_price_from_yield_and_back():
    first = client.post("/price", json=BODY).json()
    assert first["clean_price"] + first["accrued"] == pytest.approx(first["dirty_price"], abs=1e-10)
    assert first["accrued_amount"] == pytest.approx(first["accrued"] * 10)
    assert first["yield_elasticity"] == pytest.approx(-first["modified_duration"] * 0.06)
    back = client.post("/price", json=NO_QUOTE | {"clean_price": first["clean_price"]}).json()
    assert back["yield"] == pytest.approx(0.06, abs=1e-10)


def test_cashflows_discount_to_dirty_price():
    flows = client.post("/cashflows", json=BODY).json()["flows"]
    assert flows[-1]["kind"] == "Redemption" and flows[-1]["amount"] == 1000
    # Coupon and redemption on one date share one discounted amount.
    pvs = {f["accrual_end"]: f["date_pv"] for f in flows if f["remaining"]}
    assert sum(pvs.values()) == pytest.approx(client.post("/price", json=BODY).json()["dirty_price"])
    assert any(not f["remaining"] for f in flows)


def test_zero_coupon_cashflows():
    flows = client.post("/cashflows", json=_body(coupon_rate=0)).json()["flows"]
    assert [f["kind"] for f in flows] == ["Redemption"] and flows[0]["remaining"]


def test_curve_tangent_lies_below_price():
    data = client.post("/curve", json=BODY | {"points": 11, "span_bp": 200}).json()
    assert len(data["points"]) == 11
    assert all(p["price"] >= p["tangent"] - 1e-9 for p in data["points"])
    middle = data["points"][5]
    assert middle["price"] == pytest.approx(middle["tangent"], abs=1e-9)


@pytest.mark.parametrize("url", ["/price", "/cashflows", "/curve"])
@pytest.mark.parametrize(
    "body",
    [
        _body(face=-100), _body(frequency=3), _body(day_count="30/360"), _body(stub="Medium"),
        _body(maturity_date="2025-01-15"), _body(coupon_rate="abc"), _body(issue_date="not-a-date"),
        _body(business_day_convention="Sideways"), _body(maturity_date="9999-01-01"), _body(surprise=1),
        BODY | {"clean_price": 99.0}, NO_QUOTE, NO_QUOTE | {"clean_price": -1}, BODY | {"yield": -5}, {},
    ],
)
def test_bad_input_is_422(url, body):
    response = client.post(url, json=body)
    assert response.status_code == 422
    assert response.json()["error"] and response.json()["detail"]


@pytest.mark.parametrize("raw", ['{"yield": NaN}', "{not json"])
def test_unparseable_or_non_finite_body_is_422(raw):
    response = client.post("/price", content=raw, headers={"Content-Type": "application/json"})
    assert response.status_code == 422


@pytest.mark.parametrize("extra", [{"points": 100000}, {"span_bp": 0}])
def test_curve_rejects_bad_range(extra):
    assert client.post("/curve", json=BODY | extra).status_code == 422


def _files(bonds=None, quotes=None):
    return {
        "bonds": ("bonds.csv", bonds or (DATA / "sample_bonds.csv").read_bytes(), "text/csv"),
        "quotes": ("quotes.csv", quotes or (DATA / "sample_quotes.csv").read_bytes(), "text/csv"),
    }


def test_batch_results_and_download():
    data = client.post("/batch", files=_files()).json()
    assert data["summary"]["counts"]["priced"] == len(data["rows"]) > 0
    download = client.post("/batch?format=csv", files=_files())
    assert "attachment" in download.headers["content-disposition"]
    assert download.text == data["csv"]


def test_batch_sample_matches_upload():
    sample = client.post("/batch/sample")
    assert sample.status_code == 200
    assert sample.json()["csv"] == client.post("/batch", files=_files()).json()["csv"]


@pytest.mark.parametrize(
    "files",
    [
        _files(bonds=b"nonsense\n1\n"),
        _files(quotes=b"bond_id,quote_date,clean_price\nSYN000000,2026-12-04,-1\n"),
        _files(quotes=b"\xff\xfe\x00"),
        _files(bonds=b"x" * (5 * 1024 * 1024 + 1)),
        {"bonds": ("bonds.csv", b"a\n", "text/csv")},
    ],
    ids=["columns", "negative-price", "binary", "too-large", "missing-file"],
)
def test_batch_bad_input_is_422(files):
    response = client.post("/batch", files=files)
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert "Temp" not in detail and "/tmp" not in detail


def test_invariants_all_pass():
    data = client.get("/invariants").json()
    assert data["passed"], [c for c in data["checks"] if not c["passed"]]
    assert len(data["checks"]) >= 10


def test_static_ui_is_self_contained():
    page = client.get("/")
    assert page.status_code == 200 and "text/html" in page.headers["content-type"]
    assert "https://" not in page.text + client.get("/static/styles.css").text
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/static/fonts/ibm-plex-mono-latin-400-normal.woff2").status_code == 200
