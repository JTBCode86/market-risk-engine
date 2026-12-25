from datetime import date

import streamlit as st

from calculation import header
from daily_charts import BEYOND, daily_chart, daily_table
from formatting import METHODS, number, percent
from on_demand import on_demand

VERDICTS = {
    "compatible": (st.success, "A quantidade de exceções é compatível com o VaR."),
    "underestimates_risk": (st.error, "Exceções demais: o VaR **subestima** o risco."),
    "overestimates_risk": (st.warning, "Exceções de menos: o VaR **superestima** o risco."),
}


def show(result: dict) -> None:
    start, end = (f"{date.fromisoformat(result[key]):%d/%m/%Y}" for key in ("start", "end"))
    st.caption(
        f"{result['observations']} dias testados, de {start} a {end}. Em cada um, a perda da "
        f"carteira de hoje é comparada com o VaR de 1 dia calculado com os {result['window']} dias "
        "anteriores. O spread de crédito e o Monte Carlo ficam de fora."
    )
    left, right = st.columns(2)
    methods = [method for method in METHODS if method != "monte_carlo"]
    method = left.radio("Método", methods, format_func=METHODS.get, horizontal=True)
    confidence = right.radio(
        "Confiança", [0.99, 0.95], format_func=lambda c: percent(c, 0), horizontal=True
    )
    item = next(
        r for r in result["results"] if (r["method"], r["confidence"]) == (method, confidence)
    )
    found, expected, chance = st.columns(3)
    found.metric("Exceções", item["exceptions"], border=True)
    expected.metric("Esperadas", number(item["expected"], 1), border=True)
    chance.metric(
        "Valor-p (Kupiec)",
        percent(item["kupiec"]["p_value"]),
        help="Chance de um desvio ao menos deste tamanho se o VaR estiver certo. Abaixo de 5%, o "
        "teste reprova o VaR.",
        border=True,
    )
    box, text = VERDICTS[item["kupiec"]["assessment"]]
    box(text)
    table = daily_table(result["daily"], item["var"])
    st.altair_chart(daily_chart(table), width="stretch")
    exceptions = table[table["grupo"] == BEYOND]
    with st.expander("Ver as exceções em tabela"):
        st.dataframe(
            exceptions[["dia", "resultado", "limite_texto"]].rename(
                columns={"dia": "Dia", "resultado": "Resultado", "limite_texto": "VaR da véspera"}
            ),
            hide_index=True,
            width="stretch",
            column_config={"Dia": st.column_config.DateColumn(format="DD/MM/YYYY")},
        )
    st.caption(
        "“Compatível” não prova que o VaR está certo: o teste conta as exceções, mas não vê o "
        "tamanho das perdas nem se elas vieram em dias seguidos."
    )


header("Backtesting", "O VaR teria acertado no passado?")
result = on_demand("backtest", "Calcular backtesting")
if result:
    show(result)
