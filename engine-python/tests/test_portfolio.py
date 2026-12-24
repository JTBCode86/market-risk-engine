from io import StringIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from market_risk_engine.api import app
from market_risk_engine.portfolio import AssetType, Portfolio, PortfolioValidationError

SAMPLE = Path(__file__).parent / "sample_portfolio.csv"


def test_sample_portfolio_loads_all_asset_types():
    pf = Portfolio.from_csv(SAMPLE)
    assert {p.asset_type for p in pf.positions} == set(AssetType)
    assert pf.market_value == pytest.approx(
        1000 * 38.5 + 500 * 62.1 + 200 * 160 - 1000 * 1.2 + 100 * 1050 + 50 * 980 + 50 * 1010 + 30 * 4300
    )


def test_option_requires_strike_and_underlying():
    csv = "asset_type,ticker,quantity,price,maturity\nOPCAO,X,1,1.0,2027-01-01\n"
    with pytest.raises(PortfolioValidationError) as exc:
        Portfolio.from_csv(StringIO(csv))
    assert "strike" in str(exc.value)


def test_invalid_rows_report_line_numbers():
    csv = "asset_type,ticker,quantity,price\nACAO,A,1,-5\nXYZ,B,1,1\n"
    with pytest.raises(PortfolioValidationError) as exc:
        Portfolio.from_csv(StringIO(csv))
    assert any("linha 2" in e for e in exc.value.errors)
    assert any("linha 3" in e for e in exc.value.errors)


def test_api_health_and_validate():
    client = TestClient(app)
    assert client.get("/health").json()["status"] == "ok"
    ok = client.post("/portfolio/validate", json={"csv": SAMPLE.read_text()})
    assert ok.status_code == 200 and ok.json()["positions"] == 8
    bad = client.post("/portfolio/validate", json={"csv": "asset_type,ticker,quantity,price\nACAO,A,1,0\n"})
    assert bad.status_code == 422
