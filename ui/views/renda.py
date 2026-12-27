import pandas as pd
import streamlit as st

from calculation import header, needs_portfolio
from formatting import brl, number, percent
from income_charts import income_chart, income_table, month_name
from on_demand import on_demand

PERIODS = {12: "1 ano", 24: "2 anos", 36: "3 anos", 60: "5 anos"}
REASONS = {
    "missing": "Informe não publicado ou sem preencher",
    "negative": "Valor negativo",
    "too_high": "Valor alto demais: mais de 10% de renda ou 100% de amortização no mês",
    "repeated": "O mesmo valor como renda e como amortização",
    "unit_changed": "As cotas foram divididas ou agrupadas neste mês",
    "bad_unit_value": "O valor da cota falta ou mudou demais de um mês para o outro",
}


def notices(result: dict) -> None:
    if result["demo"]:
        st.info(f"Renda fictícia, só para demonstração: {', '.join(result['demo'])}.")
    if result["not_found"]:
        st.warning(
            f"A CVM não tem informes com o código de {', '.join(result['not_found'])}. A renda "
            "deles não está na soma."
        )
    if result["discarded"]:
        count = len(result["discarded"])
        text = "1 mês ficou" if count == 1 else f"{count} meses ficaram"
        st.warning(f"{text} fora da soma por falta de um valor confiável. A renda pode ser maior.")
        with st.expander("Ver os meses descartados"):
            st.dataframe(
                pd.DataFrame(
                    [
                        (item["ticker"], month_name(item["month"]), REASONS[item["reason"]])
                        for item in result["discarded"]
                    ],
                    columns=["FII", "Mês", "Motivo"],
                ),
                hide_index=True,
                width="stretch",
            )


def funds_view(funds: list[dict], months: int) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "FII": item["ticker"],
                "Fundo": item["name"],
                "Cotas": number(item["quantity"], 0),
                "Renda por cota": brl(item["income_per_unit"]),
                "Renda": brl(item["income"]),
                "Sobre o valor atual": _share(item["income_yield"]),
                "Amortização": brl(item["amortization"]),
                "Meses com renda": f"{item['paid_months']} de {months}",
            }
            for item in funds
        ]
    )


def _share(value: float | None) -> str:
    return "-" if value is None else percent(value)


def show(result: dict) -> None:
    st.caption(
        f"De {month_name(result['start'])} a {month_name(result['end'])}, com as cotas que você "
        "tem hoje. Se você comprou no meio do período, recebeu menos do que isto."
    )
    notices(result)
    if not result["funds"]:
        return
    total, average, returned = st.columns(3)
    total.metric("Renda no período", brl(result["income"]), border=True)
    average.metric("Média por mês", brl(result["income"] / result["months"]), border=True)
    returned.metric(
        "Amortização",
        brl(result["amortization"]),
        help="Devolução de parte do dinheiro investido. Não é renda: a cota passa a valer menos.",
        border=True,
    )
    if result["income_yield"] is not None:
        share = percent(result["income_yield"])
        st.markdown(f"A renda equivale a **{share}** do valor atual dos FIIs no período inteiro.")
    st.altair_chart(income_chart(income_table(result["by_month"])), width="stretch")

    st.subheader("Por fundo")
    st.dataframe(
        funds_view(result["funds"], result["months"]), hide_index=True, width="stretch"
    )
    st.subheader("Por ano")
    st.dataframe(
        pd.DataFrame(
            [
                (item["month"][:4], brl(item["income"]), brl(item["amortization"]))
                for item in result["by_year"]
            ],
            columns=["Ano", "Renda", "Amortização"],
        ),
        hide_index=True,
        width="stretch",
    )
    st.caption(
        "O primeiro e o último ano podem estar incompletos. Os valores são calculados com o que "
        "cada fundo informa à CVM por mês, e não com o extrato: um mês sem renda pode ser um "
        "pagamento que o fundo não informou. Impostos não são descontados. Fonte: CVM, dados "
        "abertos, licença ODbL."
    )


header("Renda", "Quanto os FIIs da carteira pagaram?")
if needs_portfolio():
    period = st.selectbox("Período", list(PERIODS), format_func=PERIODS.get)
    result = on_demand("income", "Calcular renda", {"months": period})
    if result:
        show(result)
