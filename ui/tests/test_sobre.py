from math import sqrt
from statistics import NormalDist, mean

import pytest
from conftest import run

from formatting import brl, number


@pytest.fixture
def text(api):
    """Todo o texto da tela, sem as barras que protegem os cifroes."""
    return "\n".join(m.value for m in run().main.markdown).replace("\\", "").replace("\N{NO-BREAK SPACE}", " ")


def test_it_is_the_first_page_and_needs_nothing(api):
    app = run()
    assert app.title[0].value == "Market Risk Engine"
    assert "não são recomendação" in app.warning[0].value
    # so a lista do painel lateral
    assert [path for _, path, _ in api.calls] == ["portfolios"]


def test_every_dollar_sign_is_escaped(api):
    # sem a barra, o trecho entre dois cifroes vira formula
    for item in run().main.markdown:
        assert item.value.count("$") == item.value.count(r"\$")


def test_the_example_opens_the_portfolio(api):
    app = run()
    next(b for b in app.main.button if b.label.startswith("Experimentar")).click().run()
    assert not app.exception
    assert app.title[0].value == "Carteira" and app.main.metric
    app.switch_page("views/sobre.py").run()
    assert not app.main.button


def test_the_examples_add_up(text):
    var_1_day = 10_000 * 0.012 * NormalDist().inv_cdf(0.99)
    total = sqrt(300**2 + 200**2)
    today, later = 1000 / 1.1**2, 1000 / 1.11**2
    for value in (
        f"é R$ {number(mean([500, 300, 280, 260, 240]), 0)}",
        f"2,33 = cerca de R$ {number(var_1_day, 0)}",
        f"R$ 279 em 1 dia vira 279 × 3,16 = cerca de R$ {number(279 * sqrt(10), 0)}",
        f"somam R$ {number(total, 0)}",
        f"por R$ {number(300**2 / total, 0)} e os FIIs por R$ {number(200**2 / total, 0)}",
        f"vale {brl(today)}",
        f"vale {brl(later)}: perda de quase R$ {number(today - later, 0)}",
        f"cerca de R$ {number(3 * 20, 0)}",
        f"1.800 + 600 = R$ {number(6000 * 0.30 + 4000 * 0.15, 0)}",
        f"R$ 570 aparece com queda de {number((1 - 570 / 600) * 100, 0)}%",
        # 110% da taxa de cada um dos 252 dias uteis
        f"cerca de R$ {number(10_000 * (1 + (1.1 ** (1 / 252) - 1) * 1.1) ** 252, 0)}",
        f"R$ 0,85 rendem R$ {number(500 * 0.85, 0)}",
        f"valer R$ {number(500 * (40 - 0.85), 0)}",
        f"soma continua em R$ {number(500 * 39.15 + 425, 0)}",
        f"consumo é {number(1200 / 1500 * 100, 0)}%",
    ):
        assert value in text, value
