"""Cadastro dos limites de VaR: lista, criacao, alteracao e exclusao."""

import pandas as pd
import streamlit as st

from client import ApiError, api
from formatting import METHODS, brl, percent
from monitoring import SCOPES, limit_name

CONFIDENCES = [0.99, 0.95]
HORIZONS = [1, 10]
CONFLICT = 409


def show_register() -> None:
    message = st.session_state.pop("limit_saved", None)
    if message:
        st.success(message)
    try:
        limits = api("GET", "limits")
    except ApiError as e:
        st.error(str(e))
        return
    st.caption("Os limites valem para qualquer carteira que você calcular.")
    if limits:
        st.dataframe(limits_view(limits), hide_index=True, width="stretch")
    else:
        st.info("Nenhum limite cadastrado.")

    by_id = {limit["id"]: limit for limit in limits}
    chosen = st.selectbox(
        "Criar ou alterar",
        [None, *by_id],
        format_func=lambda id_: limit_name(by_id[id_]) if id_ else "Novo limite",
    )
    limit = by_id.get(chosen)
    show_form(limit, len(limits))
    if limit:
        show_delete(limit)


def limits_view(limits: list[dict]) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Limite": [limit_name(limit) for limit in limits],
            "VaR máximo": [brl(limit["amount"]) for limit in limits],
            "Atenção a partir de": [percent(limit["warning_pct"]) for limit in limits],
        }
    )


def show_form(limit: dict | None, count: int) -> None:
    # a chave muda depois de gravar: o formulario volta com os valores atuais, ou vazio
    key = f"limit-{limit['id']}-{limit['updated_at']}" if limit else f"limit-new-{count}"
    now = limit or {"scope": "PORTFOLIO", "method": "historical", "confidence": 0.99}
    now = {"horizon_days": 1, "amount": None, "warning_pct": 0.8} | now
    with st.form(key):
        left, right = st.columns(2)
        body = {
            "scope": left.selectbox(
                "Vale para", list(SCOPES), _index(SCOPES, now["scope"]), format_func=SCOPES.get
            ),
            "method": right.selectbox(
                "Método", list(METHODS), _index(METHODS, now["method"]), format_func=METHODS.get
            ),
            "confidence": left.radio(
                "Confiança",
                CONFIDENCES,
                _index(CONFIDENCES, now["confidence"]),
                format_func=lambda c: percent(c, 0),
                horizontal=True,
            ),
            "horizon_days": right.radio(
                "Prazo",
                HORIZONS,
                _index(HORIZONS, now["horizon_days"]),
                format_func=lambda days: "1 dia" if days == 1 else f"{days} dias",
                horizontal=True,
            ),
        }
        amount = left.number_input(
            "VaR máximo (R$)", 0.01, 1e15, now["amount"], step=100.0, format="%.2f"
        )
        warning = right.number_input(
            "Atenção a partir de (% do limite)",
            0.1,
            99.9,
            round(now["warning_pct"] * 100, 1),
            step=5.0,
            format="%.1f",
        )
        if not st.form_submit_button("Salvar alterações" if limit else "Criar", type="primary"):
            return
    if amount is None:
        st.error("Informe o VaR máximo.")
        return
    body |= {"amount": round(amount, 2), "warning_pct": round(warning / 100, 3)}
    if limit:
        save("PUT", f"limits/{limit['id']}", "Limite alterado.", body)
    else:
        save("POST", "limits", "Limite criado.", body)


def show_delete(limit: dict) -> None:
    with st.popover("Apagar este limite"):
        st.markdown(f"Apagar **{limit_name(limit)}**? O histórico de consumo continua guardado.")
        if st.button("Sim, apagar"):
            save("DELETE", f"limits/{limit['id']}", "Limite apagado.")


def save(method: str, path: str, done: str, body: dict | None = None) -> None:
    try:
        api(method, path, json=body)
    except ApiError as e:
        repeated = "Já existe um limite com estas escolhas. Para mudá-lo, selecione-o acima."
        st.error(repeated if e.status == CONFLICT else str(e))
        return
    st.session_state["limit_saved"] = f"{done} A mudança vale a partir do próximo cálculo do VaR."
    st.rerun()


def _index(options, value) -> int:
    return list(options).index(value)
