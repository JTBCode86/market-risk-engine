import pytest
import requests
from conftest import UI, limit_item, position, run

from calculation import excel_example
from charts import value_bars
from formatting import brl, percent
from portfolio import class_table, positions_table

REPORT = {"limits": {"status": "OK", "items": [limit_item()], "recorded": True}}


def upload(app, content=b"csv", name="Minha"):
    app.sidebar.text_input[0].set_value(name)
    app.sidebar.file_uploader[0].upload("c.csv", content, "text/csv").run()
    assert not app.exception
    return app


def test_brazilian_numbers():
    assert brl(-1234567.891) == "-R$ 1.234.567,89"
    assert percent(8.1623) == "816,2%"


def test_the_example_is_the_one_from_the_repository():
    example = (UI / "carteira_demo.csv").read_text(encoding="utf-8")
    assert example == (UI.parent / "examples/carteira_demo.csv").read_text(encoding="utf-8")


def test_positions_hide_empty_columns_and_stay_numeric():
    items = [
        position(),
        position(asset_type="RENDA_FIXA", quantity=1.5, maturity="2031-01-02", rate=1.1),
    ]
    styler = positions_table(items)
    assert list(styler.data.columns) == [
        "Classe", "Ativo", "Quantidade", "Preço (R$)", "Valor (R$)", "Vencimento", "Taxa",
    ]  # fmt: skip
    assert styler.data["Valor (R$)"].sum() == 2469
    html = styler.to_html()
    for text in ("Renda fixa", "1,5000", ">10<", "1.234,50", "02/01/2031", "110,00%"):
        assert text in html
    assert "NaT" not in html and "nan" not in html


def test_classes_are_added_up_and_sold_options_do_not_break_the_chart():
    items = [
        position(asset_type="OPCAO", market_value=-500.0),
        position(market_value=100.0),
        position(market_value=200.0),
    ]
    table = class_table(items)
    assert table["classe"].tolist() == ["Ações", "Opções"]
    assert table["valor"].tolist() == ["R$ 300,00", "-R$ 500,00"]
    chart = value_bars(table, "classe", "market_value", "valor", "Classe").to_dict()
    assert chart["layer"][0]["encoding"]["x"]["scale"]["domain"][0] == -500


def test_without_a_file_explains_the_format(api):
    app = run("views/carteira.py")
    assert "Envie a sua carteira" in app.main.info[0].value
    assert not api.calls


def test_shows_the_portfolio_and_checks_it_only_once(api):
    api.answers["portfolio/validate"] = {
        "positions": 2,
        "market_value": 1000.0,
        "items": [position(), position(asset_type="OPCAO", market_value=-234.5)],
    }
    app = upload(run(), b"\xef\xbb\xbfcsv")
    app.switch_page("views/carteira.py").run()
    values = [metric.value for metric in app.main.metric]
    assert values == ["1.000,00", "1.234,50", "-234,50"]
    assert len(app.main.dataframe[0].value) == 2
    app.run()
    assert api.sent("portfolio/validate") == [{"csv": "csv"}]


def test_calculates_with_the_name_and_the_prices(api):
    api.answers["portfolio/var"] = REPORT
    app = upload(run())
    app.sidebar.file_uploader[1].upload("p.csv", b"precos", "text/csv").run()
    app.sidebar.button[0].click().run()
    assert not app.exception
    sent = {"csv": "csv", "prices_csv": "precos", "portfolio": "Minha"}
    assert api.sent("portfolio/var") == [sent]
    assert app.session_state["report"] == REPORT
    assert app.session_state["history_of"] == "Minha"


def test_another_file_discards_the_old_result(api):
    api.answers["portfolio/var"] = REPORT
    app = upload(run())
    app.sidebar.button[0].click().run()
    api.answers["portfolio/validate"] = (422, {"detail": ["linha 2: ruim"]})
    upload(app, b"outro")
    assert "linha 2: ruim" in app.sidebar.error[0].value
    assert "report" not in app.session_state and "portfolio_file" not in app.session_state


def test_the_encoding_of_the_common_excel_csv_is_accepted(api):
    app = upload(run(), "ação – R$".encode("cp1252"))
    assert app.session_state["portfolio_file"]["payload"] == {"csv": "ação – R$"}


def test_a_file_that_is_not_text_is_explained(api):
    assert "CSV UTF-8" in upload(run(), b"\x81\x8d").sidebar.error[0].value


def test_the_excel_example_has_semicolons_and_decimal_commas():
    text = excel_example().decode("utf-8-sig")
    assert text.startswith("asset_type;ticker;quantity;price;")
    assert "CDB DEMO;10;1000;2029-06-15;1,10;CDI" in text


@pytest.mark.parametrize(
    ("answer", "text"),
    [
        ((422, {"detail": ["linha 2: ação inválida", "linha 3: preço"]}), "linha 3: preço"),
        ((502, {"detail": "sem precos"}), "sem precos"),
        ((500, None), "Erro 500"),
        ((502, ValueError()), "Erro 502"),
        (requests.ConnectionError(), "Não foi possível falar com a API"),
        (requests.ReadTimeout(), "demorou demais"),
    ],
)
def test_api_failures_become_messages(api, answer, text):
    api.answers["portfolio/var"] = answer
    app = upload(run())
    app.sidebar.button[0].click().run()
    assert text in app.sidebar.error[0].value
    assert "report" not in app.session_state
