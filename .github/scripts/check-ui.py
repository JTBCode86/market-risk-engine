"""Usa todas as telas com a API de verdade, dentro da imagem da interface.

Os testes de `ui/tests` usam uma API falsa. Aqui, um campo que mude de nome na API ou um arquivo que
falte na imagem aparece como erro. Os tickers DEMO tem precos ficticios; so as telas Mercado e
Patrimonio (pela Selic) usam a internet, e uma fonte fora do ar nao reprova.
"""

import os
import time

from calculation import EXAMPLE, excel_example
from client import ApiError, api, download
from formatting import number
from streamlit.testing.v1 import AppTest

CSV = (
    b"asset_type,ticker,quantity,price,bid,ask\n"
    b"ACAO,DEMO3,500,40,39.9,40.1\nFII,DEMO11,200,100,,\n"
)
DIVIDENDS = (
    b"ticker;type;record_date;payment_date;amount\n"
    b"DEMO3;DIVIDENDO;20/04/2026;10/05/2026;0,85\n"
)
NAME = "Verificacao da interface"


def check(app: AppTest, page: str) -> AppTest:
    problems = [e.value for e in app.exception] + [e.value for e in app.error]
    assert not problems, f"{page}: {problems}"
    print(f"ok: {page}")
    return app


def view(page: str, state: dict) -> AppTest:
    app = AppTest.from_file(f"views/{page}.py", default_timeout=90)
    for key, value in state.items():
        app.session_state[key] = value
    return check(app.run(), page)


def click(app: AppTest, label: str, page: str) -> AppTest:
    next(b for b in app.button if b.label == label).click()
    return check(app.run(), f"{page}: {label}")


def check_market() -> None:
    """Com o Banco Central ou o IBGE fora do ar, a tela avisa; outro erro reprova."""
    try:
        market = api("GET", "market/indicators", timeout=150)
    except ApiError as error:
        assert error.status == 502, error
        print(f"aviso: indicadores fora do ar: {error}")
        return
    assert len(view("mercado", {}).metric) == 5 - len(market["missing"])


def check_wealth(state: dict) -> None:
    """Com o Banco Central fora do ar, nao ha Selic para comparar; outro erro reprova."""
    try:
        # se der certo, as taxas ficam guardadas, e a tela nao depende mais da internet
        api("POST", "portfolio/wealth", json=state["portfolio_file"]["payload"], timeout=150)
    except ApiError as error:
        assert error.status == 502, error
        print(f"aviso: Selic fora do ar: {error}")
        return
    wealth = click(view("patrimonio", state), "Calcular patrimônio", "patrimonio")
    assert len(wealth.metric) == 3 and wealth.session_state["wealth"]["contributions"] == 12


def check_excel_file() -> None:
    """O exemplo no formato do Excel em portugues da a mesma carteira que o comum."""
    texts = (EXAMPLE.read_text("utf-8"), excel_example().decode("utf-8-sig"))
    common, excel = (api("POST", "portfolio/validate", json={"csv": text}) for text in texts)
    assert common == excel and common["positions"] == 9
    print("ok: carteira no formato do Excel")


def check_saved(app: AppTest) -> None:
    """Salva a carteira da tela, abre em outra sessao e apaga."""
    app = click(app, "Salvar carteira", "carteira")
    payload = app.session_state["portfolio_file"]["payload"]
    assert payload["dividends_csv"] == DIVIDENDS.decode()

    other = AppTest.from_file("app.py", default_timeout=90).run()
    (saved,) = api("GET", "portfolios")
    other.sidebar.selectbox[0].set_value(saved["id"]).run()
    assert other.session_state["portfolio_file"]["payload"] == payload
    assert other.sidebar.text_input[0].value == NAME
    other.switch_page("views/carteira.py").run()
    check(other, "carteira salva")
    click(other, "Sim, apagar", "carteira salva")
    assert api("GET", "portfolios") == []


def check_editing(app: AppTest) -> None:
    """Edita uma posicao, confere o novo valor e desfaz."""
    before = app.session_state["portfolio_file"]["summary"]
    click(app, "Editar posições", "carteira")
    changes = {"edited_rows": {0: {"quantity": 0}}, "added_rows": [], "deleted_rows": []}
    app.session_state["editor"] = changes
    click(app, "Aplicar", "carteira editada")
    after = app.session_state["portfolio_file"]["summary"]
    removed = before["items"][0]["market_value"]
    assert abs(before["market_value"] - removed - after["market_value"]) < 0.01
    # as outras posicoes nao mudam ao passar pela tabela
    assert after["items"][1:] == before["items"][1:]
    check_comparison(app)
    app.switch_page("views/carteira.py").run()
    click(app, "Desfazer edição", "carteira")
    assert app.session_state["portfolio_file"]["summary"] == before


def check_comparison(app: AppTest) -> None:
    """Compara com a carteira de antes da edicao, sem gravar no historico dos limites."""
    recorded = api("GET", "limits/portfolios")
    app.switch_page("views/comparar.py").run()
    click(app, "Comparar", "comparar")
    assert app.main.metric[0].value == number(20000)
    assert app.main.metric[0].delta == "-R$ 20.000,00 (-50,0%)"
    assert app.main.dataframe[2].value["Mudança"].tolist() == ["Alterada"]
    assert api("GET", "limits/portfolios") == recorded


def check_reports(state: dict) -> None:
    """Pede, baixa e apaga pela tela; passa pela fila SQS e pelo S3 do LocalStack."""
    app = view("relatorios", state)
    for format_, start in (("pdf", b"%PDF"), ("excel", b"PK")):
        app.segmented_control[0].set_value(format_).run()
        app = click(app, "Gerar relatório", "relatorios")
        report = wait_for_report("READY")
        assert (report["portfolio"], report["format"]) == (NAME, format_)
        content = download(f"reports/{report['id']}/file")
        assert content.startswith(start) and len(content) == report["size"]
    app.run()
    assert len(app.download_button) == 2
    for _ in range(2):
        app = click(app, "Sim, apagar", "relatorios")
    assert api("GET", "reports") == []

    # uma carteira recusada pelo calculo falha de uma vez, com o motivo
    api("POST", "reports", json={"csv": "a,b\n1,2\n", "format": "pdf"})
    assert "faltam colunas" in wait_for_report("FAILED")["error"]
    click(view("relatorios", state), "Descartar", "relatorios")
    assert api("GET", "reports") == []


def wait_for_report(status: str) -> dict:
    """O relatorio mais novo, quando chegar a esta situacao."""
    for _ in range(90):
        report = api("GET", "reports")[0]
        if report["status"] == status:
            return report
        time.sleep(1)
    raise AssertionError(f"relatorio nao ficou {status}: {report}")


def main() -> None:
    assert os.path.exists(".streamlit/config.toml"), "a imagem esta sem o tema"
    check_market()
    check_excel_file()
    limits = click_limit("Criar", amount=1.0)
    assert "Limite criado" in limits.success[0].value

    app = check(AppTest.from_file("app.py", default_timeout=90).run(), "inicio")
    app.sidebar.text_input[0].set_value(NAME)
    app.sidebar.file_uploader[0].upload("carteira.csv", CSV, "text/csv")
    app.sidebar.file_uploader[2].upload("proventos.csv", DIVIDENDS, "text/csv")
    app.run().switch_page("views/carteira.py")
    check(app.run(), "carteira")
    assert app.main.metric[0].value == number(40000)
    click(app, "Calcular VaR e conferir limites", "carteira")
    keys = ("portfolio_file", "report", "history_of")
    state = {key: app.session_state[key] for key in keys}

    check_editing(app)
    check_saved(app)

    var = view("var", state)
    chosen = ("historical", 0.99, 1)
    (amount,) = (
        r["amount"]
        for r in state["report"]["results"]
        if (r["method"], r["confidence"], r["horizon_days"]) == chosen
    )
    assert var.metric[0].value == number(amount)
    # 500 acoes a R$ 0,10 do bid
    assert number(amount + 50) in var.markdown[1].value
    assert "dias" in view("retornos", state).markdown[0].value

    stress = click(view("stress", state), "Calcular stress", "stress")
    assert len(stress.dataframe[0].value) == 4
    # carteira de tickers DEMO: o beta usa o mercado ficticio, sem baixar nada
    assert any("mercado fictício" in c.value for c in stress.caption)
    backtest = click(view("backtesting", state), "Calcular backtesting", "backtesting")
    assert len(backtest.metric) == 3
    check_wealth(state)
    # FII DEMO: renda ficticia, sem baixar nada; os proventos da acao sao os do arquivo
    income = click(view("renda", state), "Calcular renda", "renda")
    assert income.session_state["income"]["demo"] == ["DEMO11"]
    assert len(income.metric) == 4 and income.session_state["income"]["stocks"]

    check_reports(state)

    # o limite de R$ 1 estourou, e o calculo ficou no historico da carteira
    usage = view("limites", state)
    assert usage.selectbox[0].value == NAME
    assert [m.value for m in usage.metric] == ["0", "0", "1"]

    (limit,) = api("GET", "limits")
    assert "Limite alterado" in click_limit("Salvar alterações", limit["id"], 2.0).success[0].value
    assert api("GET", "limits")[0]["amount"] == 2
    assert "Limite apagado" in click_limit("Sim, apagar", limit["id"]).success[0].value
    assert api("GET", "limits") == []


def click_limit(button: str, chosen: int | None = None, amount: float | None = None) -> AppTest:
    app = view("limites", {})
    if chosen:
        next(s for s in app.selectbox if s.label == "Criar ou alterar").set_value(chosen).run()
    if amount:
        app.number_input[0].set_value(amount)
    return click(app, button, "limites")


main()
