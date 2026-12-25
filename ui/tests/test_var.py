import pytest
from conftest import run

from charts import value_bars
from var_report import contribution_table, contribution_view, pick

PAGE = "views/var.py"
METHODS = ("historical", "parametric", "monte_carlo")
CASES = [(m, c, d) for m in METHODS for c in (0.95, 0.99) for d in (1, 10)]


def amount(method, confidence, days):
    """Um valor diferente para cada caso, para uma troca de filtro aparecer."""
    return 100.0 * (METHODS.index(method) + 1) + confidence * 10 + days


def contribution(ticker="DEMO3", component=60.0, share=0.6, maturity=None, **changes):
    return {
        "ticker": ticker, "asset_class": "ACAO", "maturity": maturity, "exposure": 1000.0,
        "method": "parametric", "confidence": 0.99, "horizon_days": 1,
        "marginal": component / 1000, "component": component, "share": share,
    } | changes  # fmt: skip


def report(diversification=5.0, positions=2):
    results, by_class, contributions = [], [], []
    for method, confidence, days in CASES:
        case = {"method": method, "confidence": confidence, "horizon_days": days}
        value = amount(method, confidence, days)
        results.append(
            case | {"amount": value, "pct": 0.0123, "cvar": value * 2}
            | {"diversification": diversification}
        )  # fmt: skip
        by_class += [
            case | {"asset_class": "FII", "amount": 5.0},
            case | {"asset_class": "ACAO", "amount": value},
        ]
        if method != "historical":
            contributions += [contribution(f"A{i}", 10.0 - i, **case) for i in range(positions)]
    return {
        "observations": 246, "start": "2025-12-29", "end": "2026-12-23",
        "results": results, "by_class": by_class, "contributions": contributions,
    }  # fmt: skip


def test_without_a_calculation_says_what_to_do():
    assert "Envie a sua carteira" in run(PAGE).info[0].value


def test_starts_at_the_historical_99_in_one_day():
    app = run(PAGE, report=report())
    assert app.metric[0].value == "110,90"
    assert app.metric[1].value == "1,23%"
    assert app.metric[2].value == "221,80"
    assert "29/12/2025 a 23/12/2026" in app.caption[1].value
    assert len(app.dataframe[0].value) == 3


def test_filters_change_every_part():
    app = run(PAGE, report=report())
    app.radio[0].set_value("monte_carlo")
    app.radio[1].set_value(0.95)
    app.radio[2].set_value(10).run()
    assert not app.exception
    assert app.metric[0].value == "319,50"
    assert app.dataframe[0].value["VaR (R$)"].tolist() == [119.5, 219.5, 319.5]
    assert "R$ 324,50" in app.caption[2].value
    assert "10 dias" in app.markdown[0].value
    assert not app.info


def test_says_that_the_historical_method_has_no_contribution():
    assert "paramétrico" in run(PAGE, report=report()).info[0].value


@pytest.mark.parametrize(("gain", "text"), [(5.0, "a menos"), (-5.0, "a mais")])
def test_explains_the_diversification_in_both_directions(gain, text):
    caption = run(PAGE, report=report(gain)).caption[2].value
    assert f"R$ 5,00 {text}" in caption


def test_the_chart_is_cut_but_the_table_is_not():
    app = run(PAGE, report=report(positions=20))
    assert "15 que mais pesam" in app.caption[3].value
    assert len(app.dataframe[1].value) == 20


def test_contributions_go_from_the_riskiest_to_the_best_hedge():
    items = [
        contribution("PUT", -20.0, -0.2, asset_class="OPCAO"),
        contribution("CDB", 30.0, 0.3, "2029-06-15"),
        contribution("CDB", 90.0, 0.9, "2028-06-15"),
    ]
    table = contribution_table(items)
    assert table["ativo"].tolist() == ["CDB 15/06/2028", "CDB 15/06/2029", "PUT"]
    assert table["texto"].tolist()[2] == "-R$ 20,00 (-20,0%)"
    assert "-0,0200" in contribution_view(table).to_html()
    domain = value_bars(table, "ativo", "component", "texto", "Ativo").to_dict()["layer"][0]
    assert domain["encoding"]["x"]["scale"]["domain"][0] == -20


def test_pick_keeps_only_the_chosen_case():
    assert len(pick(report()["results"], 0.99, 1)) == 3
    assert len(pick(report()["results"], 0.99, 1, "historical")) == 1
