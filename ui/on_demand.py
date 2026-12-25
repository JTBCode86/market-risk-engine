"""Calculos pedidos na propria tela, e nao junto com o VaR."""

import streamlit as st

from client import ApiError, api


def on_demand(operation: str, label: str) -> dict | None:
    """Botao que calcula; o resultado fica na sessao ate a carteira mudar.

    So com um clique: o backtesting pede um periodo maior e pode gastar a cota da EODHD.
    """
    current = st.session_state.get("portfolio_file")
    if current is None:
        st.info("Envie a sua carteira pelo painel lateral.")
        return None
    if st.button(label, type="primary"):
        st.session_state.pop(operation, None)
        with st.spinner("Calculando. A primeira vez do dia pode levar mais de um minuto."):
            try:
                st.session_state[operation] = api(
                    "POST", f"portfolio/{operation}", timeout=150, json=current["payload"]
                )
            except ApiError as e:
                st.error(str(e))
    return st.session_state.get(operation)
