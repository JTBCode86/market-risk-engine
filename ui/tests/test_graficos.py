import pytest
from conftest import run

from daily_charts import BEYOND, WITHIN, daily_chart, daily_table, histogram, histogram_table
from stress_report import beta_note, beta_view, scenario_table, shocks_view, stock_betas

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
            "with_beta": {
                "pnl": -2250.0, "pct": -0.225,
                "by_class": [{"asset_class": "ACAO", "pnl": -2250.0}],
            },
        }
        for name in ("market_crisis", "minha crise")
    ],
    "worst_days": [
        {"day": "2026-10-26", "pnl": -90.0, "pct": -0.009,
         "by_class": [{"asset_class": "ACAO", "pnl": -90.0}]},
    ],
    "betas": [
        {"ticker": "DEMO3", "beta": 1.5, "correlation": 0.82, "market": "demo",
         "start": "2025-12-26", "end": "2026-12-23"},
    ],
    "beta_problem": None,
}  # fmt: skip


def backtest(assessment="compatible", clustering="not_clustered", p_value=0.4, peak=None):
    return {
        "start": "2026-01-01", "end": "2026-01-05", "observations": 5, "window": 250,
        "daily": DAILY,
        "results": [
            {"method": method, "confidence": confidence, "exceptions": exceptions, "expected": 0.05,
             "kupiec": {"p_value": 0.27, "assessment": assessment}, "var": [var] * 5,
             "independence": {"p_value": p_value, "assessment": clustering}, "peak": peak}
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


def test_beta_is_compared_with_the_usual_result():
    assert beta_view(STRESS["scenarios"]).data.iloc[0].tolist() == [
        "Crise de mercado", -1500, -2250, -750,
    ]  # fmt: skip
    table = stock_betas(STRESS["betas"] + [STRESS["betas"][0] | {"beta": 4.0}], -0.3)
    assert table.data["Com o mercado em -30,0%"].tolist() == pytest.approx([-0.45, -1])
    assert "-45,0%" in table.to_html()


def test_beta_note_names_the_sources_in_use():
    demo = STRESS["betas"][0]
    assert "CVM" not in beta_note([demo]) and "fictício" in beta_note([demo])
    real = beta_note([demo | {"market": "funds"}])
    assert "CVM" in real and "ODbL" in real and "fictício" not in real
    assert "26/12/2025 a 23/12/2026" in real


def test_stress_page_shows_the_betas_or_why_they_are_missing():
    app = run("views/stress.py", portfolio_file=PORTFOLIO, stress=STRESS)
    title = "E se cada ação cair do seu jeito?"
    assert title in [s.value for s in app.subheader]
    missing = STRESS | {"betas": [], "beta_problem": "indice ainda nao baixado"}
    app = run("views/stress.py", portfolio_file=PORTFOLIO, stress=missing)
    assert "indice ainda nao baixado" in app.info[0].value
    # sem acoes na carteira, a parte do beta nem aparece
    none = missing | {"beta_problem": None}
    app = run("views/stress.py", portfolio_file=PORTFOLIO, stress=none)
    assert not app.exception and title not in [s.value for s in app.subheader]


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


@pytest.mark.parametrize(
    ("clustering", "p_value", "expected"),
    [
        ("clustered", 0.012, "1,2%"),
        ("not_clustered", 0.4, "Não há sinal"),
        ("insufficient", None, "menos de duas"),
    ],
)
def test_backtest_clustering(clustering, p_value, expected):
    result = backtest(clustering=clustering, p_value=p_value)
    app = run("views/backtesting.py", portfolio_file=PORTFOLIO, backtest=result)
    shown = app.warning if clustering == "clustered" else app.markdown
    assert any(expected in item.value for item in shown)
    assert len(app.warning) == (clustering == "clustered")
    assert not any("Maior concentração" in item.value for item in app.markdown)


def test_backtest_shows_where_the_exceptions_concentrate():
    peak = {"start": "2026-10-05", "end": "2026-10-28", "exceptions": 3}
    app = run("views/backtesting.py", portfolio_file=PORTFOLIO, backtest=backtest(peak=peak))
    assert any("de 05/10/2026 a 28/10/2026" in item.value for item in app.markdown)
