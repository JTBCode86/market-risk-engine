import os

import requests
import streamlit as st

from monitoring import (
    STATUSES,
    history_chart,
    history_table,
    latest,
    usage_chart,
    usage_table,
)

API_URL = os.getenv("API_URL", "http://localhost:8080/api")
COLUMNS = {
    "limite": "Limite",
    "var": "VaR",
    "maximo": "Máximo",
    "consumo": "Consumo",
    "situacao": "Situação",
}


class ApiError(Exception):
    pass


def api(method: str, path: str, timeout: int = 30, **kwargs):
    """Chama a API Java; qualquer falha vira uma mensagem que pode ir para a tela."""
    try:
        response = requests.request(method, f"{API_URL}/{path}", timeout=timeout, **kwargs)
    except requests.Timeout as e:
        raise ApiError("A API demorou demais para responder. Tente de novo.") from e
    except requests.RequestException as e:
        raise ApiError("Não foi possível falar com a API.") from e
    try:
        body = response.json()
    except ValueError:
        body = None
    if response.ok and body is not None:
        return body
    detail = body.get("detail") if isinstance(body, dict) else None
    problems = detail if isinstance(detail, list) else [detail or f"Erro {response.status_code}"]
    raise ApiError("\n\n".join(str(problem) for problem in problems))


def calculate() -> None:
    """Painel lateral: valida a carteira enviada e calcula o VaR."""
    uploaded = st.file_uploader("Carteira (CSV)", type="csv")
    name = st.text_input(
        "Nome da carteira",
        max_chars=60,
        help="O consumo dos limites fica gravado com este nome. Sem nome, nada é gravado.",
    ).strip()
    if uploaded is None:
        return
    try:
        # utf-8-sig: o Excel grava uma marca invisivel no inicio do arquivo
        csv = uploaded.getvalue().decode("utf-8-sig")
        summary = api("POST", "portfolio/validate", json={"csv": csv})
    except UnicodeDecodeError:
        st.error("O arquivo não está em UTF-8. No Excel, salve como “CSV UTF-8”.")
        return
    except ApiError as e:
        st.error(f"Carteira inválida ou não conferida:\n\n{e}")
        return
    value = f"{summary['market_value']:,.2f}".translate(str.maketrans(",.", ".,"))
    st.success(f"{summary['positions']} posições válidas")
    st.metric("Valor de mercado (R$)", value)
    if st.button("Calcular VaR e conferir limites", type="primary"):
        st.session_state.pop("limits", None)
        with st.spinner("Calculando. A primeira vez do dia pode levar mais de um minuto."):
            try:
                payload = {"csv": csv, "portfolio": name}
                report = api("POST", "portfolio/var", timeout=150, json=payload)
            except ApiError as e:
                st.error(str(e))
                return
        st.session_state["limits"] = report["limits"]
        if report["limits"]["recorded"]:
            st.session_state["portfolio"] = name


def show_result(limits: dict) -> None:
    """Resultado do calculo que acabou de ser feito."""
    status = limits["status"]
    if status == "UNAVAILABLE":
        st.error("O VaR foi calculado, mas **os limites não foram verificados**.")
    elif status == "NO_LIMITS":
        st.info("Nenhum limite cadastrado. O README mostra como criar um em `/api/limits`.")
    elif not limits["recorded"]:
        st.warning("Este cálculo não foi gravado no histórico.")
        show_usage(limits["items"])


def show_usage(items: list[dict]) -> None:
    table = usage_table(items)
    for column, (status, label) in zip(st.columns(3), STATUSES.items(), strict=True):
        column.metric(label, int((table["status"] == status).sum()))
    st.altair_chart(usage_chart(table), width="stretch")


def show_history() -> None:
    try:
        portfolios = api("GET", "limits/portfolios")
        if not portfolios:
            st.info("Ainda não há histórico: calcule o VaR com um nome de carteira.")
            return
        portfolio = st.selectbox("Carteira", portfolios, key="portfolio")
        items = api("GET", "limits/history", params={"portfolio": portfolio})
    except ApiError as e:
        st.error(str(e))
        return
    if not items:
        st.info("Nenhum cálculo no último ano.")
        return
    table = history_table(items)
    st.subheader("Último cálculo")
    st.caption(f"{table['quando'].iloc[-1]:%d/%m/%Y às %H:%M}, horário de Brasília")
    show_usage(latest(items))

    st.subheader("Evolução")
    # comeca pelo limite mais consumido no ultimo calculo
    names = usage_table(latest(items))["limite"].tolist()
    names += [name for name in table["limite"].unique() if name not in names]
    limit = st.selectbox("Limite", names)
    chosen = table[table["limite"] == limit]
    st.altair_chart(history_chart(chosen), width="stretch")
    with st.expander("Ver em tabela"):
        st.dataframe(
            chosen[["quando", *COLUMNS]].iloc[::-1].rename(columns={"quando": "Quando", **COLUMNS}),
            hide_index=True,
            column_config={"Quando": st.column_config.DatetimeColumn(format="DD/MM/YYYY HH:mm")},
        )


st.set_page_config(page_title="Market Risk Engine", layout="wide")
st.title("Monitoramento de limites")
st.caption("Market Risk Engine: risco de mercado e tesouraria")
with st.sidebar:
    calculate()
if "limits" in st.session_state:
    show_result(st.session_state["limits"])
show_history()
