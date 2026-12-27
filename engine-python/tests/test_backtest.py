import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from scipy.stats import chi2_contingency, norm
from test_fixed_income import FakeCurves
from test_option_var import HEADER, FakePrices, _option

from market_risk_engine.api import app, get_curve_provider, get_price_provider
from market_risk_engine.backtest import exception_peak, independence_test, kupiec_test

STOCK, FUND = "ACAO,AAA,500,40,,,,,,\n", "FII,BBB,100,100,,,,,,\n"
LTN = "RENDA_FIXA,LTN2029,100,770,2029-01-01,,,,,\n"


@pytest.fixture
def market():
    def build(days):
        curves = FakeCurves(days)
        curves.stocks = FakePrices(curves.dates)
        app.dependency_overrides[get_curve_provider] = lambda: curves
        app.dependency_overrides[get_price_provider] = lambda: curves.stocks
        return curves

    yield build
    app.dependency_overrides.clear()


def _post(rows, **extra):
    return TestClient(app).post("/portfolio/backtest", json={"csv": HEADER + rows, **extra})


@pytest.mark.parametrize(
    ("days", "exceptions", "confidence", "statistic", "assessment"),
    [
        # contas refeitas a mao: -2 ln[(1-p)^(n-x) p^x] + 2 ln[(1-x/n)^(n-x) (x/n)^x]
        (250, 0, 0.99, 5.0252, "overestimates_risk"),
        (250, 1, 0.99, 1.1765, "compatible"),
        (250, 6, 0.99, 3.5554, "compatible"),
        (250, 7, 0.99, 5.4970, "underestimates_risk"),
        (100, 5, 0.95, 0.0, "compatible"),
        (100, 100, 0.95, 599.1465, "underestimates_risk"),
    ],
)
def test_kupiec_known_values(days, exceptions, confidence, statistic, assessment):
    result = kupiec_test(days, exceptions, confidence)
    assert result.statistic == pytest.approx(statistic, abs=1e-3)
    assert result.assessment == assessment
    assert (result.p_value < 0.05) == (statistic > 3.8415)


def test_kupiec_rejects_a_correct_model_about_five_percent_of_the_time():
    rng = np.random.default_rng(0)
    exceptions = rng.binomial(1000, 0.05, 4000)
    rejected = [kupiec_test(1000, int(x), 0.95).p_value < 0.05 for x in exceptions]
    assert np.mean(rejected) == pytest.approx(0.05, abs=0.015)


@pytest.mark.parametrize(("days", "exceptions"), [(0, 0), (10, 11), (10, -1)])
def test_kupiec_rejects_impossible_counts(days, exceptions):
    with pytest.raises(ValueError):
        kupiec_test(days, exceptions, 0.95)


def _hits(days, *positions):
    hits = np.zeros(days, dtype=bool)
    hits[list(positions)] = True
    return hits


@pytest.mark.parametrize(
    ("positions", "statistic", "assessment"),
    [
        # contagens a mao, em 250 dias (249 pares):
        # 4 seguidas: 245 calmos com 1 excecao, 4 dias de excecao com 3 repeticoes
        ((100, 101, 102, 103), 23.4876, "clustered"),
        # 4 separadas: 245 calmos com 4, 4 de excecao sem repeticao
        ((10, 80, 150, 220), 0.1306, "not_clustered"),
        # proximas, mas nunca em dias seguidos: o teste nao ve
        ((100, 102, 104, 106), 0.1306, "not_clustered"),
    ],
)
def test_independence_known_values(positions, statistic, assessment):
    result = independence_test(_hits(250, *positions))
    assert result.statistic == pytest.approx(statistic, abs=1e-3)
    assert result.assessment == assessment


def test_independence_matches_the_scipy_g_test():
    rng = np.random.default_rng(1)
    for _ in range(50):
        hits = rng.random(500) < 0.1
        pairs = np.zeros((2, 2))
        np.add.at(pairs, (hits[:-1].astype(int), hits[1:].astype(int)), 1)
        reference = chi2_contingency(pairs, correction=False, lambda_="log-likelihood")
        result = independence_test(hits)
        assert (result.statistic, result.p_value) == pytest.approx(
            (reference.statistic, reference.pvalue)
        )


@pytest.mark.parametrize("hits", [_hits(250), _hits(250, 9), np.ones(100, dtype=bool)])
def test_independence_needs_something_to_compare(hits):
    result = independence_test(hits)
    assert (result.statistic, result.p_value, result.assessment) == (None, None, "insufficient")


def test_exceptions_that_avoid_each_other_are_not_clustered():
    result = independence_test(np.arange(200) % 2 == 0)
    assert result.p_value < 0.05
    assert result.assessment == "not_clustered"


def test_independence_accepts_a_correct_model_and_finds_a_dependent_one():
    rng = np.random.default_rng(0)
    draws = rng.random((2000, 1000))
    fair = [independence_test(row < 0.05).assessment == "clustered" for row in draws]
    assert np.mean(fair) < 0.07
    # depois de uma excecao, a chance da seguinte sobe de 5% para 40%
    found = []
    for row in draws[:200]:
        hits, last = np.zeros(1000, dtype=bool), False
        for i, draw in enumerate(row):
            hits[i] = last = draw < (0.4 if last else 0.05)
        found.append(independence_test(hits).assessment == "clustered")
    assert np.mean(found) > 0.95


def test_peak_finds_the_busiest_twenty_days():
    days = pd.bdate_range("2026-01-01", periods=250)
    peak = exception_peak(_hits(250, 5, 100, 110, 119, 120, 200), days)
    # do 100 ao 119 sao 20 pregoes, sem o 120; do 110 ao 120 tambem cabem tres, e e mais recente
    assert (peak.start, peak.end, peak.exceptions) == (days[110].date(), days[120].date(), 3)
    # nenhuma, uma so ou duas distantes: nao ha concentracao
    for positions in ((), (5,), (5, 100)):
        assert exception_peak(_hits(250, *positions), days) is None


def test_peak_counts_the_twentieth_day_and_not_the_next():
    days = pd.bdate_range("2026-01-01", periods=60)
    assert exception_peak(_hits(60, 10, 29), days).exceptions == 2
    assert exception_peak(_hits(60, 10, 30), days) is None


def test_a_smaller_gain_is_not_an_exception(market):
    # so ha ganhos: o quantil das perdas e negativo, e o VaR vale zero
    curves = market(300)
    growth = np.where(np.arange(300) % 50 == 49, 1.0001, 1.001)
    prices = pd.DataFrame({"AAA": 40 * growth.cumprod()}, index=curves.dates)
    body = _post(STOCK, prices_csv=prices.rename_axis("date").to_csv()).json()
    historical = [item for item in body["results"] if item["method"] == "historical"]
    assert [item["exceptions"] for item in historical] == [0, 0]
    assert {limit for item in historical for limit in item["var"]} == {0.0}


def test_backtest_matches_day_by_day_calculation(market):
    fake = market(501)
    body = _post(STOCK + FUND).json()
    prices = fake.stocks.prices
    returns = prices.to_numpy()[1:] / prices.to_numpy()[:-1] - 1
    losses = -(returns @ [500 * 40, 100 * 100])
    dates = [str(d.date()) for d in prices.index[1:]]
    assert (body["observations"], body["window"]) == (250, 250)
    assert (body["start"], body["end"]) == (dates[250], dates[-1])

    expected = []
    for method in ("historical", "parametric"):
        for confidence in (0.95, 0.99):
            for i in range(250, 500):
                # so os 250 dias anteriores, sem o proprio dia
                window = losses[i - 250 : i]
                limit = (
                    np.quantile(window, confidence)
                    if method == "historical"
                    else norm.ppf(confidence) * np.std(window, ddof=1)
                )
                if losses[i] > limit:
                    expected.append((dates[i], method, confidence, losses[i], limit))
    found = [
        (e["day"], e["method"], e["confidence"], e["loss"], e["var"]) for e in body["exceptions"]
    ]
    assert [f[:3] for f in found] == [e[:3] for e in expected]
    assert [f[3:] for f in found] == [pytest.approx(e[3:]) for e in expected]
    for item in body["results"]:
        case = (item["method"], item["confidence"])
        assert item["exceptions"] == sum(e[1:3] == case for e in expected)
        assert item["expected"] == pytest.approx(250 * (1 - item["confidence"]))
        assert item["peak"] is None or 2 <= item["peak"]["exceptions"] <= item["exceptions"]
        assert item["independence"]["assessment"] in ("clustered", "not_clustered")


def test_sudden_crisis_shows_that_the_var_was_too_low(market):
    fake = market(501)
    returns = fake.stocks.prices.pct_change()
    returns.iloc[-250:] *= 3
    fake.stocks.prices = (1 + returns.fillna(0)).cumprod() * 40
    items = _post(STOCK).json()["results"]
    assert {i["kupiec"]["assessment"] for i in items} == {"underestimates_risk"}


def test_short_option_breaks_the_linear_var_more_often(market):
    # vendida em call e put: perde nos dois sentidos, o que a delta nao ve
    fake = market(501)
    fake.pre[:] = fake.di[:] = 0.14
    body = _post(_option("CALL1", -1000, 3.7, "CALL") + _option("PUT1", -1000, 3, "PUT")).json()
    verdicts = {(i["method"], i["confidence"]): i["kupiec"]["assessment"] for i in body["results"]}
    assert verdicts["historical", 0.95] == "compatible"
    assert verdicts["parametric", 0.95] == "underestimates_risk"


def test_all_sources_together_and_shorter_history(market):
    market(248)
    body = _post(STOCK + FUND + LTN + _option("CALL1", -100, 3.7, "CALL")).json()
    # um ano de dados: metade para a janela, metade para o teste
    assert (body["window"], body["observations"]) == (123, 124)
    assert len(body["results"]) == 4


def test_too_little_history_is_explained(market):
    market(180)
    resp = _post(STOCK)
    assert resp.status_code == 422
    assert resp.json()["detail"] == (
        "historico insuficiente para o backtest: 179 dias (minimo 200)"
    )


def test_uses_user_prices_and_reports_errors(market):
    market(300)
    days = pd.bdate_range(end="2026-12-23", periods=300)
    text = "date,VALE3\n" + "".join(f"{d:%Y-%m-%d},{60 + i % 7}\n" for i, d in enumerate(days))
    assert _post("ACAO,VALE3,100,60,,,,,,\n", prices_csv=text).status_code == 200
    assert _post(STOCK, prices_csv="x").status_code == 422
    assert _post("ACAO,AAA,0,0,,,,,,\n").status_code == 422


def test_daily_series_reproduces_the_exceptions(market):
    market(500)
    body = _post("ACAO,AAA,100,10\n").json()
    assert len(body["daily"]) == body["observations"]
    rebuilt = [
        (d["day"], item["method"], item["confidence"], pytest.approx(-d["pnl"]), pytest.approx(var))
        for item in body["results"]
        for d, var in zip(body["daily"], item["var"], strict=True)
        if -d["pnl"] > var
    ]
    keys = ("day", "method", "confidence", "loss", "var")
    assert rebuilt == [tuple(e[k] for k in keys) for e in body["exceptions"]]
    assert rebuilt
