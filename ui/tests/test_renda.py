import pytest
from conftest import run

from income_charts import INCOME, RETURNED, STOCKS, income_table

PORTFOLIO = {"payload": {"csv": "x"}, "name": "Minha", "summary": {}}
MONTHS = [
    {"month": "2025-12-01", "income": 100.0, "amortization": 0.0, "stock_income": 0.0},
    {"month": "2026-01-01", "income": 110.0, "amortization": 50.0, "stock_income": 0.0},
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
    "excluded": [], "stock_income": 0.0, "stocks": [], "without_dividends": [],
    "unused_dividends": [],
}  # fmt: skip


STOCK = {
    "ticker": "ABCD3", "quantity": 500.0, "market_value": 20000.0, "income": 585.0, "jcp": 160.0,
    "income_per_unit": 1.17, "income_yield": 0.02925, "payments": 2, "without_payment_date": 1,
}  # fmt: skip
PAID = [MONTHS[0], MONTHS[1] | {"stock_income": 585.0}]
WITH_STOCKS = {"stocks": [STOCK], "stock_income": 585.0, "by_month": PAID, "by_year": PAID}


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
        ({"without_dividends": ["ABCD3"]}, "info", "ABCD3"),
        ({"unused_dividends": ["XXXX4"]}, "warning", "XXXX4"),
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


def test_stocks_have_their_own_numbers():
    app = page(**WITH_STOCKS)
    assert [(m.label, m.value) for m in app.metric] == [
        ("Renda dos FIIs", "R$ 210,00"),
        ("Proventos das ações", "R$ 585,00"),
        ("Média por mês", "R$ 397,50"),
        ("Amortização", "R$ 50,00"),
    ]
    stock = app.dataframe[1].value.iloc[0]
    assert (stock["Proventos"], stock["Parte em JCP"]) == ("R$ 585,00", "R$ 160,00")
    assert any("no mês da data com: 1." in c.value for c in app.caption)
    assert app.dataframe[2].value["Proventos das ações"].tolist() == ["R$ 0,00", "R$ 585,00"]


def test_only_stocks_do_not_mention_the_funds():
    app = page(**WITH_STOCKS, funds=[], income=0.0, amortization=0.0, income_yield=None)
    assert [m.label for m in app.metric] == ["Proventos das ações", "Média por mês"]
    assert app.dataframe[1].value.columns.tolist() == ["Ano", "Proventos das ações"]
    assert not any("CVM" in c.value for c in app.caption)


def test_the_file_model_has_the_two_formats():
    app = run("views/renda.py", portfolio_file=PORTFOLIO)
    assert app.code[0].value.splitlines()[1] == "ABCD3,DIVIDENDO,2026-04-20,2026-05-10,0.85"
    assert app.download_button[0].label == "Modelo para o Excel em português"


def test_a_fund_without_value_has_no_percentage():
    app = page(income_yield=None, funds=[FUND | {"income_yield": None}])
    assert app.dataframe[0].value["Sobre o valor atual"].tolist() == ["-"]
    assert not any("equivale" in m.value for m in app.markdown)


def test_the_chart_only_names_the_amortization_when_there_is_one():
    assert income_table(MONTHS)["tipo"].unique().tolist() == [INCOME, RETURNED]
    assert income_table(MONTHS[:1])["tipo"].unique().tolist() == [INCOME]
    both = income_table([PAID[1] | {"amortization": 0.0}])
    assert both["tipo"].unique().tolist() == [INCOME, STOCKS]
    empty = [MONTHS[0] | {"income": 0.0}]
    assert income_table(empty)["tipo"].unique().tolist() == [INCOME]
    assert income_table(MONTHS)["mes"].tolist()[:2] == ["12/2025", "01/2026"]
