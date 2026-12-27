import pytest
from conftest import run

from income_charts import INCOME, RETURNED, income_table

PORTFOLIO = {"payload": {"csv": "x"}, "name": "Minha", "summary": {}}
MONTHS = [
    {"month": "2025-12-01", "income": 100.0, "amortization": 0.0},
    {"month": "2026-01-01", "income": 110.0, "amortization": 50.0},
]
FUND = {
    "ticker": "HGLG11", "name": "Fundo", "quantity": 100.0, "market_value": 16000.0,
    "income": 210.0, "amortization": 50.0, "income_per_unit": 2.1, "income_yield": 0.013125,
    "paid_months": 2,
}  # fmt: skip
RESULT = {
    "start": "2025-12-01", "end": "2026-01-01", "months": 2, "income": 210.0,
    "amortization": 50.0, "market_value": 16000.0, "income_yield": 0.013125, "by_month": MONTHS,
    "by_year": MONTHS, "funds": [FUND], "discarded": [], "not_found": [], "demo": [],
    "excluded": [],
}  # fmt: skip


def page(**changes):
    return run("views/renda.py", portfolio_file=PORTFOLIO, income=RESULT | changes)


def test_calculates_only_when_asked(api):
    assert "Envie a sua carteira" in run("views/renda.py").info[0].value
    app = run("views/renda.py", portfolio_file=PORTFOLIO)
    assert not api.calls
    app.selectbox[0].set_value(24)
    api.answers["portfolio/income"] = RESULT
    app.button[0].click().run()
    assert not app.exception
    assert api.sent("portfolio/income") == [{"csv": "x", "months": 24}]


def test_shows_income_and_amortization_apart():
    app = page()
    assert [m.value for m in app.metric] == ["R$ 210,00", "R$ 105,00", "R$ 50,00"]
    assert "De 12/2025 a 01/2026" in app.caption[1].value
    fund = app.dataframe[0].value.iloc[0]
    assert (fund["Renda por cota"], fund["Meses com renda"]) == ("R$ 2,10", "2 de 2")
    assert app.dataframe[1].value["Ano"].tolist() == ["2025", "2026"]
    assert not app.warning and not app.info


@pytest.mark.parametrize(
    ("changes", "kind", "text"),
    [
        ({"demo": ["DEMO11"]}, "info", "Renda fictícia"),
        ({"not_found": ["ZZZZ11"], "funds": []}, "warning", "ZZZZ11"),
        (
            {"discarded": [{"ticker": "A", "month": "2026-01-01", "reason": "negative"}]},
            "warning",
            "1 mês ficou",
        ),
        (
            {"discarded": [{"ticker": "A", "month": "2026-01-01", "reason": "missing"}] * 2},
            "warning",
            "2 meses ficaram",
        ),
    ],
)
def test_says_what_is_missing(changes, kind, text):
    app = page(**changes)
    assert text in getattr(app, kind)[0].value
    assert bool(app.metric) == bool((RESULT | changes)["funds"])


def test_a_fund_without_value_has_no_percentage():
    app = page(income_yield=None, funds=[FUND | {"income_yield": None}])
    assert app.dataframe[0].value["Sobre o valor atual"].tolist() == ["-"]
    assert not any("equivale" in m.value for m in app.markdown)


def test_the_chart_only_names_the_amortization_when_there_is_one():
    assert income_table(MONTHS)["tipo"].unique().tolist() == [INCOME, RETURNED]
    assert income_table(MONTHS[:1])["tipo"].unique().tolist() == [INCOME]
    assert income_table(MONTHS)["mes"].tolist()[:2] == ["12/2025", "01/2026"]
