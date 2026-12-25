import pytest
from conftest import run

from daily_charts import BEYOND, WITHIN, daily_chart, daily_table, histogram, histogram_table
from stress_report import scenario_table, shocks_view

PORTFOLIO = {"payload": {"csv": "x"}, "summary": {}}
DAILY = [
    {"day": f"2026-01-{day:02d}", "pnl": pnl}
    for day, pnl in enumerate([10.0, -50.0, 20.0, -200.0, 5.0], start=1)
]
STRESS = {
    "scenarios": [
        {
            "scenario": {
                "name": name, "stocks": -0.3, "funds": 0.1, "nominal_rates": 0.025,
                "real_rates": 0.0, "spread": -0.005, "volatility": 0.5,
            },
            "pnl": -1500.0, "pct": -0.15,
            "by_class": [{"asset_class": "ACAO", "pnl": -1500.0}],
        }
        for name in ("market_crisis", "minha crise")
    ],
    "worst_days": [
        {"day": "2026-10-26", "pnl": -90.0, "pct": -0.009,
         "by_class": [{"asset_class": "ACAO", "pnl": -90.0}]},
    ],
}  # fmt: skip


def backtest(assessment="compatible"):
    return {
        "start": "2026-01-01", "end": "2026-01-05", "observations": 5, "window": 250,
        "daily": DAILY,
        "results": [
            {"method": method, "confidence": confidence, "exceptions": exceptions, "expected": 0.05,
             "kupiec": {"p_value": 0.27, "assessment": assessment}, "var": [var] * 5}
            for method, confidence, var, exceptions in (
                ("historical", 0.95, 40.0, 2), ("historical", 0.99, 100.0, 1),
                ("parametric", 0.95, 45.0, 2), ("parametric", 0.99, 300.0, 0),
            )
        ],
    }  # fmt: skip


def report(spread=0.0):
    results = [
        {"method": "historical", "confidence": c, "horizon_days": 1, "amount": var + spread,
         "market_amount": var, "market_cvar": cvar, "spread_amount": spread}
        for c, var, cvar in ((0.95, 40.0, 125.0), (0.99, 100.0, 200.0))
    ]  # fmt: skip
    return {"daily": DAILY, "results": results}


def test_histogram_counts_every_day_once_and_splits_at_the_var():
    # 49 e 51 caem na mesma faixa, e o VaR passa entre elas
    table = histogram_table([-51.0, -49.0, 0.0, 1000.0], 50.0)
    assert table["dias"].sum() == 4
    assert table[table["grupo"] == BEYOND]["dias"].sum() == 1
    split = table[table["de"] < -45]
    assert split["grupo"].tolist() == [WITHIN, BEYOND]
    assert split[["base", "topo"]].to_numpy().tolist() == [[0, 1], [1, 2]]
    assert histogram(table, 50.0, 51.0).to_dict()


def test_a_portfolio_that_never_moves_still_has_a_chart():
    table = histogram_table([0.0] * 5, 0.0)
    assert table["dias"].tolist() == [5] and table["grupo"].tolist() == [WITHIN]


def test_a_loss_equal_to_the_var_is_not_an_exception():
    table = daily_table(DAILY, [50.0] * 5)
    assert (table["grupo"] == BEYOND).tolist() == [False, False, False, True, False]
    assert len(daily_chart(table).to_dict()["layer"]) == 3
    assert "layer" not in daily_chart(daily_table(DAILY)).to_dict()


def test_returns_page_follows_the_confidence():
    app = run("views/retornos.py", report=report())
    assert "1 de 5 dias" in app.markdown[0].value and "R$ 200,00" in app.markdown[0].value
    app.radio[0].set_value(0.95).run()
    assert "2 de 5 dias" in app.markdown[0].value
    assert len(app.caption) == 2


def test_returns_page_explains_the_credit_difference():
    app = run("views/retornos.py", report=report(spread=30.0))
    assert "R$ 130,00 porque soma R$ 30,00" in app.caption[2].value


def test_returns_page_without_a_calculation():
    assert "Envie a sua carteira" in run("views/retornos.py").info[0].value


def test_scenarios_in_portuguese_keep_the_names_of_the_user():
    assert scenario_table(STRESS["scenarios"])["nome"].tolist() == [
        "Crise de mercado",
        "minha crise",
    ]
    assert shocks_view(STRESS["scenarios"]).iloc[0].tolist() == [
        "Crise de mercado", "-30,0%", "+10,0%", "+2,5 p.p.", "0,0 p.p.", "-0,5 p.p.", "+50,0%",
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("page", "operation", "answer"),
    [("views/stress.py", "stress", STRESS), ("views/backtesting.py", "backtest", backtest())],
)
def test_calculates_only_when_asked(api, page, operation, answer):
    assert "Envie a sua carteira" in run(page).info[0].value
    app = run(page, portfolio_file=PORTFOLIO)
    assert not api.calls
    api.answers[f"portfolio/{operation}"] = (502, {"detail": "sem precos"})
    app.button[0].click().run()
    assert app.error[0].value == "sem precos"
    api.answers[f"portfolio/{operation}"] = answer
    app.button[0].click().run()
    assert not app.exception and not app.error
    assert api.sent(f"portfolio/{operation}") == [{"csv": "x"}] * 2
    assert app.session_state[operation] == answer
    app.run()
    assert len(api.calls) == 2


def test_stress_page_without_losses():
    app = run("views/stress.py", portfolio_file=PORTFOLIO, stress=STRESS | {"worst_days": []})
    assert "não teria perdido" in app.info[0].value


def test_backtest_page_follows_the_filters():
    app = run("views/backtesting.py", portfolio_file=PORTFOLIO, backtest=backtest())
    assert [m.value for m in app.metric] == ["1", "0,1", "27,0%"]
    assert len(app.dataframe[0].value) == 1
    app.radio[0].set_value("parametric").run()
    assert app.metric[0].value == "0" and len(app.dataframe[0].value) == 0


@pytest.mark.parametrize(
    ("assessment", "kind"),
    [("compatible", "success"), ("underestimates_risk", "error"), ("overestimates_risk", "warning")],
)
def test_backtest_verdict(assessment, kind):
    app = run("views/backtesting.py", portfolio_file=PORTFOLIO, backtest=backtest(assessment))
    assert len(getattr(app, kind)) == 1
