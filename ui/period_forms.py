"""Periodo, aporte e demais escolhas do patrimonio e da renda, nas telas deles e na de relatorios."""

import streamlit as st

WEALTH_PERIODS = {12: "1 ano", 24: "2 anos", 36: "3 anos", 60: "5 anos", 120: "10 anos"}
INCOME_PERIODS = {12: "1 ano", 24: "2 anos", 36: "3 anos", 60: "5 anos"}
KINDS = {True: "Sim, são ajustados", False: "Não, são os preços puros"}


def wealth_options(current: dict) -> dict:
    """O que `portfolio/wealth` recebe junto com a carteira."""
    held = sum(
        item["market_value"]
        for item in current["summary"].get("items", [])
        if item["asset_type"] in ("ACAO", "FII")
    )
    period, first, each_month = st.columns(3)
    chosen = {
        "months": period.selectbox("Período", list(WEALTH_PERIODS), format_func=WEALTH_PERIODS.get),
        "initial": first.number_input(
            "Valor inicial (R$)",
            min_value=1.0,
            value=max(round(held, 2), 1.0),
            step=1000.0,
            help="Começa com o valor atual das suas ações e FIIs.",
        ),
        "monthly": each_month.number_input(
            "Aporte por mês (R$)", min_value=0.0, value=1000.0, step=100.0
        ),
    }
    with st.expander("Algum ativo é novo demais para o período?"):
        chosen["proxies"] = st.text_input(
            "Substitutos",
            placeholder="NOVO3=ANTIGO3, OUTRO11=FUNDO11",
            help="Antes do primeiro preço do ativo, o cálculo usa as variações do substituto.",
        )
    if "prices_csv" in current["payload"]:
        chosen["csv_adjusted"] = st.radio(
            "Os preços que você enviou já são ajustados por proventos?",
            list(KINDS),
            format_func=KINDS.get,
            index=None,
            horizontal=True,
        )
    return chosen


def income_period() -> int:
    """Meses."""
    return st.selectbox("Período", list(INCOME_PERIODS), format_func=INCOME_PERIODS.get)
