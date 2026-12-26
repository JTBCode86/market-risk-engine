import json
from datetime import UTC, date, datetime, timedelta
from io import StringIO
from urllib.error import HTTPError, URLError

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from market_risk_engine.api import app
from market_risk_engine.market_data import (
    CsvPriceProvider,
    DemoPriceProvider,
    EodhdPriceProvider,
    PriceRouter,
    PriceSourceError,
)

START, END = date(2026, 12, 14), date(2026, 12, 23)
KEY = "chave-secreta"
HEADER = "asset_type,ticker,quantity,price\n"


class Eodhd:
    def __init__(self, answers):
        self.answers, self.urls = answers, []

    def __call__(self, url):
        self.urls.append(url)
        answer = self.answers[url.split("/eod/")[1].split(".SA")[0]]
        if isinstance(answer, Exception):
            raise answer
        return json.dumps(answer).encode()


def _row(day, adjusted, close=99.0):
    return {"date": day, "open": 1, "close": close, "adjusted_close": adjusted, "volume": 5}


def _http_error(code):
    return HTTPError(f"https://eodhd.com/?api_token={KEY}", code, "erro", None, None)


GOOD = [_row("2026-12-22", 38.1), _row("2026-12-23", 38.5)]


def test_eodhd_reads_adjusted_close_and_keeps_missing_tickers(tmp_path):
    warning = {"warning": "Data is limited by one year as you have free subscription"}
    fetch = Eodhd({"PETR4": [warning, *GOOD], "HGLG11": GOOD[:1], "XXXX3": _http_error(404)})
    provider = EodhdPriceProvider(KEY, tmp_path, fetch)
    prices = provider.get_prices(["PETR4.SA", "HGLG11", "XXXX3"], START, END)
    assert list(prices.columns) == ["PETR4.SA", "HGLG11", "XXXX3"]
    assert prices["PETR4.SA"].tolist() == [38.1, 38.5]
    assert prices["HGLG11"].notna().tolist() == [True, False]
    assert prices["XXXX3"].isna().all()
    assert "from=2026-12-14&to=2026-12-23" in fetch.urls[0]


def test_eodhd_uses_one_query_per_ticker_and_day(tmp_path):
    fetch = Eodhd({"PETR4": GOOD, "VALE3": GOOD})
    provider = EodhdPriceProvider(KEY, tmp_path, fetch)
    first = provider.get_prices(["PETR4"], START, END)
    provider.get_prices(["PETR4", "VALE3"], START, END)
    assert len(fetch.urls) == 2
    again = EodhdPriceProvider(KEY, tmp_path, fetch).get_prices(["PETR4"], START, END)
    pd.testing.assert_frame_equal(first, again)
    provider.get_prices(["PETR4"], START, END + timedelta(days=1))
    assert len(fetch.urls) == 3
    assert all(KEY not in path.read_text() for path in tmp_path.iterdir())


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        (_http_error(401), "EODHD_API_KEY"),
        (_http_error(402), "limite de consultas"),
        (_http_error(429), "limite de consultas"),
        (_http_error(500), "HTTP 500"),
        (URLError("sem rede"), "sem rede"),
        ({"erro": "x"}, "resposta inesperada"),
        ([{"date": "2026-12-22"}], "resposta inesperada"),
        ([_row("22/12/2026", 1)], "resposta inesperada"),
    ],
)
def test_eodhd_failures_are_explained_without_leaking_the_key(tmp_path, answer, message):
    provider = EodhdPriceProvider(KEY, tmp_path, Eodhd({"PETR4": answer}))
    with pytest.raises(PriceSourceError, match=message) as error:
        provider.get_prices(["PETR4"], START, END)
    assert KEY not in str(error.value)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("ticker", ["../../X", "PETR4?a=1", "A", "PETR4.US"])
def test_eodhd_rejects_strange_tickers(tmp_path, ticker):
    fetch = Eodhd({})
    with pytest.raises(ValueError, match="ticker invalido"):
        EodhdPriceProvider(KEY, tmp_path, fetch).get_prices([ticker], START, END)
    assert fetch.urls == []


def test_demo_prices_do_not_depend_on_the_period():
    demo = DemoPriceProvider()
    year = demo.get_prices(["DEMO3", "DEMO11"], date(2025, 12, 23), END)
    week = demo.get_prices(["DEMO11"], START, date(2026, 12, 18))
    assert len(year) > 240 and (year > 0).all(axis=None)
    pd.testing.assert_series_equal(year.loc[week.index, "DEMO11"], week["DEMO11"])
    assert date(2025, 12, 25) not in year.index.date
    returns = year.pct_change().dropna()
    assert returns.std().between(0.008, 0.03).all()
    assert 0.05 < returns.corr().iloc[0, 1] < 0.95


@pytest.mark.parametrize(
    "text",
    [
        "data,AAA\n2026-12-22,1\n",
        "date,AAA\n22/12/2026,1\n",
        "date|AAA\n2026-12-22|1.5\n",
        "date,AAA\n2026-12-22,abc\n",
        "date,AAA\n2026-12-22,1\n2026-12-22,2\n",
        "",
    ],
)
def test_bad_price_csv_is_rejected(text):
    with pytest.raises(ValueError, match="CSV de precos invalido"):
        CsvPriceProvider(StringIO(text))


def test_router_picks_the_source_of_each_ticker(tmp_path):
    csv = CsvPriceProvider(StringIO("date,VALE3,DEMO4\n2026-12-22,60,7\n2026-12-23,61,8\n"))
    fetch = Eodhd({"PETR4": GOOD})
    router = PriceRouter(csv, EodhdPriceProvider(KEY, tmp_path, fetch))
    prices = router.get_prices(["PETR4", "DEMO3", "VALE3", "DEMO4"], START, END)
    assert list(prices.columns) == ["PETR4", "DEMO3", "VALE3", "DEMO4"]
    last = prices.loc["2026-12-23"]
    assert (last["PETR4"], last["VALE3"], last["DEMO4"]) == (38.5, 61, 8)
    assert prices["DEMO3"].notna().all()
    assert len(fetch.urls) == 1


def _post(rows, **extra):
    return TestClient(app).post("/portfolio/var", json={"csv": HEADER + rows, **extra})


@pytest.fixture(autouse=True)
def _no_key(monkeypatch):
    monkeypatch.delenv("EODHD_API_KEY", raising=False)


def test_api_works_without_key_for_demo_and_csv():
    resp = _post("ACAO,DEMO3,100,40\nFII,DEMO11,50,100\n")
    assert resp.status_code == 200 and resp.json()["observations"] > 200
    days = pd.bdate_range(end=datetime.now(UTC).date() - timedelta(days=1), periods=150)
    text = "date,VALE3\n" + "".join(f"{d:%Y-%m-%d},{60 + i % 7}\n" for i, d in enumerate(days))
    assert _post("ACAO,VALE3,100,60\n", prices_csv=text).json()["observations"] == 149


def test_api_explains_missing_source_and_bad_csv():
    resp = _post("ACAO,PETR4,100,40\nACAO,DEMO3,1,1\n")
    assert resp.status_code == 422
    assert "sem fonte de precos para PETR4: envie" in resp.json()["detail"]
    resp = _post("ACAO,VALE3,100,60\n", prices_csv="x")
    assert resp.status_code == 422 and "CSV de precos invalido" in resp.json()["detail"]


def test_api_uses_the_key_from_the_environment(tmp_path, monkeypatch):
    fetch = Eodhd({"PETR4": _http_error(401)})
    monkeypatch.setenv("EODHD_API_KEY", KEY)
    monkeypatch.setenv("MRE_CACHE_DIR", str(tmp_path))
    monkeypatch.setattr("market_risk_engine.market_data._download", fetch)
    resp = _post("ACAO,PETR4,100,40\n")
    assert resp.status_code == 502 and KEY not in resp.text
    assert f"api_token={KEY}" in fetch.urls[0]
