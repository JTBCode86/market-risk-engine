"""Calculos pedidos na propria tela, e nao junto com o VaR."""

import streamlit as st

from calculation import needs_portfolio
from client import ApiError, api


def on_demand(operation: str, label: str, options: dict | None = None) -> dict | None:
    """Botao que calcula; o resultado fica na sessao ate a carteira mudar.

    So com um clique: o backtesting pede um periodo maior e pode gastar a cota da EODHD.
    `options` vai no pedido, junto com a carteira.
    """
    current = needs_portfolio()
    if current is None:
        return None
    if st.button(label, type="primary"):
        st.session_state.pop(operation, None)
        with st.spinner("Calculando. A primeira vez do dia pode levar mais de um minuto."):
            try:
                payload = current["payload"] | (options or {})
                st.session_state[operation] = api(
                    "POST", f"portfolio/{operation}", timeout=150, json=payload
                )
            except ApiError as e:
                st.error(str(e))
    return st.session_state.get(operation)
