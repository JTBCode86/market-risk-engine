import streamlit as st

from calculation import header, needs_report
from daily_charts import daily_chart, daily_table, histogram, histogram_table
from formatting import brl, percent
from var_report import pick


def show(report: dict) -> None:
    daily = report["daily"]
    st.caption(
        "Resultado que a carteira de hoje teria em cada dia do último ano, sem o spread de "
        "crédito. É a base do VaR histórico."
    )
    st.subheader("Dia a dia")
    st.altair_chart(daily_chart(daily_table(daily)), width="stretch")

    st.subheader("Distribuição, VaR e CVaR")
    confidence = st.radio(
        "Confiança", [0.99, 0.95], format_func=lambda c: percent(c, 0), horizontal=True
    )
    (result,) = pick(report["results"], confidence, 1, "historical")
    var, cvar = result["market_amount"], result["market_cvar"]
    pnl = [day["pnl"] for day in daily]
    st.altair_chart(histogram(histogram_table(pnl, var), var, cvar), width="stretch")
    beyond = sum(value < -var for value in pnl)
    st.markdown(
        f"Em **{beyond} de {len(pnl)} dias**, a perda passou do VaR histórico de 1 dia, de "
        f"{brl(var)}. O CVaR, de {brl(cvar)}, é a perda média nos piores {percent(1 - confidence, 0)} dos casos."
    )
    if result["spread_amount"]:
        st.caption(
            f"A tela VaR mostra {brl(result['amount'])} porque soma {brl(result['spread_amount'])} "
            "do risco de spread de crédito, que não tem histórico diário."
        )


header("Retornos", "Como teria sido cada dia do último ano, com a carteira de hoje.")
report = needs_report()
if report:
    show(report)
