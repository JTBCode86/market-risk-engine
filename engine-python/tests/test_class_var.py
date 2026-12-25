import math

import numpy as np
import pandas as pd
import pytest
from scipy.stats import norm
from test_option_var import _option, _post, market  # noqa: F401

from market_risk_engine.class_var import class_exposures, class_var, split_by_class
from market_risk_engine.portfolio import AssetType, Portfolio, Position
from market_risk_engine.portfolio_var import portfolio_parametric_var

STOCK, FUND = "ACAO,AAA,500,40,,,,,,\n", "FII,BBB,100,100,,,,,,\n"
LTN = "RENDA_FIXA,LTN2029,100,770,2029-01-01,,,,,\n"


def _items(body):
    return {
        (i["asset_class"], i["method"], i["confidence"], i["horizon_days"]): i
        for i in body["by_class"]
    }


def test_each_class_matches_independent_calculation(market):  # noqa: F811
    body = _post(STOCK + FUND + "ACAO,BBB,50,100,,,,,,\n").json()
    assert body["classes"] == [
        {"asset_class": "ACAO", "market_value": 25000, "gross_exposure": 25000},
        {"asset_class": "FII", "market_value": 10000, "gross_exposure": 10000},
    ]
    prices = market.stocks.prices.to_numpy()
    returns = prices[1:] / prices[:-1] - 1
    pnl = {"ACAO": returns @ [500 * 40, 50 * 100], "FII": returns @ [0, 100 * 100]}
    items = _items(body)
    assert len(items) == len(body["by_class"]) == 2 * 12
    for (name, method, confidence, h), item in items.items():
        normal = norm.ppf(confidence) * pnl[name].std(ddof=1)
        daily = np.quantile(-pnl[name], confidence) if method == "historical" else normal
        rel = 0.03 if method == "monte_carlo" else 1e-6
        assert item["amount"] == pytest.approx(daily * math.sqrt(h), rel=rel)
        assert item["pct"] == pytest.approx(item["amount"] / {"ACAO": 25000, "FII": 10000}[name])


def test_diversification_is_the_sum_of_classes_minus_the_total(market):  # noqa: F811
    body = _post(STOCK + FUND + LTN + _option("CALL1", -100, 3, "CALL")).json()
    assert [c["asset_class"] for c in body["classes"]] == ["ACAO", "FII", "OPCAO", "RENDA_FIXA"]
    for result in body["results"]:
        case = tuple(result[k] for k in ("method", "confidence", "horizon_days"))
        alone = sum(i["amount"] for key, i in _items(body).items() if key[1:] == case)
        assert result["diversification"] == pytest.approx(alone - result["amount"])
        if result["method"] == "parametric":
            assert result["diversification"] > 0


def test_one_class_is_the_whole_portfolio(market):  # noqa: F811
    body = _post(STOCK).json()
    for result, item in zip(body["results"], body["by_class"], strict=True):
        assert item["asset_class"] == "ACAO"
        assert item["amount"] == result["amount"] and item["pct"] == result["pct"]
        assert result["diversification"] == 0


def test_class_that_cancels_out_has_no_risk(market):  # noqa: F811
    body = _post(STOCK + STOCK.replace("500", "-500") + FUND).json()
    assert body["classes"][0] == {"asset_class": "ACAO", "market_value": 0, "gross_exposure": 0}
    stock = [i for i in body["by_class"] if i["asset_class"] == "ACAO"]
    assert len(stock) == 12 and all(i["amount"] == i["pct"] == 0 for i in stock)
    assert all(r["diversification"] == pytest.approx(0) for r in body["results"])


def test_split_keeps_every_position_once_and_in_order():
    positions = [
        Position(asset_type="FII", ticker="F", quantity=1, price=10),
        Position(asset_type="ACAO", ticker="A", quantity=2, price=10),
        Position(asset_type="FII", ticker="G", quantity=3, price=10),
    ]
    parts = split_by_class(Portfolio(positions=positions))
    assert list(parts) == [AssetType.ACAO, AssetType.FII]
    assert [p.ticker for p in parts[AssetType.FII].positions] == ["F", "G"]
    assert [c.gross_exposure for c in class_exposures(Portfolio(positions=positions))] == [20, 40]


def test_opposite_classes_reduce_the_total():
    # as duas classes se protegem: sozinhas tem risco, juntas nao
    portfolio = Portfolio(
        positions=[
            Position(asset_type="ACAO", ticker="A", quantity=1, price=100),
            Position(asset_type="FII", ticker="F", quantity=-1, price=100),
        ]
    )
    moves = np.random.default_rng(1).normal(0, 0.01, 200)
    returns = pd.DataFrame({"A": moves, "F": moves})
    items = class_var(portfolio, {"parametric": {1: returns}}, [], [0.95])
    assert [i.amount for i in items] == pytest.approx([1.645 * moves.std(ddof=1) * 100] * 2, rel=1e-3)
    assert portfolio_parametric_var(portfolio, returns).amount == pytest.approx(0, abs=1e-6)
