"""Grafico da renda mensal dos FIIs, com a amortizacao separada."""

import altair as alt
import pandas as pd

from charts import BAR_COLOR
from daily_charts import THOUSANDS
from formatting import brl

INCOME, RETURNED = "Renda", "Amortização"


def month_name(day: str) -> str:
    """2026-03-01 vira 03/2026."""
    return f"{day[5:7]}/{day[:4]}"


def income_table(by_month: list[dict]) -> pd.DataFrame:
    """Uma linha por mes e tipo; sem amortizacao, so a renda."""
    kinds = [(INCOME, "income")]
    if any(item["amortization"] for item in by_month):
        kinds.append((RETURNED, "amortization"))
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
                scale=alt.Scale(domain=kinds, range=[BAR_COLOR, "#ee9a24"][: len(kinds)]),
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
