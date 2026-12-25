import pytest
from conftest import run

PAGE = "views/relatorios.py"
PORTFOLIO = {"payload": {"csv": "x", "prices_csv": "p"}, "name": "Minha", "summary": {}}
STORED = {
    "id": "20261225120000-aaaaaaaa",
    "portfolio": "Ações *1*",
    "format": "excel",
    "size": 20480,
    "created_at": "2026-12-25T02:30:00Z",
}


def click(app, label):
    next(b for b in app.button if b.label == label).click().run()
    assert not app.exception


@pytest.fixture(autouse=True)
def reports(api):
    api.answers["reports"] = []


def test_generates_in_the_chosen_format(api):
    app = run(PAGE, portfolio_file=PORTFOLIO)
    assert "Nenhum relatório" in app.info[0].value
    app.segmented_control[0].set_value("excel").run()
    api.answers["POST", "reports"] = (201, STORED)
    api.answers["reports"] = [STORED]
    click(app, "Gerar relatório")
    expected = {"csv": "x", "prices_csv": "p", "portfolio": "Minha", "format": "excel"}
    assert api.sent("reports") == [expected]
    assert "Relatório pronto" in app.success[0].value
    assert app.text[0].value == "Ações *1*"
    assert "24/12/2026 às 23:30, 20 KB" in [c.value for c in app.caption]


def test_a_failed_calculation_is_explained(api):
    app = run(PAGE, portfolio_file=PORTFOLIO)
    api.answers["POST", "reports"] = (502, {"detail": "sem precos"})
    click(app, "Gerar relatório")
    assert app.error[0].value == "sem precos" and not app.success


def test_stored_reports_show_without_a_portfolio(api):
    api.answers["reports"] = [STORED]
    app = run(PAGE)
    assert app.text[0].value == "Ações *1*"
    assert app.download_button[0].label == "Baixar"
    # o arquivo so e pedido no clique
    assert all(path == "reports" for _, path, _ in api.calls)


def test_deletes(api):
    api.answers["reports"] = [STORED]
    path = f"reports/{STORED['id']}"
    api.answers[path] = (404, {"detail": "relatorio nao encontrado"})
    app = run(PAGE)
    click(app, "Sim, apagar")
    assert app.error[0].value == "relatorio nao encontrado"
    api.answers[path] = (204, None)
    click(app, "Sim, apagar")
    assert "apagado" in app.success[0].value and not app.error
    assert [called for *called, _ in api.calls].count(["DELETE", path]) == 2


def test_without_storage_it_says_how_to_start_it(api):
    api.answers["reports"] = (503, {"detail": "armazenamento de relatorios indisponivel"})
    app = run(PAGE, portfolio_file=PORTFOLIO)
    assert "--profile s3" in app.warning[0].value
    assert [b.label for b in app.button] == ["Tentar de novo"]
    api.answers["reports"] = []
    click(app, "Tentar de novo")
    assert not app.warning


def test_download_returns_the_bytes_or_the_error(api):
    from client import ApiError, download

    api.answers["reports/1/file"] = b"%PDF"
    assert download("reports/1/file") == b"%PDF"
    api.answers["reports/1/file"] = (404, {"detail": "relatorio nao encontrado"})
    with pytest.raises(ApiError, match="nao encontrado"):
        download("reports/1/file")
