import math
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from market_risk_engine.api import (
    app,
    get_curve_provider,
    get_index_provider,
    get_price_provider,
)
from market_risk_engine.bonds import Bond, BondType
from market_risk_engine.business_days import business_days
from market_risk_engine.curve_data import CurveSet, CurveSourceError
from market_risk_engine.curves import Curve
from market_risk_engine.deposits import Deposit, DepositIndex
from market_risk_engine.fixed_income import instrument_from_position
from market_risk_engine.index_data import IndexSourceError
from market_risk_engine.portfolio import Position

HEADER = "asset_type,ticker,quantity,price,maturity,rate,index\n"
LTN = "RENDA_FIXA,LTN2029,100,770,2029-01-01,,\n"
CDB = "RENDA_FIXA,CDB BANCO X,50,1200,2028-12-22,0.15,PRE\n"
STOCK = "ACAO,AAA,1000,38.5,,,\n"
N = 150


class FakeCurves:
    """Curvas planas, com taxas que variam a cada dia util de 2026."""

    def __init__(self, n=N):
        self.dates = pd.bdate_range(end="2026-12-23", periods=n)
        rng = np.random.default_rng(5)
        self.di = 0.13 + np.cumsum(rng.normal(0, 0.0008, n))
        self.pre = self.di + 0.002 + rng.normal(0, 0.0002, n)
        self.ipca = 0.07 + np.cumsum(rng.normal(0, 0.0005, n))
        self.calls = 0

    def get_history(self, start, end):
        self.calls += 1
        return [
            CurveSet(
                d.date(),
                *(
                    Curve(name, d.date(), (1, 8000), (float(r), float(r)))
                    for name, r in (("di", a), ("pre", b), ("ipca", c))
                ),
            )
            for d, a, b, c in zip(self.dates, self.di, self.pre, self.ipca, strict=True)
        ]

    def get_quotes(self, day):
        return {}

    def get_curves(self, day):
        return next(c for c in self.get_history(None, None) if c.ref_date == day)


class FakeIndexes:
    def ntnb_vna(self, day):
        return 4800.0

    def lft_vna(self, day):
        return 20000.0


class FakePrices:
    def __init__(self, dates):
        steps = np.random.default_rng(8).normal(0, 0.02, len(dates))
        self.prices = pd.DataFrame({"AAA": 40 * np.cumprod(1 + steps)}, index=dates)
        self.calls = 0

    def get_prices(self, tickers, start, end):
        self.calls += 1
        return self.prices


@pytest.fixture
def curves():
    fake = FakeCurves()
    app.dependency_overrides[get_curve_provider] = lambda: fake
    app.dependency_overrides[get_index_provider] = FakeIndexes
    fake.stocks = FakePrices(fake.dates)
    app.dependency_overrides[get_price_provider] = lambda: fake.stocks
    yield fake
    app.dependency_overrides.clear()


def _post(rows):
    return TestClient(app).post("/portfolio/var", json={"csv": HEADER + rows})


def _expected_pnl(curves):
    """P&L diario refeito por formula fechada: LTN e CDB prefixado em curvas planas."""
    day = date(2026, 12, 23)
    t_ltn = business_days(day, date(2029, 1, 1)) / 252
    t_cdb = business_days(day, date(2028, 12, 22)) / 252
    ltn = 100 * 770 * (((1 + curves.pre[-1]) / (1 + curves.pre[-1] + np.diff(curves.pre))) ** t_ltn - 1)
    before = (1.15 / (1 + curves.di[-1])) ** t_cdb
    after = (1.15 / (1 + curves.di[-1] + np.diff(curves.di))) ** t_cdb
    return ltn, 50 * 1200 * (after - before)


def _check(results, pnl):
    var = {(r["method"], r["confidence"], r["horizon_days"]): r["amount"] for r in results}
    assert len(var) == 12
    for confidence, z in ((0.95, 1.6448536), (0.99, 2.3263479)):
        for h in (1, 10):
            quantile = np.quantile(-pnl, confidence) * math.sqrt(h)
            assert var["historical", confidence, h] == pytest.approx(quantile, rel=1e-6)
            normal = z * np.std(pnl, ddof=1) * math.sqrt(h)
            assert var["parametric", confidence, h] == pytest.approx(normal, rel=1e-6)
            assert var["monte_carlo", confidence, h] == pytest.approx(normal, rel=0.03)


def test_fixed_income_var_matches_closed_formula(curves):
    resp = _post(LTN + CDB)
    assert resp.status_code == 200
    body = resp.json()
    _check(body["results"], sum(_expected_pnl(curves)))
    assert body["observations"] == N - 1
    assert body["end"] == "2026-12-23"
    assert curves.stocks.calls == 0


def test_mixed_portfolio_adds_pnl_on_the_same_dates(curves):
    # a acao nao tem preco em um dia: os dois lados pulam essa data
    curves.stocks.prices = curves.stocks.prices.drop(curves.dates[70])
    body = _post(STOCK + LTN).json()
    px = curves.stocks.prices["AAA"].to_numpy()
    curves.di, curves.pre = np.delete(curves.di, 70), np.delete(curves.pre, 70)
    _check(body["results"], 38500 * (px[1:] / px[:-1] - 1) + _expected_pnl(curves)[0])
    assert body["observations"] == N - 2


def test_report_shows_mark_dv01_and_scenarios(curves):
    body = _post(STOCK + LTN + CDB).json()
    ltn, cdb = body["fixed_income"]
    day = date(2026, 12, 23)
    t = business_days(day, date(2029, 1, 1)) / 252
    assert ltn["model_price"] == pytest.approx(1000 / (1 + curves.pre[-1]) ** t)
    assert ltn["duration"] == pytest.approx(t / (1 + curves.pre[-1]), rel=1e-4)
    assert ltn["dv01"] == pytest.approx(77000 * ltn["duration"] * 1e-4)
    t = business_days(day, date(2028, 12, 22)) / 252
    assert cdb["model_price"] == pytest.approx(1200 * (1.15 / (1 + curves.di[-1])) ** t)

    pnl = {s["name"]: s["pnl"] for s in body["scenarios"]}
    assert set(pnl) == {"parallel_up", "parallel_down", "steepening", "flattening", "butterfly"}
    # convexidade: ganha mais na queda do que perde na alta, perto de 100 vezes o DV01
    total = 100 * (ltn["dv01"] + cdb["dv01"])
    assert -pnl["parallel_up"] < total < pnl["parallel_down"]
    assert pnl["parallel_down"] == pytest.approx(total, rel=0.03)


def test_same_ticker_with_different_terms_is_not_merged(curves):
    other = CDB.replace("0.15,PRE", "0.02,CDI+")
    body = _post(CDB + other).json()
    assert [round(item["dv01"], 2) > 0 for item in body["fixed_income"]] == [True, False]
    _check(body["results"], _expected_pnl(curves)[1])


def test_stocks_only_do_not_query_curves(curves):
    body = _post(STOCK).json()
    assert curves.calls == 0
    assert body["fixed_income"] == body["scenarios"] == []


@pytest.mark.parametrize(
    ("row", "message"),
    [
        ("RENDA_FIXA,XPTO,1,1000,2029-01-01,,\n", "XPTO: o ticker de RENDA_FIXA"),
        ("RENDA_FIXA,CDB1,1,1000,2029-01-01,,\n", "CDB1: informe a taxa"),
        ("RENDA_FIXA,CDB1,1,1000,2029-01-01,110,CDI\n", "percentual do CDI"),
        ("RENDA_FIXA,LCI1,1,1000,2029-01-01,0.1,TR\n", "indexador TR"),
        ("RENDA_FIXA,LTN1,1,1000,2029-01-31,,\n", "dia 1 ou 15"),
    ],
)
def test_bad_fixed_income_rows_are_rejected_before_downloading(curves, row, message):
    resp = _post(row)
    assert resp.status_code == 422 and message in resp.json()["detail"]
    assert curves.calls == 0


def test_matured_bond_and_short_history_are_rejected(curves):
    resp = _post("RENDA_FIXA,LTN1,1,1000,2026-07-01,,\n")
    assert resp.status_code == 422 and "vencido" in resp.json()["detail"]
    short = FakeCurves(100)
    app.dependency_overrides[get_curve_provider] = lambda: short
    resp = _post(LTN)
    assert resp.status_code == 422 and "minimo 101 datas): 100" in resp.json()["detail"]


@pytest.mark.parametrize("error", [CurveSourceError("Tesouro fora"), IndexSourceError("BCB fora")])
def test_source_failure_returns_502(curves, error):
    def fail(*args):
        raise error

    curves.get_history = fail
    resp = _post(LTN)
    assert resp.status_code == 502 and "fora" in resp.json()["detail"]


@pytest.mark.parametrize(
    ("ticker", "kind"),
    [
        ("LTN2029", BondType.LTN),
        ("NTN-F 2035", BondType.NTN_F),
        ("NTNB2035", BondType.NTN_B),
        ("ntnbp2035", BondType.NTN_B_PRINCIPAL),
        ("LFT2031", BondType.LFT),
    ],
)
def test_bond_type_comes_from_ticker(ticker, kind):
    maturity = date(2035, 5, 15)
    position = Position(
        asset_type="RENDA_FIXA", ticker=ticker, quantity=1, price=1, maturity=maturity
    )
    assert instrument_from_position(position) == Bond(kind, maturity)


def test_deposit_defaults_to_pre():
    maturity = date(2028, 1, 1) + timedelta(days=30)
    position = Position(
        asset_type="RENDA_FIXA", ticker="LCA1", quantity=1, price=1, maturity=maturity, rate=0.12
    )
    assert instrument_from_position(position) == Deposit(DepositIndex.PRE, 0.12, maturity)
