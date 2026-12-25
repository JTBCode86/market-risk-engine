"""Entrada da interface: painel lateral, comum a todas as telas, e navegacao.

O painel guarda na sessao `portfolio_file` (carteira valida) e `report` (ultimo VaR dela). As telas
de stress e backtesting guardam `stress` e `backtest`.
"""

import streamlit as st

from client import ApiError, api
from formatting import brl


def read_text(uploaded) -> str | None:
    if uploaded is None:
        return None
    # utf-8-sig: o Excel grava uma marca invisivel no inicio do arquivo
    return uploaded.getvalue().decode("utf-8-sig")


def sidebar() -> None:
    portfolio_file = st.file_uploader("Carteira (CSV)", type="csv")
    prices_file = st.file_uploader(
        "Preços de ações e FIIs (CSV, opcional)",
        type="csv",
        help="Coluna date (AAAA-MM-DD) e uma por ticker, com ao menos 101 dias do último ano. "
        "Os tickers DEMO não precisam.",
    )
    name = st.text_input(
        "Nome da carteira",
        max_chars=60,
        help="O consumo dos limites fica gravado com este nome. Sem nome, nada é gravado.",
    ).strip()
    try:
        payload = {"csv": read_text(portfolio_file)}
        if prices_file is not None:
            payload["prices_csv"] = read_text(prices_file)
    except UnicodeDecodeError:
        forget()
        st.error("O arquivo não está em UTF-8. No Excel, salve como “CSV UTF-8”.")
        return
    if payload["csv"] is None:
        forget()
        return
    current = st.session_state.get("portfolio_file")
    if current is None or current["payload"] != payload:
        forget()
        try:
            summary = api("POST", "portfolio/validate", json={"csv": payload["csv"]})
        except ApiError as e:
            st.error(f"Carteira inválida ou não conferida:\n\n{e}")
            return
        current = st.session_state["portfolio_file"] = {"payload": payload, "summary": summary}
    current["name"] = name
    st.success(f"{current['summary']['positions']} posições: {brl(current['summary']['market_value'])}")
    if st.button("Calcular VaR e conferir limites", type="primary"):
        calculate(payload, name)


def forget() -> None:
    """Um resultado nunca fica na tela ao lado de uma carteira que nao e a dele."""
    for key in ("portfolio_file", "report", "stress", "backtest"):
        st.session_state.pop(key, None)


def calculate(payload: dict, name: str) -> None:
    st.session_state.pop("report", None)
    with st.spinner("Calculando. A primeira vez do dia pode levar mais de um minuto."):
        try:
            report = api("POST", "portfolio/var", timeout=150, json=payload | {"portfolio": name})
        except ApiError as e:
            st.error(str(e))
            return
    st.session_state["report"] = report
    if report["limits"]["recorded"]:
        st.session_state["history_of"] = name
    st.success("VaR calculado. Veja **VaR**, **Retornos** e **Limites**.")


st.set_page_config(page_title="Market Risk Engine", layout="wide")
page = st.navigation(
    [
        st.Page("views/carteira.py", title="Carteira", icon=":material/account_balance_wallet:"),
        st.Page("views/var.py", title="VaR", icon=":material/trending_down:"),
        st.Page("views/retornos.py", title="Retornos", icon=":material/bar_chart:"),
        st.Page("views/stress.py", title="Stress", icon=":material/bolt:"),
        st.Page("views/backtesting.py", title="Backtesting", icon=":material/fact_check:"),
        st.Page("views/limites.py", title="Limites", icon=":material/speed:"),
    ]
)
with st.sidebar:
    sidebar()
page.run()
