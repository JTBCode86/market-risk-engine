import pytest
from conftest import position, run
from test_var import report

from compare_report import SAME, class_changes, difference, position_changes, share_difference

PAGE = "views/comparar.py"
SAVED = {"id": 7, "name": "Outra", "csv": "salvo", "prices_csv": "precos", "updated_at": "x"}


def var(value, start="2025-12-29", scale=1.0):
    result = report() | {"market_value": value, "gross_exposure": value, "start": start}
    for item in result["results"] + result["by_class"]:
        item["amount"] *= scale
    return result


def portfolio(original="antes"):
    summary = {"positions": 1, "market_value": 500.0, "items": [position(quantity=5.0)]}
    return {"payload": {"csv": "x"}, "name": "Minha", "summary": summary, "original": original}


def click(app):
    app.button[0].click().run()
    assert not app.exception
    return app


def test_compares_with_the_portfolio_before_the_edit(api):
    api.answers["portfolio/var"] = var(1000.0)
    app = click(run(PAGE, portfolio_file=portfolio(), report=var(500.0, scale=0.5)))
    # a atual ja estava calculada; sem nome, a outra nao entra no historico
    assert api.sent("portfolio/var") == [{"csv": "antes"}]
    assert app.metric[0].value == "500,00" and app.metric[0].delta == "-R$ 500,00 (-50,0%)"
    assert app.metric[1].value == "55,45" and app.metric[1].delta == "-R$ 55,45 (-50,0%)"
    assert app.metric[2].delta == SAME
    assert app.dataframe[0].value["Antes da edição"].tolist()[2] == "R$ 110,90"
    assert app.dataframe[2].value["Detalhe"].tolist() == ["Quantidade: 10 → 5"]
    assert not app.warning
    app.radio[1].set_value(0.95).run()
    assert app.metric[1].value == "55,25"


def test_compares_with_a_saved_portfolio_and_its_prices(api):
    api.answers["portfolios/7"] = SAVED
    api.answers["portfolio/var"] = var(1000.0, start="2026-02-01")
    app = run(PAGE, portfolio_file=portfolio(None), saved_ids={"Outra": 7, "Minha": 8})
    app.session_state["opened"] = {"id": 8}
    app.run()
    assert app.selectbox[0].options == ["Outra (salva)"]
    click(app)
    assert api.sent("portfolio/var") == [{"csv": "salvo", "prices_csv": "precos"}, {"csv": "x"}]
    assert "report" not in app.session_state
    assert not app.warning
    assert "Outra (salva)" in app.dataframe[0].value


def test_warns_when_the_days_are_not_the_same(api):
    api.answers["portfolio/var"] = var(1000.0, start="2026-02-01")
    app = click(run(PAGE, portfolio_file=portfolio(), report=var(500.0)))
    assert "mesmos dias" in app.warning[0].value


def test_another_choice_hides_the_previous_result(api):
    api.answers["portfolio/var"] = var(1000.0)
    state = {"portfolio_file": portfolio(), "saved_ids": {"Outra": 7}}
    app = click(run(PAGE, **state))
    assert app.metric
    app.selectbox[0].set_value(7).run()
    assert not app.metric and not app.exception


def test_says_what_is_missing_to_compare():
    app = run(PAGE, portfolio_file=portfolio(None))
    assert "Falta uma carteira" in app.info[0].value and not app.button


def test_an_error_is_explained(api):
    api.answers["portfolio/var"] = (502, {"detail": "sem precos"})
    app = click(run(PAGE, portfolio_file=portfolio()))
    assert app.error[0].value == "sem precos" and "comparison" not in app.session_state


def test_the_edit_keeps_what_was_there_before(api):
    app = run(edited="novo")
    app.sidebar.file_uploader[0].upload("c.csv", b"antigo", "text/csv")
    app.session_state["edited"] = "novo"
    app.run()
    # enviar outro arquivo descarta a edicao
    assert app.session_state["portfolio_file"]["original"] is None
    app.session_state["edited"] = "novo"
    app.session_state["comparison"] = {"de": "antes"}
    app.run()
    current = app.session_state["portfolio_file"]
    assert (current["payload"]["csv"], current["original"]) == ("novo", "antigo")
    assert "comparison" not in app.session_state


@pytest.mark.parametrize(
    ("base", "current", "text"),
    [
        (100.0, 150.0, "+R$ 50,00 (+50,0%)"),
        (-100.0, -150.0, "-R$ 50,00 (-50,0%)"),
        (0.0, 5.0, "+R$ 5,00"),
        (5.0, 5.001, SAME),
    ],
)
def test_difference(base, current, text):
    assert difference(base, current) == text


def test_share_difference_is_in_points():
    assert share_difference(0.0123, 0.0150) == "+0,27 p.p."
    assert share_difference(0.0123, 0.01230001) == SAME


def test_a_class_only_on_one_side_counts_as_zero():
    table = class_changes(
        [{"asset_class": "ACAO", "amount": 10.0}], [{"asset_class": "FII", "amount": 4.0}]
    )
    assert table["classe"].tolist() == ["FIIs", "Ações"]
    assert table["diferenca"].tolist() == [4.0, -10.0]
    assert table["efeito"].tolist() == ["Mais risco", "Menos risco"]


def test_position_changes():
    kept = position(ticker="A")
    old = position(asset_type="CRI", ticker="B", maturity="2030-01-02", rate=0.1)
    base = [kept, old, position(ticker="C"), kept]
    new = old | {"maturity": "2031-01-02", "rate": None}
    current = [kept, new, position(ticker="D", quantity=-2.0, market_value=-246.9), kept]
    assert position_changes(base, current).values.tolist() == [
        ["Alterada", "CRI", "B", "Vencimento: 02/01/2030 → 02/01/2031; Taxa: 10,00% → vazio"],
        ["Incluída", "Ações", "D", "-2 × R$ 123,45 = -R$ 246,90"],
        ["Retirada", "Ações", "C", "10 × R$ 123,45 = R$ 1.234,50"],
    ]


def test_the_same_ticker_is_paired_by_maturity():
    first, second = (position(ticker="LTN", maturity=f"20{y}-01-01") for y in (30, 31))
    changed = second | {"quantity": 3.0}
    table = position_changes([first, second], [changed, first])
    assert table["Detalhe"].tolist() == ["Quantidade: 10 → 3"]
