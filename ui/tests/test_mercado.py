import pytest
from conftest import run

from formatting import number

PAGE = "views/mercado.py"


def indicator(name, *values, day="2026-12-24"):
    return {"name": name, "history": [{"day": day, "value": value} for value in values]}


@pytest.fixture
def market(api):
    answer = {
        "indicators": [
            indicator("selic_target", 15.0, 13.75),
            indicator("selic", 14.9, 13.65),
            indicator("ipca_12m", 4.46, 4.82, day="2026-11-01"),
            indicator("usd", 5.535, 5.6779),
            indicator("eur", 6.5236, 6.0765),
        ],
        "missing": [],
    }
    api.answers["market/indicators"] = answer
    return answer


def test_shows_the_last_value_its_date_and_a_year_ago(market):
    app = run(PAGE)
    assert [m.value for m in app.metric] == ["13,75%", "13,65%", "4,82%", number(5.6779), "6,08"]
    assert app.metric[0].delta == "15,00% há um ano"
    assert app.metric[3].delta == r"R\$ 5,54 há um ano"
    captions = [c.value for c in app.caption]
    assert captions[1].startswith("**24/12/2026**, Banco Central")
    assert captions[3].startswith("**11/2026**, IBGE")
    assert not app.warning and not app.error


def test_says_what_is_missing(market):
    market["indicators"].pop()
    market["missing"] = ["eur"]
    app = run(PAGE)
    assert len(app.metric) == 4 and "Euro" in app.warning[0].value


def test_links_survive_a_source_failure(market, api):
    api.answers["market/indicators"] = (502, {"detail": "fora do ar"})
    app = run(PAGE)
    assert "fora do ar" in app.error[0].value and not app.metric
    links = [button.proto.url for button in app.get("link_button")]
    assert len(set(links)) == 13 and all(url.startswith("https://") for url in links)
    api.answers["market/indicators"] = market
    app.button[0].click().run()
    assert len(app.metric) == 5 and not app.error
