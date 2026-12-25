import streamlit as st

from calculation import header
from client import ApiError, api
from limit_form import show_register
from monitoring import (
    STATUSES,
    history_chart,
    history_table,
    latest,
    usage_chart,
    usage_table,
)

COLUMNS = {
    "limite": "Limite",
    "var": "VaR",
    "maximo": "Máximo",
    "consumo": "Consumo",
    "situacao": "Situação",
}


def show_result(limits: dict) -> None:
    """Resultado do calculo que acabou de ser feito."""
    status = limits["status"]
    if status == "UNAVAILABLE":
        st.error("O VaR foi calculado, mas **os limites não foram verificados**.")
    elif status == "NO_LIMITS":
        st.info("Nenhum limite cadastrado. Crie um na aba **Cadastro** e calcule de novo.")
    elif not limits["recorded"]:
        st.warning("Este cálculo não foi gravado no histórico.")
        show_usage(limits["items"])


def show_usage(items: list[dict]) -> None:
    table = usage_table(items)
    for column, (status, label) in zip(st.columns(3), STATUSES.items(), strict=True):
        column.metric(label, int((table["status"] == status).sum()), border=True)
    st.altair_chart(usage_chart(table), width="stretch")


def show_history() -> None:
    try:
        portfolios = api("GET", "limits/portfolios")
        if not portfolios:
            st.info("Ainda não há histórico: crie um limite na aba **Cadastro** e calcule o VaR com um nome de carteira.")
            return
        # abre na carteira que acabou de ser calculada
        recent = st.session_state.get("history_of")
        index = portfolios.index(recent) if recent in portfolios else 0
        portfolio = st.selectbox("Carteira", portfolios, index=index)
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


header("Limites", "Quanto do risco que você aceita já está em uso.")
usage, register = st.tabs(["Consumo", "Cadastro"])
with usage:
    if "report" in st.session_state:
        show_result(st.session_state["report"]["limits"])
    show_history()
with register:
    show_register()
