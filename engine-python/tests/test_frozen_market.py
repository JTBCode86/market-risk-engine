import socket
from datetime import date
from io import StringIO
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from frozen_market import AS_OF, frozen_sources

from market_risk_engine.backtest import compute_backtest
from market_risk_engine.credit_marking import SpreadSource
from market_risk_engine.income import compute_income
from market_risk_engine.portfolio import Portfolio
from market_risk_engine.stress import compute_stress
from market_risk_engine.var_report import compute_var_report
from market_risk_engine.wealth import compute_wealth

EXAMPLE = Path(__file__).parents[2] / "examples" / "carteira_demo.csv"
# os contratos sao ficticios: so o codigo da debenture e os dos FIIs existem
PUBLIC = """asset_type,ticker,quantity,price,maturity,rate,index,nominal,coupon_months
ACAO,ABCD3,500,40,,,,,
FII,HGLG11,10,160,,,,,
FII,RBVA11,100,9,,,,,
DEBENTURE,CPLDA1,20,1000,2030-12-15,0.012,CDI+,1000,6
"""


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("o teste tentou acessar a internet")

    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)


def _portfolio(source):
    return Portfolio.from_csv(source)


def _prices() -> str:
    days = pd.bdate_range(end=AS_OF, periods=560)
    steps = np.random.default_rng(1).normal(0, 0.01, (len(days), 3))
    prices = pd.DataFrame(
        [40, 160, 9] * np.exp(steps.cumsum(axis=0)),
        index=days.strftime("%Y-%m-%d"),
        columns=["ABCD3", "HGLG11", "RBVA11"],
    )
    return prices.rename_axis("date").to_csv()


def test_the_example_portfolio_is_calculated_without_the_internet(tmp_path):
    sources = frozen_sources(tmp_path)
    with EXAMPLE.open(encoding="utf-8-sig") as file:
        portfolio = _portfolio(file)
    var = compute_var_report(portfolio, sources, AS_OF)
    backtest = compute_backtest(portfolio, sources, AS_OF)
    wealth = compute_wealth(portfolio, sources, AS_OF, months=24, monthly=1000)
    assert (var.end, backtest.end, wealth.end) == (AS_OF, AS_OF, AS_OF)
    assert compute_stress(portfolio, sources, AS_OF).scenarios
    assert compute_income(portfolio, sources, AS_OF).demo == ["DEMO11"]


def test_real_codes_use_the_public_data(tmp_path):


    sources = frozen_sources(tmp_path, _prices())
    portfolio = _portfolio(StringIO(PUBLIC))
    (credit,) = compute_var_report(portfolio, sources, AS_OF).credit
    assert credit.spread_source is SpreadSource.CVM
    income = compute_income(portfolio, sources, AS_OF, months=24)
    # a divisao das cotas do RBVA11
    assert ("RBVA11", date(2025, 5, 1)) in [(d.ticker, d.month) for d in income.discarded]
    assert {f.ticker for f in income.funds if f.income} == {"HGLG11", "RBVA11"}
    wealth = compute_wealth(portfolio, sources, AS_OF, months=24, csv_adjusted=False)
    assert {item.ticker for item in wealth.income_added} == {"HGLG11", "RBVA11"}
    (beta,) = compute_stress(portfolio, sources, AS_OF).betas
    assert (beta.ticker, beta.market, beta.end) == ("ABCD3", "funds", AS_OF)


def test_the_curves_end_on_the_frozen_day(tmp_path):
    curves = frozen_sources(tmp_path).curves
    assert curves.get_curves(AS_OF).ref_date == AS_OF
    # nem o recorte nem o calculo podem depender do que saiu depois
    assert curves.get_curves(date(2026, 12, 31)).ref_date == AS_OF


def test_the_internet_is_blocked():
    with pytest.raises(AssertionError, match="internet"):
        socket.create_connection(("example.com", 80))
