"""Grafico da renda mensal, com os FIIs, a amortizacao e as acoes separados."""

import altair as alt
import pandas as pd

from charts import BAR_COLOR
from daily_charts import THOUSANDS
from formatting import brl

INCOME, RETURNED, STOCKS = "Renda dos FIIs", "Amortização", "Proventos das ações"
# a cor e do tipo, e nao da ordem: ela nao muda quando falta um deles
_COLORS = {INCOME: BAR_COLOR, RETURNED: "#ee9a24", STOCKS: "#1f9d8b"}


def month_name(day: str) -> str:
    """2026-03-01 vira 03/2026."""
    return f"{day[5:7]}/{day[:4]}"


def income_table(by_month: list[dict]) -> pd.DataFrame:
    """Uma linha por mes e tipo, so dos tipos que tem algum valor."""
    fields = {INCOME: "income", RETURNED: "amortization", STOCKS: "stock_income"}
    kinds = [(k, key) for k, key in fields.items() if any(item[key] for item in by_month)]
    # sem nenhum valor, o grafico fica vazio, mas com os meses
    kinds = kinds or [(INCOME, "income")]
    return pd.DataFrame(
        [
            {
                "mes": month_name(item["month"]),
                "tipo": kind,
                "valor": item[key],
                "texto": brl(item[key]),
            }
            for kind, key in kinds
            for item in by_month
        ]
    )


def income_chart(table: pd.DataFrame) -> alt.Chart:
    kinds = table["tipo"].unique().tolist()
    return (
        alt.Chart(table)
        .mark_bar(stroke="white", strokeWidth=0.5)
        .encode(
            x=alt.X("mes:N", title=None, sort=None, axis=alt.Axis(labelAngle=0, labelOverlap=True)),
            y=alt.Y("valor:Q", title="R$", axis=alt.Axis(labelExpr=THOUSANDS)),
            color=alt.Color(
                "tipo:N",
                title=None,
                scale=alt.Scale(domain=kinds, range=[_COLORS[k] for k in kinds]),
                legend=alt.Legend(orient="top") if len(kinds) > 1 else None,
            ),
            tooltip=[
                alt.Tooltip("mes:N", title="Mês"),
                alt.Tooltip("tipo:N", title="Tipo"),
                alt.Tooltip("texto:N", title="Valor"),
            ],
        )
        .properties(height=300)
    )
