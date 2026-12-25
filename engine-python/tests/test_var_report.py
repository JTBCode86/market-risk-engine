import math
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from market_risk_engine.api import app, get_price_provider
from market_risk_engine.market_data import PriceSourceError, YahooPriceProvider

SAMPLE = Path(__file__).parent / "sample_portfolio.csv"
HEADER = "asset_type,ticker,quantity,price\n"
CSV = HEADER + "ACAO,AAA,1000,38.5\nFII,BBB,200,160\nACAO,CCC,-300,20\nACAO,AAA,100,38.5\n"


class FakeProvider:
    """Precos fixos; guarda os argumentos da ultima chamada."""

    def __init__(self, n=250):
        self.n = n
        self.call = None
        self.overrides = {}

    def get_prices(self, tickers, start, end):
        self.call = (tickers, start, end)
        rng = np.random.default_rng(3)
        steps = rng.normal(0, [0.02, 0.008, 0.015], (self.n, 3))
        prices = pd.DataFrame(
            100 * np.cumprod(1 + steps, axis=0),
            index=pd.bdate_range("2026-01-01", periods=self.n),
            columns=["AAA", "BBB", "CCC"],
        )
        return prices.assign(**self.overrides).reindex(columns=tickers)


@pytest.fixture
def provider():
    fake = FakeProvider()
    app.dependency_overrides[get_price_provider] = lambda: fake
    yield fake
    app.dependency_overrides.clear()


def _post(csv):
    return TestClient(app).post("/portfolio/var", json={"csv": csv})


def test_report_matches_independent_calculation(provider):
    resp = _post(CSV)
    assert resp.status_code == 200
    body = resp.json()

    # conta refeita so com numpy e listas, sem usar as funcoes do pacote
    px = provider.get_prices(["AAA", "BBB", "CCC"], None, None).to_numpy()
    rets = px[1:] / px[:-1] - 1
    e = np.array([1100 * 38.5, 200 * 160.0, -300 * 20.0])
    pnl = [sum(e[j] * day[j] for j in range(3)) for day in rets]
    losses = sorted(-x for x in pnl)
    mean = sum(pnl) / len(pnl)
    sigma = math.sqrt(sum((x - mean) ** 2 for x in pnl) / (len(pnl) - 1))
    gross = 1100 * 38.5 + 200 * 160 + 300 * 20

    expected = {}
    for conf, z in ((0.95, 1.6448536), (0.99, 2.3263479)):
        pos = conf * (len(losses) - 1)
        low = int(pos)
        quantile = losses[low] + (pos - low) * (losses[low + 1] - losses[low])
        for h in (1, 10):
            expected["historical", conf, h] = quantile * math.sqrt(h)
            expected["parametric", conf, h] = z * sigma * math.sqrt(h)

    results = {(r["method"], r["confidence"], r["horizon_days"]): r for r in body["results"]}
    assert len(body["results"]) == 8 and results.keys() == expected.keys()
    for key, amount in expected.items():
        assert results[key]["amount"] == pytest.approx(amount, rel=1e-6)
        assert results[key]["pct"] == pytest.approx(amount / gross, rel=1e-6)
    assert body["market_value"] == pytest.approx(1100 * 38.5 + 200 * 160 - 300 * 20)
    assert body["gross_exposure"] == pytest.approx(gross)
    assert body["observations"] == 249
    assert (body["start"], body["end"]) == ("2026-01-02", "2026-12-16")


def test_requests_one_year_until_yesterday(provider):
    before = datetime.now(UTC).date()
    assert _post(CSV).status_code == 200
    tickers, start, end = provider.call
    assert tickers == ["AAA", "BBB", "CCC"]
    assert end in {d - timedelta(days=1) for d in (before, datetime.now(UTC).date())}
    assert end - start == timedelta(days=365)


def test_invalid_csv_and_unsupported_assets_do_not_query_prices(provider):
    bad = _post(HEADER + "ACAO,AAA,1,0\n")
    assert bad.status_code == 422 and "linha 2" in bad.json()["detail"][0]
    unsupported = _post(SAMPLE.read_text())
    assert unsupported.status_code == 422
    assert "NTNB2035 (RENDA_FIXA)" in unsupported.json()["detail"]
    assert provider.call is None


def test_ticker_without_prices_is_named(provider):
    resp = _post(HEADER + "ACAO,AAA,1,10\nACAO,XXXX99,1,10\n")
    assert resp.status_code == 422
    assert resp.json()["detail"] == "tickers sem precos: XXXX99"


def test_ticker_with_short_history_is_named(provider):
    recent = np.where(np.arange(provider.n) < provider.n - 40, np.nan, 50.0)
    provider.overrides = {"BBB": recent}
    resp = _post(CSV)
    assert resp.status_code == 422
    assert resp.json()["detail"] == "historico insuficiente (minimo 101 precos): BBB (40)"


def test_minimum_history_is_enough(provider):
    provider.n = 101
    assert _post(CSV).json()["observations"] == 100


def test_price_source_failure_returns_502(monkeypatch):
    monkeypatch.setattr("yfinance.download", lambda *a, **k: pd.DataFrame())
    resp = _post(CSV)
    assert resp.status_code == 502 and "Yahoo" in resp.json()["detail"]

    def boom(*args, **kwargs):
        raise ConnectionError("sem rede")

    monkeypatch.setattr("yfinance.download", boom)
    with pytest.raises(PriceSourceError, match="sem rede"):
        YahooPriceProvider().get_prices(["AAA"], date(2026, 1, 1), date(2026, 1, 9))


def test_yahoo_keeps_requested_names_and_missing_tickers(monkeypatch):
    idx = pd.bdate_range("2026-01-01", periods=3)
    raw = pd.concat({"Close": pd.DataFrame({"BBB.SA": 2.0, "AAA.SA": 1.0}, index=idx)}, axis=1)
    monkeypatch.setattr("yfinance.download", lambda *a, **k: raw)
    out = YahooPriceProvider().get_prices(
        ["AAA.SA", "XXXX99", "BBB"], date(2026, 1, 1), date(2026, 1, 5)
    )
    assert list(out.columns) == ["AAA.SA", "XXXX99", "BBB"]
    assert out["AAA.SA"].eq(1).all() and out["BBB"].eq(2).all() and out["XXXX99"].isna().all()
