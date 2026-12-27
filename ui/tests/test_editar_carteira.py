import pandas as pd
import pytest
from conftest import position, run

from editor import excel_file, explain, to_csv, to_table

BOND = position(
    asset_type="RENDA_FIXA", ticker="CDB X", maturity="2028-01-31", rate=1.1, index=" cdi",
    coupon_months=6, spread=0.015,
)  # fmt: skip


@pytest.fixture
def app(api):
    app = run()
    app.switch_page("views/carteira.py").run()
    return check(app)


def check(app):
    assert not app.exception
    return app


def click(app, label):
    next(b for b in app.button if b.label == label).click().run()
    return check(app)


def labels(app):
    return [b.label for b in app.main.button]


def edit(app, label="Aplicar", rows=None, added=(), deleted=()):
    changes = {"edited_rows": rows or {}, "added_rows": list(added), "deleted_rows": list(deleted)}
    app.session_state["editor"] = changes
    return click(app, label)


def csv_of(app):
    return app.session_state["portfolio_file"]["payload"]["csv"]


def rows_of(csv):
    lines = [line.split(",") for line in csv.splitlines()]
    return [dict(zip(lines[0], line, strict=True)) for line in lines[1:]]


def test_the_table_becomes_the_csv_the_api_reads():
    table = to_table([position(), BOND])
    assert table["rate"][1] == 110 and table["spread"][1] == 1.5
    stock, bond = rows_of(to_csv(table))
    assert stock["ticker"] == "DEMO3" and stock["quantity"] == "10.0" and stock["maturity"] == ""
    assert bond["maturity"] == "2028-01-31" and bond["index"] == "CDI"
    assert float(bond["rate"]) == 1.1 and float(bond["spread"]) == 0.015


def test_editing_keeps_the_bid_and_the_ask():
    (row,) = rows_of(to_csv(to_table([position(bid=123.4, ask=123.5)])))
    assert (float(row["bid"]), float(row["ask"])) == (123.4, 123.5)


def test_the_download_opens_in_the_brazilian_excel():
    text = excel_file([position(), BOND]).decode("utf-8-sig")
    assert text.startswith("asset_type;ticker;quantity;price;")
    assert "ACAO;DEMO3;10,0;123,45;" in text and ";31/01/2028;1,1;CDI;" in text


def test_errors_use_the_names_and_rows_on_the_screen():
    assert explain("linha 2 [quantity]: deve ser um numero") == (
        "linha 1 [Quantidade]: deve ser um numero"
    )
    assert explain("OPCAO exige: maturity") == "Opções exige: Vencimento"


def test_builds_a_portfolio_from_scratch(app, api):
    click(app, "Montar carteira na tela")
    assert app.data_editor[0].value.empty
    new = {"asset_type": "FII", "ticker": "DEMO11", "quantity": 5, "price": 99.5}
    edit(app, added=[new])
    (row,) = rows_of(csv_of(app))
    assert (row["asset_type"], row["ticker"], float(row["price"])) == ("FII", "DEMO11", 99.5)
    assert not app.data_editor and "Editar posições" in labels(app)
    click(app, "Desfazer edição")
    assert "portfolio_file" not in app.session_state


def test_edits_then_undoes(app, api):
    click(app, "Usar carteira de exemplo")
    original = csv_of(app)
    app.session_state["report"] = {"de": "antes"}
    click(app, "Editar posições")
    edit(app, rows={0: {"quantity": -3, "maturity": "2030-05-20"}})
    (row,) = rows_of(csv_of(app))
    assert float(row["quantity"]) == -3 and row["maturity"] == "2030-05-20"
    assert "report" not in app.session_state
    click(app, "Desfazer edição")
    assert csv_of(app) == original


@pytest.mark.parametrize("label", ["Aplicar", "Cancelar"])
def test_nothing_changes_without_an_edit_or_after_cancelling(app, label):
    click(app, "Usar carteira de exemplo")
    original = csv_of(app)
    click(app, "Editar posições")
    edit(app, label, rows={0: {"quantity": 1}} if label == "Cancelar" else None)
    assert csv_of(app) == original and "edited" not in app.session_state
    assert not app.data_editor


def test_an_error_keeps_the_editor_open(app, api):
    click(app, "Montar carteira na tela")
    api.answers["portfolio/validate"] = (400, {"detail": ["linha 2 [price]: deve ser um numero"]})
    edit(app, added=[{"asset_type": "ACAO", "ticker": "X"}])
    assert "linha 1 [Preço (R$)]: deve ser um numero" in app.main.error[0].value
    assert app.data_editor and app.session_state["editor"]["added_rows"]
    assert "edited" not in app.session_state


def test_the_saved_portfolio_only_changes_when_told_to(app, api):
    record = {"id": 7, "name": "Minha", "csv": "salvo", "prices_csv": "precos",
              "dividends_csv": None, "updated_at": "x"}  # fmt: skip
    api.answers["portfolios"] = [{"id": 7, "name": "Minha", "updated_at": "x"}]
    api.answers["portfolios/7"] = record
    app.run()
    app.sidebar.selectbox[0].set_value(7).run()
    click(app, "Editar posições")
    edit(app, rows={0: {"quantity": 3}})
    assert not api.sent("portfolios/7", "PUT")
    csv = csv_of(app)
    api.answers["PUT", "portfolios/7"] = record | {"csv": csv}
    click(app, "Salvar alterações")
    assert api.sent("portfolios/7", "PUT") == [{"csv": csv, "prices_csv": "precos", "name": "Minha"}]
    assert "edited" not in app.session_state and csv_of(app) == csv


def test_another_portfolio_drops_the_edit(app):
    click(app, "Montar carteira na tela")
    app.sidebar.file_uploader[0].upload("c.csv", b"novo", "text/csv").run()
    check(app)
    assert not app.data_editor and csv_of(app) == "novo"


def test_empty_rows_keep_the_numbering():
    table = pd.concat([to_table([]), to_table([position()])]).reindex([1, 0])
    assert len(to_csv(table).splitlines()) == 3
