import streamlit as st

from calculation import header
from charts import value_bars
from on_demand import on_demand
from stress_report import EFFECTS, class_view, scenario_table, shocks_view, worst_table


def show(result: dict) -> None:
    st.subheader("Cenários")
    scenarios = result["scenarios"]
    table = scenario_table(scenarios)
    st.altair_chart(value_bars(table, "nome", "pnl", "texto", "Cenário", EFFECTS), width="stretch")
    st.caption(
        "Ganho ou perda da carteira, e a parte da exposição. Os cenários não têm probabilidade: "
        "mostram o tamanho da perda, não a chance de ela acontecer."
    )
    by_class, shocks = st.tabs(["Por classe (R$)", "O que muda em cada cenário"])
    by_class.dataframe(
        class_view(scenarios, table["nome"].tolist(), "Cenário"), hide_index=True, width="stretch"
    )
    shocks.dataframe(shocks_view(scenarios), hide_index=True, width="stretch")

    st.subheader("Piores dias do último ano")
    days = result["worst_days"]
    if not days:
        st.info("A carteira não teria perdido em nenhum dia.")
        return
    table = worst_table(days)
    st.altair_chart(value_bars(table, "nome", "pnl", "texto", "Dia", EFFECTS), width="stretch")
    st.caption("A carteira de hoje com as variações daqueles dias, sem o spread de crédito.")
    with st.expander("Ver por classe (R$)"):
        st.dataframe(
            class_view(days, table["nome"].tolist(), "Dia"), hide_index=True, width="stretch"
        )


header("Stress", "Quanto a carteira perderia em uma crise.")
result = on_demand("stress", "Calcular stress")
if result:
    show(result)
