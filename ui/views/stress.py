import streamlit as st

from calculation import header
from charts import value_bars
from on_demand import on_demand
from stress_report import (
    EFFECTS,
    beta_note,
    beta_view,
    class_view,
    scenario_table,
    shocks_view,
    stock_betas,
    worst_table,
)


def show_beta(result: dict) -> None:
    betas, problem = result["betas"], result["beta_problem"]
    if not betas and not problem:
        return
    st.subheader("E se cada ação cair do seu jeito?")
    if problem:
        st.info(f"Resultado pelo beta indisponível: {problem}.")
        return
    st.markdown(
        "Nos cenários acima, todas as ações se movem igual. O **beta** mede quanto cada uma se "
        "moveu, em média, para cada 1% do mercado: acima de 1, ela exagera o movimento; abaixo de "
        "1, amortece."
    )
    scenarios = result["scenarios"]
    st.dataframe(beta_view(scenarios), hide_index=True, width="stretch")
    st.dataframe(
        stock_betas(betas, scenarios[0]["scenario"]["stocks"]), hide_index=True, width="stretch"
    )
    st.caption(
        beta_note(betas) + " Com correlação perto de zero, o beta diz pouco. Em uma crise, ele "
        "pode mudar. FIIs mantêm o choque próprio."
    )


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

    show_beta(result)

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
