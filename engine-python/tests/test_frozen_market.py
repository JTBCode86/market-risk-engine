import socket
from datetime import date
from io import StringIO

import pytest
from frozen_market import AS_OF, frozen_sources
from reference import EXAMPLE, PUBLIC, PUBLIC_PRICES, fictitious_prices

from market_risk_engine.backtest import compute_backtest
from market_risk_engine.credit_marking import SpreadSource
from market_risk_engine.income import compute_income
from market_risk_engine.portfolio import Portfolio
from market_risk_engine.stress import compute_stress
from market_risk_engine.var_report import compute_var_report
from market_risk_engine.wealth import compute_wealth

pytestmark = pytest.mark.usefixtures("no_network")


def test_the_example_portfolio_is_calculated_without_the_internet(tmp_path):
    sources = frozen_sources(tmp_path)
    with EXAMPLE.open(encoding="utf-8-sig") as file:
        portfolio = Portfolio.from_csv(file)
    var = compute_var_report(portfolio, sources, AS_OF)
    backtest = compute_backtest(portfolio, sources, AS_OF)
    wealth = compute_wealth(portfolio, sources, AS_OF, months=24, monthly=1000)
    assert (var.end, backtest.end, wealth.end) == (AS_OF, AS_OF, AS_OF)
    assert compute_stress(portfolio, sources, AS_OF).scenarios
    assert compute_income(portfolio, sources, AS_OF).demo == ["DEMO11", "DEMO3", "DEMO4"]


def test_real_codes_use_the_public_data(tmp_path):


    sources = frozen_sources(tmp_path, fictitious_prices(PUBLIC_PRICES))
    portfolio = Portfolio.from_csv(StringIO(PUBLIC))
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
