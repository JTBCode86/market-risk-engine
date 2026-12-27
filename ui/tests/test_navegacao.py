import pytest
from conftest import UI, limit_item, position, run

from charts import HELPS_COLOR, HURTS_COLOR, value_bars
from stress_report import EFFECTS, scenario_table

EXAMPLE = (UI / "carteira_demo.csv").read_text(encoding="utf-8")
PAGES = ["sobre", "mercado", "carteira", "var", "retornos", "stress", "backtesting"]
PAGES += ["patrimonio", "renda", "comparar", "limites", "relatorios"]
PORTFOLIO = {"payload": {"csv": "x"}, "name": "Minha", "summary": {}}


def button(app, key=None, label=None):
    return next(b for b in app.button if (b.key == key if key else b.label == label))


def test_the_example_is_one_click_away_on_every_page(api):
    api.answers["reports"] = []
    for page in PAGES[2:]:
        if page == "limites":  # mostra o historico, sem precisar de carteira
            continue
        app = run()
        app.switch_page(f"views/{page}.py").run()
        button(app, "example_here").click().run()
        assert not app.exception
        assert app.session_state["portfolio_file"]["payload"] == {"csv": EXAMPLE}
        assert not any("Envie a sua carteira" in info.value for info in app.info)


def test_the_example_can_be_removed_or_replaced(api):
    app = run()
    button(app, label="Usar carteira de exemplo").click().run()
    button(app, label="Tirar carteira de exemplo").click().run()
    assert "portfolio_file" not in app.session_state
    button(app, label="Usar carteira de exemplo").click().run()
    app.sidebar.file_uploader[0].upload("c.csv", b"minha", "text/csv").run()
    assert app.session_state["portfolio_file"]["payload"] == {"csv": "minha"}
    assert "opened" not in app.session_state


def test_the_example_replaces_an_invalid_file(api):
    valid = api.answers["portfolio/validate"]
    api.answers["portfolio/validate"] = (422, {"detail": ["linha 2: ruim"]})
    app = run()
    app.sidebar.file_uploader[0].upload("c.csv", b"ruim", "text/csv").run()
    assert "linha 2" in app.error[0].value
    app.switch_page("views/carteira.py").run()
    api.answers["portfolio/validate"] = valid
    button(app, "example_here").click().run()
    assert not app.error
    assert app.session_state["portfolio_file"]["payload"] == {"csv": EXAMPLE}


@pytest.mark.parametrize("page", ["views/var.py", "views/retornos.py"])
def test_the_page_offers_the_calculation_it_needs(api, page):
    app = run(page, portfolio_file=PORTFOLIO)
    api.answers["portfolio/var"] = (502, {"detail": "sem precos"})
    button(app, "calculate_here").click().run()
    assert app.error[0].value == "sem precos" and "report" not in app.session_state
    api.answers["portfolio/var"] = {
        "limits": {"status": "OK", "items": [limit_item()], "recorded": True}
    }
    button(app, "calculate_here").click().run()
    assert api.sent("portfolio/var")[-1] == {"csv": "x", "portfolio": "Minha"}
    assert app.session_state["history_of"] == "Minha"


def test_every_page_links_to_its_neighbours(api):
    api.answers["portfolio/validate"]["items"] = [position()]
    api.answers["market/indicators"] = {"indicators": [], "missing": []}
    api.answers["reports"] = []
    links = []
    for page in PAGES:
        app = run()
        app.switch_page(f"views/{page}.py").run()
        assert not app.exception
        labels = [link.proto.label for link in app.get("page_link")]
        links.append([label for label in labels if not label.startswith("Ver em")])
    assert links == [
        ["Próxima: Mercado"],
        ["Anterior: Sobre", "Próxima: Carteira"],
        ["Anterior: Mercado", "Próxima: VaR"],
        ["Anterior: Carteira", "Próxima: Retornos"],
        ["Anterior: VaR", "Próxima: Stress"],
        ["Anterior: Retornos", "Próxima: Backtesting"],
        ["Anterior: Stress", "Próxima: Patrimônio"],
        ["Anterior: Backtesting", "Próxima: Renda"],
        ["Anterior: Patrimônio", "Próxima: Comparar"],
        ["Anterior: Renda", "Próxima: Limites"],
        ["Anterior: Comparar", "Próxima: Relatórios"],
        ["Anterior: Limites"],
    ]


def test_colors_say_what_hurts_and_what_helps():
    items = [{"scenario": {"name": str(pnl)}, "pnl": pnl, "pct": 0.1} for pnl in (-1.0, 0.0, 2.0)]
    table = scenario_table(items)
    assert table["efeito"].tolist() == ["Perda", "Ganho", "Ganho"]
    chart = value_bars(table, "nome", "pnl", "texto", "Cenário", EFFECTS).to_dict()
    scale = chart["layer"][0]["encoding"]["color"]["scale"]
    assert scale == {"domain": ["Perda", "Ganho"], "range": [HURTS_COLOR, HELPS_COLOR]}
