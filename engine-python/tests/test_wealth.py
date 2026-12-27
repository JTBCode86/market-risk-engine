from datetime import date
from io import StringIO

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from market_risk_engine.api import app, get_index_provider, get_price_provider
from market_risk_engine.fund_income import FundIncome, MonthIncome
from market_risk_engine.market_data import CsvPriceProvider, PriceRouter
from market_risk_engine.market_history import MarketSources
from market_risk_engine.portfolio import Portfolio
from market_risk_engine.wealth import compute_wealth, parse_proxies

HEADER = "asset_type,ticker,quantity,price\n"
TWO = "ACAO,AAA,60,10\nFII,BBB,4,100\n"
END = date(2026, 12, 23)
DAYS = pd.bdate_range("2025-12-23", END)


class FakeSelic:
    """0,05% por dia util."""

    def selic_levels(self, days, share=1.0):
        return [(1 + 0.0005 * share) ** np.busday_count(days[0], day) for day in days]


def _prices(**columns):
    return pd.DataFrame(columns, index=DAYS, dtype=float)


def _csv(prices):
    return prices.rename_axis("date").to_csv(date_format="%Y-%m-%d")


class FakeFunds:
    """Um informe pronto por FII."""

    def __init__(self, **funds):
        self.funds = funds

    def get_income(self, tickers, first, last):
        return {t: FundIncome(t, self.funds[t]) for t in tickers if t in self.funds}


def _compute(prices, rows=TWO, **options):
    options = {"funds": FakeFunds()} | options
    router = PriceRouter(CsvPriceProvider(StringIO(_csv(prices))))
    sources = MarketSources(router, None, FakeSelic(), None, None, options.pop("funds", None))
    portfolio = Portfolio.from_csv(StringIO(HEADER + rows))
    return compute_wealth(portfolio, sources, END, **({"csv_adjusted": True} | options))


def _random(*names, seed=3):
    steps = np.random.default_rng(seed).normal(0.0003, 0.015, (len(DAYS), len(names)))
    return pd.DataFrame(50 * np.exp(steps.cumsum(axis=0)), index=DAYS, columns=list(names))


def test_matches_a_purchase_by_purchase_simulation():
    prices = _random("AAA", "BBB")
    report = _compute(prices, monthly=500, initial=2000)
    # 60 x 10 em AAA e 4 x 100 em BBB
    weights = np.array([0.6, 0.4])
    units, invested, saved, month, last = None, 0.0, 0.0, None, None
    for (day, row), found in zip(prices.iterrows(), report.daily, strict=True):
        price = row.to_numpy()
        if last is not None:
            saved *= 1.0005 ** np.busday_count(last.date(), day.date())
        if day.month != month:
            cash = 2000 if units is None else 500
            total = cash + (0 if units is None else units @ price)
            units = total * weights / price
            invested, saved, month = invested + cash, saved + cash, day.month
        last = day
        assert found.day == day.date()
        assert (found.value, found.invested, found.selic) == pytest.approx(
            (units @ price, invested, saved)
        )
    assert (report.contributions, report.invested) == (12, 2000 + 12 * 500)
    assert (report.final, report.selic_final) == pytest.approx((units @ price, saved))


def test_contributions_do_not_change_the_return_or_the_drawdown():
    prices = _random("AAA", "BBB")
    alone, helped = _compute(prices), _compute(prices, monthly=10_000)
    assert alone.contributions == 0 and helped.contributions == 12
    assert alone.initial == 1000
    assert alone.final == pytest.approx(1000 * (1 + alone.total_return))
    assert helped.total_return == alone.total_return
    assert helped.max_drawdown == alone.max_drawdown
    assert alone.selic_return == pytest.approx(1.0005 ** (len(DAYS) - 1) - 1)


def test_drawdown_goes_from_the_peak_to_the_bottom():
    path = np.full(len(DAYS), 100.0)
    path[10:20], path[20:30], path[30:] = 120, 90, 130
    one = "ACAO,AAA,1,100\n"
    drop = _compute(_prices(AAA=path), one).max_drawdown
    assert drop.pct == pytest.approx(-0.25)
    assert (drop.peak, drop.trough, drop.recovered) == tuple(DAYS[i].date() for i in (10, 20, 30))
    path[30:] = 100
    assert _compute(_prices(AAA=path), one).max_drawdown.recovered is None
    assert _compute(_prices(AAA=np.arange(len(DAYS)) + 1), one).max_drawdown is None


def test_proxy_fills_the_days_before_the_first_price():
    prices = _random("AAA", "BBB", "OLD")
    first = DAYS[100]
    prices.loc[prices.index < first, "BBB"] = np.nan
    with pytest.raises(ValueError, match=rf"BBB \(desde {first:%d/%m/%Y}\).*substituto"):
        _compute(prices)
    report = _compute(prices, proxies="BBB=OLD")
    (applied,) = report.proxies
    assert (applied.ticker, applied.proxy, applied.until) == ("BBB", "OLD", first.date())
    # mesmo resultado de uma serie unica, com as variacoes de OLD e depois as de BBB
    joined = prices["OLD"].pct_change().where(prices.index <= first, prices["BBB"].pct_change())
    whole = prices.assign(BBB=(1 + joined.fillna(0)).cumprod())
    assert report.final == pytest.approx(_compute(whole).final)
    # quem ja tem historico nao usa o substituto
    assert _compute(whole, proxies="BBB=OLD").proxies == []


def test_proxy_also_needs_the_whole_period():
    prices = _random("AAA", "BBB", "OLD")
    prices.loc[prices.index < DAYS[100], ["BBB", "OLD"]] = np.nan
    with pytest.raises(ValueError, match="substituto OLD tambem"):
        _compute(prices, proxies="BBB=OLD")
    prices["BBB"] = np.nan
    with pytest.raises(ValueError, match="tickers sem precos: BBB"):
        _compute(prices)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("AAA", "substituto invalido"),
        ("AAA=", "substituto invalido"),
        ("AAA=AAA", "substituto invalido"),
        ("CCC=AAA", "a carteira nao tem"),
        ("AAA=X, AAA=Y", "informe so um"),
    ],
)
def test_invalid_proxies_are_explained(text, message):
    with pytest.raises(ValueError, match=message):
        parse_proxies(text, {"AAA", "BBB"})


def test_proxies_accept_spaces_and_nothing():
    assert parse_proxies(" AAA = X ,BBB=Y,", {"AAA", "BBB"}) == {"AAA": "X", "BBB": "Y"}
    assert parse_proxies(None, {"AAA"}) == {}


def test_user_says_whether_prices_include_income():
    prices = _random("AAA", "BBB")
    with pytest.raises(ValueError, match="csv_adjusted"):
        _compute(prices, csv_adjusted=None)
    assert _compute(prices).without_income == []
    assert _compute(prices, csv_adjusted=False).without_income == ["AAA", "BBB"]


def test_raw_fund_prices_reinvest_the_income_and_the_amortization():
    flat = _prices(AAA=np.full(len(DAYS), 10.0), BBB=np.full(len(DAYS), 100.0))
    months = [
        MonthIncome(date(2026, 1, 1), 1.0, 0.0),
        MonthIncome(date(2026, 2, 1), 0.0, 0.0, "missing"),
        MonthIncome(date(2026, 3, 1), 1.0, 4.0),
    ]
    funds = FakeFunds(BBB=months, AAA=months)
    rows = "FII,BBB,4,100\n"
    report = _compute(flat, rows, csv_adjusted=False, funds=funds)
    assert report.total_return == pytest.approx(1.01 * 1.05 - 1)
    before, after = (next(d for d in report.daily if d.day == date(2026, 1, n)) for n in (29, 30))
    assert (before.value, after.value) == pytest.approx((400, 404))
    (added,) = report.income_added
    assert (added.ticker, added.months, added.gaps) == ("BBB", 2, 1)
    assert report.without_income == []
    # preco ajustado ja tem a renda: nada e somado
    adjusted = _compute(flat, rows, funds=funds)
    assert adjusted.total_return == 0 and adjusted.income_added == []
    # AAA e acao: continua sem proventos, mesmo que exista um fundo com esse codigo
    mixed = _compute(flat, csv_adjusted=False, funds=funds)
    assert mixed.without_income == ["AAA"]


DIVIDENDS = """ticker,type,record_date,payment_date,amount
AAA,DIVIDENDO,2026-03-10,2026-06-10,0.5
AAA,JCP,2026-05-08,,0.2
AAA,JCP,2024-05-08,,3
BBB,JCP,2026-03-10,,50
ZZZ,JCP,2026-03-10,,50
"""


def test_raw_stock_prices_reinvest_the_informed_dividends():
    flat = _prices(AAA=np.full(len(DAYS), 10.0), BBB=np.full(len(DAYS), 100.0))
    raw = {"csv_adjusted": False, "dividends_csv": DIVIDENDS}
    report = _compute(flat, "ACAO,AAA,60,10\n", **raw)
    assert report.total_return == pytest.approx(1.05 * 1.02 - 1)
    before, after = (next(d for d in report.daily if d.day == date(2026, 3, n)) for n in (10, 11))
    assert (before.value, after.value) == pytest.approx((600, 630))
    (added,) = report.dividends_added
    assert (added.ticker, added.payments) == ("AAA", 2)
    assert report.without_income == [] and report.dividends_in_price == []
    # BBB e FII: o CSV nao vale para ele
    assert _compute(flat, **raw).without_income == ["BBB"]


def test_dividends_are_not_added_to_adjusted_prices():
    prices = _random("AAA", "BBB")
    report = _compute(prices, dividends_csv=DIVIDENDS)
    assert report.final == _compute(prices).final
    assert report.dividends_in_price == ["AAA"] and report.dividends_added == []


def test_the_dividends_of_a_proxy_count_only_while_it_is_used():
    flat = _prices(AAA=np.full(len(DAYS), 10.0), NEW=np.full(len(DAYS), 20.0))
    flat.loc[flat.index < "2026-04-15", "NEW"] = np.nan
    options = {"csv_adjusted": False, "dividends_csv": DIVIDENDS, "proxies": "NEW=AAA"}
    report = _compute(flat, "ACAO,NEW,1,20\n", **options)
    # so o provento de marco, porque em maio NEW ja tinha preco
    assert report.total_return == pytest.approx(0.05)
    assert [item.ticker for item in report.dividends_added] == ["AAA"]
    assert report.without_income == ["NEW"]


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        ("ACAO,AAA,-1,10\n", "posicao vendida nao entra neste calculo: AAA"),
        ("ACAO,AAA,0,10\n", "valem zero"),
    ],
)
def test_portfolios_that_do_not_fit(rows, message):
    with pytest.raises(ValueError, match=message):
        _compute(_random("AAA"), rows)


def test_portfolio_without_any_priced_asset_is_explained():
    rows = "CRI,CRI DEMO,1,1000,2029-01-15\n"
    portfolio = Portfolio.from_csv(StringIO(HEADER.strip() + ",maturity\n" + rows))
    with pytest.raises(ValueError, match="nao tem acoes, FIIs nem renda fixa"):
        compute_wealth(portfolio, None, END)


def test_repeated_positions_are_added():
    report = _compute(_random("AAA", "BBB"), "ACAO,AAA,30,10\n" + TWO + "ACAO,AAA,-30,10\n")
    assert report.weights == pytest.approx({"AAA": 0.6, "BBB": 0.4})


@pytest.fixture
def client():
    app.dependency_overrides[get_index_provider] = FakeSelic
    app.dependency_overrides[get_price_provider] = lambda: None
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_endpoint_accepts_text_values_as_the_java_api_sends(client):
    rows = "ACAO,DEMO3,100,40,\nCRI,CRI DEMO,1,1000,2029-01-15\n"
    payload = {"csv": HEADER.strip() + ",maturity\n" + rows}
    options = {"months": "24", "monthly": "1000.5", "initial": "5000", "csv_adjusted": "false"}
    resp = client.post("/portfolio/wealth", json=payload | options)
    assert resp.status_code == 200
    body = resp.json()
    assert (body["initial"], body["monthly"], body["contributions"]) == (5000, 1000.5, 24)
    assert body["excluded"] == ["CRI DEMO"] and body["without_income"] == []
    assert body["daily"][-1]["value"] == body["final"]


@pytest.mark.parametrize("options", [{"months": 0}, {"monthly": -1}, {"initial": 0}])
def test_endpoint_rejects_impossible_values(client, options):
    payload = {"csv": HEADER + "ACAO,DEMO3,100,40\n"}
    assert client.post("/portfolio/wealth", json=payload | options).status_code == 422
