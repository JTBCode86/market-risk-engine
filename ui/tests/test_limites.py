import pytest
from conftest import limit_item, run

from monitoring import history_table, latest, usage_chart, usage_table

PAGE = "views/limites.py"


def test_history_uses_brasilia_time_and_latest_keeps_one_calculation():
    new = "2026-12-26T12:00:00.5Z"
    items = [limit_item(), limit_item(at=new), limit_item(at=new)]
    assert str(history_table(items)["quando"][0]) == "2026-12-24 23:30:00"
    assert latest(items) == items[1:]


def test_worst_usage_comes_first_and_does_not_stretch_the_chart():
    table = usage_table([limit_item(), limit_item(9.0, "BREACHED", scope="ACAO", horizon_days=10)])
    assert table["limite"][0] == "Ações, histórico, 99%, 10 dias"
    (rows, *_) = usage_chart(table).to_dict()["datasets"].values()
    assert [row["barra"] for row in rows] == [1.5, 0.5]
    assert rows[0]["rotulo"] == "900,0%  ✕ Estourado"


def test_empty_history_explains_what_to_do(api):
    assert "Ainda não há histórico" in run(PAGE).info[0].value


def test_shows_the_last_calculation_and_starts_at_the_worst_limit(api):
    api.answers["limits/portfolios"] = ["A", "B"]
    api.answers["limits/history"] = [
        limit_item(3.0, "BREACHED"),
        limit_item(0.5, at="2026-12-25T12:00:00Z"),
        limit_item(0.9, "WARNING", at="2026-12-25T12:00:00Z", scope="ACAO"),
    ]
    app = run(PAGE)
    assert app.selectbox[0].value == "A"
    assert [m.value for m in app.metric] == ["1", "1", "0"]
    assert app.selectbox[1].value.startswith("Ações")
    assert app.caption[0].value.startswith("25/12/2026 às 09:00")


def test_opens_at_the_portfolio_just_calculated(api):
    api.answers["limits/portfolios"] = ["A", "Minha"]
    api.answers["limits/history"] = [limit_item()]
    assert run(PAGE, history_of="Minha").selectbox[0].value == "Minha"


@pytest.mark.parametrize(
    ("limits", "kind", "text"),
    [
        ({"status": "UNAVAILABLE", "items": []}, "error", "não foram verificados"),
        ({"status": "NO_LIMITS", "items": []}, "info", "Nenhum limite cadastrado"),
        ({"status": "OK", "items": [limit_item()]}, "warning", "não foi gravado"),
    ],
)
def test_says_when_limits_were_not_checked_or_saved(api, limits, kind, text):
    app = run(PAGE, report={"limits": limits | {"recorded": False}})
    assert text in getattr(app, kind)[0].value


def test_a_portfolio_without_recent_calculations(api):
    api.answers["limits/portfolios"] = ["A"]
    api.answers["limits/history"] = []
    assert "Nenhum cálculo no último ano" in run(PAGE).info[0].value


def test_database_failure_is_shown(api):
    api.answers["limits/portfolios"] = (503, {"detail": "banco de dados indisponivel"})
    assert run(PAGE).error[0].value == "banco de dados indisponivel"
