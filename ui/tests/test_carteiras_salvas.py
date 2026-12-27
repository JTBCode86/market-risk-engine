import pytest
from conftest import run

LIST = [{"id": 7, "name": "Minha", "updated_at": "x"}, {"id": 8, "name": "Outra", "updated_at": "x"}]


def record(**changes):
    return {"id": 7, "name": "Minha", "csv": "salvo", "prices_csv": None,
            "dividends_csv": None, "updated_at": "x"} | changes


@pytest.fixture
def saved(api):
    api.answers["portfolios"] = LIST
    api.answers["portfolios/7"] = record()
    return api


def start():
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


def choose(app, id_):
    app.sidebar.selectbox[0].set_value(id_).run()
    return check(app)


def upload(app, content=b"novo", field=0):
    app.sidebar.file_uploader[field].upload("c.csv", content, "text/csv").run()
    return check(app)


def rename(app, name):
    app.sidebar.text_input[0].set_value(name).run()
    return check(app)


def test_saves_an_uploaded_portfolio_with_its_prices(api):
    app = upload(start())
    assert not app.sidebar.selectbox
    assert any("dê um nome" in m.value for m in app.main.markdown)
    upload(rename(app, "Minha"), b"precos", field=1)
    api.answers["POST", "portfolios"] = (201, record(csv="novo", prices_csv="precos"))
    checked = len(api.sent("portfolio/validate"))
    click(app, "Salvar carteira")
    assert api.sent("portfolios") == [{"csv": "novo", "prices_csv": "precos", "name": "Minha"}]
    assert app.main.success[0].value == "Carteira salva."
    assert app.session_state["opened"]["id"] == 7
    assert "Salvar carteira" not in labels(app) and "Salvar alterações" not in labels(app)
    # os arquivos enviados saem dos campos, e a carteira continua a mesma
    assert not app.sidebar.file_uploader[0].value and not app.sidebar.file_uploader[1].value
    payload = {"csv": "novo", "prices_csv": "precos"}
    assert app.session_state["portfolio_file"]["payload"] == payload
    assert len(api.sent("portfolio/validate")) == checked


def test_opens_and_closes_a_saved_portfolio(saved):
    app = start()
    assert app.sidebar.selectbox[0].proto.placeholder == "Escolha para abrir"
    choose(app, 7)
    assert app.session_state["portfolio_file"]["payload"] == {"csv": "salvo"}
    assert app.sidebar.text_input[0].value == "Minha"
    app.run()
    assert app.sidebar.selectbox[0].value == 7
    click(app, "Fechar carteira")
    assert "portfolio_file" not in app.session_state
    assert app.sidebar.selectbox[0].value is None and app.sidebar.text_input[0].value == ""


def test_the_example_does_not_inherit_the_name(saved):
    app = choose(start(), 7)
    choose(app, None)
    assert "portfolio_file" not in app.session_state
    rename(app, "Digitado")
    click(app, "Usar carteira de exemplo")
    assert app.sidebar.text_input[0].value == "Digitado"
    assert app.session_state["opened"]["id"] is None


def test_a_portfolio_that_cannot_be_opened_is_explained(saved):
    app = start()
    saved.answers["portfolios/7"] = (404, {"detail": "carteira nao encontrada"})
    choose(app, 7)
    assert app.sidebar.error[0].value == "carteira nao encontrada"
    assert app.sidebar.selectbox[0].value is None


def test_renames_or_saves_a_copy(saved):
    app = choose(start(), 7)
    assert "Salvar alterações" not in labels(app)
    rename(app, "Nova")
    saved.answers["PUT", "portfolios/7"] = (409, {"detail": "ja existe"})
    click(app, "Salvar alterações")
    assert "outra carteira" in app.main.error[0].value
    saved.answers["PUT", "portfolios/7"] = record(name="Nova")
    click(app, "Salvar alterações")
    assert saved.sent("portfolios/7", "PUT")[-1] == {"csv": "salvo", "name": "Nova"}
    assert "Salvar alterações" not in labels(app)
    rename(app, "Copia")
    saved.answers["POST", "portfolios"] = (201, record(id=9, name="Copia"))
    click(app, "Salvar como nova")
    assert app.session_state["opened"]["id"] == 9


def test_new_prices_can_be_added_to_a_saved_portfolio(saved):
    app = upload(choose(start(), 7), b"precos", field=1)
    saved.answers["PUT", "portfolios/7"] = record(prices_csv="precos")
    click(app, "Salvar alterações")
    body = {"csv": "salvo", "prices_csv": "precos", "name": "Minha"}
    assert saved.sent("portfolios/7", "PUT") == [body]


def test_dividends_are_saved_and_opened_with_the_portfolio(saved):
    app = upload(choose(start(), 7), b"proventos", field=2)
    assert app.session_state["portfolio_file"]["payload"]["dividends_csv"] == "proventos"
    saved.answers["PUT", "portfolios/7"] = record(prices_csv="precos", dividends_csv="proventos")
    click(app, "Salvar alterações")
    body = {"csv": "salvo", "dividends_csv": "proventos", "name": "Minha"}
    assert saved.sent("portfolios/7", "PUT") == [body]
    assert not app.sidebar.file_uploader[2].value
    assert app.session_state["portfolio_file"]["payload"]["dividends_csv"] == "proventos"
    text = "com o arquivo de preços e o de proventos."
    assert any(text in m.value for m in app.main.markdown)


def test_a_new_file_replaces_the_saved_one_only_after_confirming(saved):
    app = upload(choose(start(), 7))
    assert app.session_state["portfolio_file"]["payload"] == {"csv": "novo"}
    assert app.sidebar.selectbox[0].value is None
    assert "Salvar carteira" not in labels(app)
    saved.answers["PUT", "portfolios/7"] = record(csv="novo")
    click(app, "Sim, substituir")
    assert saved.sent("portfolios/7", "PUT") == [{"csv": "novo", "name": "Minha"}]
    assert app.sidebar.selectbox[0].value == 7


def test_deletes(saved):
    app = choose(start(), 7)
    saved.answers["DELETE", "portfolios/7"] = (204, None)
    click(app, "Sim, apagar")
    assert app.main.success[0].value == "Carteira apagada."
    assert "portfolio_file" not in app.session_state


def test_the_rest_works_without_the_list(api):
    api.answers["portfolios"] = (503, {"detail": "banco de dados indisponivel"})
    app = upload(start())
    assert any("fora do ar" in c.value for c in app.sidebar.caption)
    assert app.session_state["portfolio_file"]["payload"] == {"csv": "novo"}
