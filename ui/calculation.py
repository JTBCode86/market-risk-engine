"""Carteira e calculo do VaR, usados pelo painel lateral e pelas telas.

Na sessao: `portfolio_file` (carteira valida) e `report` (ultimo VaR dela). A carteira aberta sem
upload, salva ou de exemplo, fica em `opened` (veja `saved.py`).
"""

from pathlib import Path

import streamlit as st

from client import ApiError, api
from formatting import METHODS, percent
from saved import close

EXAMPLE = Path(__file__).with_name("carteira_demo.csv")


def excel_example() -> bytes:
    """O exemplo como o Excel em portugues abre: ponto e virgula, e virgula nos decimais."""
    text = EXAMPLE.read_text("utf-8").replace(",", ";").replace(".", ",")
    return text.encode("utf-8-sig")


def use_example() -> None:
    """Troca a carteira pela de exemplo; um campo novo descarta o arquivo que estava no antigo."""
    close()
    payload = {"csv": EXAMPLE.read_text("utf-8")}
    st.session_state["opened"] = {"id": None, "name": "", "payload": payload}
    st.session_state["upload"] = st.session_state.get("upload", 0) + 1


def calculate() -> bool:
    """Calcula o VaR da carteira atual; a falha ja aparece na tela."""
    current = st.session_state["portfolio_file"]
    st.session_state.pop("report", None)
    payload = current["payload"] | {"portfolio": current["name"]}
    with st.spinner("Calculando. A primeira vez do dia pode levar mais de um minuto."):
        try:
            report = api("POST", "portfolio/var", timeout=150, json=payload)
        except ApiError as e:
            st.error(str(e))
            return False
    st.session_state["report"] = report
    if report["limits"]["recorded"]:
        st.session_state["history_of"] = current["name"]
    return True


def header(title: str, question: str) -> None:
    """Titulo da tela e a pergunta que ela responde."""
    st.title(title)
    st.caption(question)


def choose_case() -> tuple[str, float, int]:
    """Filtros de metodo, confianca e prazo, em uma linha."""
    left, middle, right = st.columns(3)
    method = left.radio("Método", list(METHODS), format_func=METHODS.get, horizontal=True)
    confidence = middle.radio(
        "Confiança", [0.99, 0.95], format_func=lambda c: percent(c, 0), horizontal=True
    )
    days = right.radio(
        "Prazo", [1, 10], format_func=lambda d: "1 dia" if d == 1 else f"{d} dias", horizontal=True
    )
    return method, confidence, days


def needs_portfolio() -> dict | None:
    """A carteira atual; sem ela, mostra como comecar."""
    if "portfolio_file" in st.session_state:
        return st.session_state["portfolio_file"]
    st.info(
        "Envie a sua carteira em CSV pelo painel lateral, ou comece pela de exemplo, que usa "
        "ativos fictícios."
    )
    st.button(
        "Usar carteira de exemplo",
        type="primary",
        icon=":material/play_arrow:",
        on_click=use_example,
        key="example_here",
    )
    return None


def needs_report() -> dict | None:
    """O ultimo VaR da carteira atual; sem ele, oferece o calculo na propria tela."""
    if "report" in st.session_state:
        return st.session_state["report"]
    if needs_portfolio():
        st.info("A carteira está pronta. Falta calcular o VaR.")
        if st.button("Calcular VaR", type="primary", key="calculate_here") and calculate():
            st.rerun()
    return None
