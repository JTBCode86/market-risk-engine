import pytest
from conftest import run

PAGE = "views/limites.py"
LIMIT = {
    "id": 7, "scope": "FII", "method": "monte_carlo", "confidence": 0.95, "horizon_days": 10,
    "amount": 1500.55, "warning_pct": 0.855, "updated_at": "2026-12-25T02:30:00Z",
}  # fmt: skip
BODY = {key: value for key, value in LIMIT.items() if key not in ("id", "updated_at")}


def button(app, label):
    return next(b for b in app.button if b.label == label)


def editing(app):
    next(s for s in app.selectbox if s.label == "Criar ou alterar").set_value(7).run()
    return app


def test_creates_a_limit(api):
    app = run(PAGE)
    assert any("Nenhum limite cadastrado" in i.value for i in app.info)
    app.number_input[0].set_value(2000.0)
    api.answers["POST", "limits"] = (201, LIMIT)
    button(app, "Criar").click().run()
    assert api.sent("limits") == [
        {"scope": "PORTFOLIO", "method": "historical", "confidence": 0.99, "horizon_days": 1,
         "amount": 2000.0, "warning_pct": 0.8}
    ]  # fmt: skip
    assert "Limite criado" in app.success[0].value and not app.error


def test_the_amount_is_required(api):
    app = run(PAGE)
    button(app, "Criar").click().run()
    assert app.error[0].value == "Informe o VaR máximo."
    assert not api.sent("limits")


def test_saving_without_changes_keeps_every_value(api):
    api.answers["limits"] = [LIMIT]
    app = editing(run(PAGE))
    api.answers["limits/7"] = LIMIT
    button(app, "Salvar alterações").click().run()
    assert api.sent("limits/7", "PUT") == [BODY]
    assert "Limite alterado" in app.success[0].value


def test_deletes_only_after_confirming(api):
    api.answers["limits"] = [LIMIT]
    app = run(PAGE)
    assert not any(b.label == "Sim, apagar" for b in app.button)
    editing(app)
    assert not api.sent("limits/7", "DELETE")
    api.answers["limits/7"] = (204, None)
    button(app, "Sim, apagar").click().run()
    assert len(api.sent("limits/7", "DELETE")) == 1
    assert "Limite apagado" in app.success[0].value and not app.exception


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        ((409, {"detail": "ja existe"}), "Já existe um limite com estas escolhas"),
        ((422, {"detail": ["amount: x", "scope: y"]}), "amount: x\n\nscope: y"),
        ((503, {"detail": "banco de dados indisponivel"}), "banco de dados indisponivel"),
    ],
)
def test_a_refused_limit_keeps_what_was_typed(api, answer, message):
    app = run(PAGE)
    app.number_input[0].set_value(2000.0)
    api.answers["POST", "limits"] = answer
    button(app, "Criar").click().run()
    assert message in app.error[0].value and not app.success
    assert app.number_input[0].value == 2000.0


def test_without_the_list_there_is_no_form(api):
    api.answers["limits"] = (503, {"detail": "banco de dados indisponivel"})
    app = run(PAGE)
    assert app.error[0].value == "banco de dados indisponivel"
    assert not app.button


def test_list_in_portuguese(api):
    api.answers["limits"] = [LIMIT]
    assert run(PAGE).dataframe[0].value.iloc[0].tolist() == [
        "FIIs, Monte Carlo, 95%, 10 dias",
        "R$ 1.500,55",
        "85,5%",
    ]
