import math
from datetime import date

import numpy as np
import pytest
from fastapi.testclient import TestClient
from test_fixed_income import LTN, FakeCurves, FakeIndexes, FakePrices, N

from market_risk_engine.api import (
    app,
    get_curve_provider,
    get_cvm_provider,
    get_index_provider,
    get_price_provider,
)
from market_risk_engine.business_days import business_days
from market_risk_engine.cvm_data import CvmSourceError, FundPrice

HEADER = (
    "asset_type,ticker,quantity,price,maturity,rate,index,"
    "nominal,coupon_months,amortization,rating,spread\n"
)
# um so pagamento, para refazer a conta por formula fechada
CRI = "CRI,CRI1,100,980,2030-01-10,0.08,IPCA,1000,0,,AA,0.02\n"
FLOATING = "DEBENTURE,ABCD11,-20,1010,2031-06-23,0.02,CDI+,1000,6,LINEAR,A,\n"
STOCK = "ACAO,AAA,1000,38.5,,,,,,,,\n"
DAY = date(2026, 12, 23)
T = business_days(DAY, date(2030, 1, 10)) / 252
Z = {0.95: 1.6448536, 0.99: 2.3263479}


class FakeCvm:
    def __init__(self):
        self.prices = {}

    def get_prices(self, day):
        return self.prices


@pytest.fixture
def curves(monkeypatch):
    monkeypatch.delenv("MRE_CREDIT_ASSUMPTIONS", raising=False)
    fake = FakeCurves()
    fake.stocks = FakePrices(fake.dates)
    fake.cvm = FakeCvm()
    app.dependency_overrides[get_curve_provider] = lambda: fake
    app.dependency_overrides[get_index_provider] = FakeIndexes
    app.dependency_overrides[get_price_provider] = lambda: fake.stocks
    app.dependency_overrides[get_cvm_provider] = lambda: fake.cvm
    yield fake
    app.dependency_overrides.clear()


def _post(rows):
    return TestClient(app).post("/portfolio/var", json={"csv": HEADER + rows})


def _cri_pnl(curves):
    base = 1 + curves.ipca[-1]
    return 98000 * ((base / (base + np.diff(curves.ipca))) ** T - 1)


def test_var_matches_closed_formula_and_is_split(curves):
    body = _post(CRI).json()
    pnl = _cri_pnl(curves)
    # AA: 0,05 ponto por dia; perda = valor * prazo / (1 + spread) * z * oscilacao
    daily_spread = 98000 * T / 1.02 * 0.0005
    assert len(body["results"]) == 12
    for r in body["results"]:
        z, root = Z[r["confidence"]], math.sqrt(r["horizon_days"])
        if r["method"] == "historical":
            market = np.quantile(-pnl, r["confidence"]) * root
        else:
            market = z * np.std(pnl, ddof=1) * root
        spread = z * daily_spread * root
        rel = 0.03 if r["method"] == "monte_carlo" else 1e-6
        assert r["market_amount"] == pytest.approx(market, rel=rel)
        assert r["spread_amount"] == pytest.approx(spread, rel=1e-5)
        assert r["amount"] == pytest.approx(r["market_amount"] + r["spread_amount"])
        assert r["pct"] == pytest.approx(r["amount"] / 98000)
    assert body["observations"] == N - 1


def test_item_and_scenarios(curves):
    body = _post(CRI).json()
    (item,) = body["credit"]
    base = 1 + curves.ipca[-1]
    assert item["model_price"] == pytest.approx(1000 * (1.08 / base / 1.02) ** T)
    assert item["dv01"] == pytest.approx(98000 * T / base * 1e-4, rel=1e-4)
    assert item["spread_dv01"] == pytest.approx(98000 * T / 1.02 * 1e-4, rel=1e-4)
    assert (item["spread"], item["spread_source"]) == (0.02, "CARTEIRA")
    assert (item["spread_daily_vol"], item["spread_vol_source"]) == (0.0005, "EXEMPLO")
    pnl = {s["name"]: s["pnl"] for s in body["scenarios"]}
    assert pnl["parallel_up"] == pytest.approx(98000 * ((base / (base + 0.01)) ** T - 1))


def test_spread_risk_adds_across_papers_and_nets_within_one(curves):
    def spreads(rows):
        return np.array([r["spread_amount"] for r in _post(rows).json()["results"]])

    both = spreads(CRI + FLOATING)
    np.testing.assert_allclose(both, spreads(CRI) + spreads(FLOATING))
    assert (spreads(FLOATING) > 0).all()
    sold = CRI.replace(",100,", ",-40,")
    np.testing.assert_allclose(spreads(CRI + sold), 0.6 * spreads(CRI))


def test_mixed_portfolio_adds_pnl_on_the_same_dates(curves):
    body = _post(STOCK + CRI + LTN.replace("\n", ",,,,,\n")).json()
    only_ltn = _post(LTN.replace("\n", ",,,,,\n")).json()
    assert {r["spread_amount"] for r in only_ltn["results"]} == {0}
    px = curves.stocks.prices["AAA"].to_numpy()
    t = business_days(DAY, date(2029, 1, 1)) / 252
    base = 1 + curves.pre[-1]
    ltn = 77000 * ((base / (base + np.diff(curves.pre))) ** t - 1)
    pnl = 38500 * (px[1:] / px[:-1] - 1) + _cri_pnl(curves) + ltn
    result = body["results"][0]
    assert result["market_amount"] == pytest.approx(np.quantile(-pnl, 0.95), rel=1e-6)
    assert len(body["fixed_income"]) == len(body["credit"]) == 1


def test_fund_price_is_used_through_the_api(curves):
    curves.cvm.prices = {"ABCD11": FundPrice(date(2026, 11, 30), 1040.0, 12)}
    (item,) = _post(FLOATING).json()["credit"]
    assert item["spread_source"] == "CVM" and "12 registros" in item["spread_detail"]
    curves.cvm.prices = {}
    (item,) = _post(FLOATING).json()["credit"]
    assert (item["spread_source"], item["spread"]) == ("PREMISSA", 0.022)


def test_same_ticker_with_different_terms_is_not_merged(curves):
    other = CRI.replace("AA,0.02", "BBB,0.02")
    vols = [i["spread_daily_vol"] for i in _post(CRI + other).json()["credit"]]
    assert vols == [0.0005, 0.0015]


@pytest.mark.parametrize(
    ("row", "message"),
    [
        (CRI.replace(",AA,", ",ZZ,"), "CRI1: sem premissa"),
        (CRI.replace("0.08,IPCA", ","), "CRI1: informe rate, index"),
        (CRI.replace("IPCA", "IGPM"), "CRI1: "),
        (CRI.replace("2030-01-10", "2026-01-10"), "CRI1: titulo vencido"),
    ],
)
def test_bad_rows_are_rejected_before_downloading(curves, row, message):
    resp = _post(STOCK + row)
    assert resp.status_code == 422 and message in resp.json()["detail"]
    assert curves.calls == curves.stocks.calls == 0


def test_bad_assumption_file_returns_422(curves, monkeypatch):
    monkeypatch.setenv("MRE_CREDIT_ASSUMPTIONS", "nao_existe.csv")
    resp = _post(CRI)
    assert resp.status_code == 422 and "nao encontradas" in resp.json()["detail"]
    assert _post(STOCK).status_code == 200


def test_cvm_failure_returns_502(curves):
    def fail(day):
        raise CvmSourceError("CVM fora")

    curves.cvm.get_prices = fail
    resp = _post(FLOATING)
    assert resp.status_code == 502 and "CVM fora" in resp.json()["detail"]
    assert _post(CRI).status_code == 200


def test_spread_goes_to_the_class_of_each_paper(curves):
    body = _post(CRI + FLOATING).json()
    classes = {c["asset_class"] for c in body["classes"]}
    for result in body["results"]:
        case = (result["method"], result["confidence"], result["horizon_days"])
        items = [
            i for i in body["by_class"] if (i["method"], i["confidence"], i["horizon_days"]) == case
        ]
        assert {i["asset_class"] for i in items} == classes
        # os spreads se somam sem diversificacao, entre papeis e entre classes
        assert sum(i["spread_amount"] for i in items) == pytest.approx(result["spread_amount"])
        assert all(i["amount"] == i["market_amount"] + i["spread_amount"] for i in items)


def test_contributions_include_the_spread_of_each_paper(curves):
    body = _post(CRI + FLOATING).json()
    for result in body["results"]:
        if result["method"] == "historical":
            continue
        case = (result["method"], result["confidence"], result["horizon_days"])
        items = [
            i
            for i in body["contributions"]
            if (i["method"], i["confidence"], i["horizon_days"]) == case
        ]
        assert [i["ticker"] for i in items] == ["CRI1", "ABCD11"]
        assert sum(i["component"] for i in items) == pytest.approx(result["amount"])
        for item in items:
            assert item["component"] == pytest.approx(item["marginal"] * item["exposure"])


def test_cvar_adds_the_normal_tail_of_the_spread(curves):
    for result in _post(CRI).json()["results"]:
        if result["method"] != "parametric":
            continue
        # 95%: 2,0627 / 1,6449; 99%: 2,6652 / 2,3263 desvios-padrao
        ratio = {0.95: 2.0627 / 1.6449, 0.99: 2.6652 / 2.3263}[result["confidence"]]
        assert result["spread_amount"] > 0
        assert result["cvar"] == pytest.approx(result["amount"] * ratio, rel=1e-4)
