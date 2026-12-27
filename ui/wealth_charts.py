"""Graficos do patrimonio com aportes e da distancia do ultimo pico."""

import altair as alt
import pandas as pd

from charts import BAR_COLOR, HURTS_COLOR
from daily_charts import THOUSANDS
from formatting import brl, percent

PORTFOLIO, SELIC, INVESTED = "Carteira", "Selic", "Dinheiro aplicado"
_LINES = {PORTFOLIO: "value", SELIC: "selic", INVESTED: "invested"}
_COLORS = [BAR_COLOR, "#ee9a24", "#9a9a9a"]
_AXIS = alt.Axis(format="%m/%Y", labelAngle=0, grid=False)


def wealth_table(daily: list[dict]) -> pd.DataFrame:
    """Uma linha por dia e por serie, com o valor ja escrito em reais."""
    table = pd.DataFrame(daily)
    table["dia"] = pd.to_datetime(table["day"])
    parts = [
        pd.DataFrame({"dia": table["dia"], "serie": name, "valor": table[column]})
        for name, column in _LINES.items()
    ]
    lines = pd.concat(parts, ignore_index=True)
    lines["texto"] = lines["valor"].map(brl)
    return lines


def wealth_chart(table: pd.DataFrame) -> alt.Chart:
    names = list(_LINES)
    return (
        alt.Chart(table)
        .mark_line(size=2)
        .encode(
            x=alt.X("dia:T", title=None, axis=_AXIS),
            y=alt.Y("valor:Q", title="R$", axis=alt.Axis(labelExpr=THOUSANDS)),
            color=alt.Color(
                "serie:N",
                title=None,
                scale=alt.Scale(domain=names, range=_COLORS),
                legend=alt.Legend(orient="top"),
            ),
            # o tracejado separa as linhas tambem sem as cores
            strokeDash=alt.StrokeDash(
                "serie:N",
                title=None,
                scale=alt.Scale(domain=names, range=[[1, 0], [6, 3], [2, 2]]),
                legend=alt.Legend(orient="top"),
            ),
            tooltip=[
                alt.Tooltip("dia:T", title="Dia", format="%d/%m/%Y"),
                alt.Tooltip("serie:N", title="Série"),
                alt.Tooltip("texto:N", title="Valor"),
            ],
        )
        .properties(height=340)
    )


def drawdown_chart(daily: list[dict]) -> alt.Chart:
    table = pd.DataFrame(daily)
    table["dia"] = pd.to_datetime(table["day"])
    table["texto"] = table["drawdown"].map(percent)
    return (
        alt.Chart(table)
        .mark_area(color=HURTS_COLOR, opacity=0.35, line={"color": HURTS_COLOR, "size": 1.5})
        .encode(
            x=alt.X("dia:T", title=None, axis=_AXIS),
            y=alt.Y("drawdown:Q", title="Abaixo do pico", axis=alt.Axis(format="%")),
            tooltip=[
                alt.Tooltip("dia:T", title="Dia", format="%d/%m/%Y"),
                alt.Tooltip("texto:N", title="Abaixo do pico"),
            ],
        )
        .properties(height=200)
    )
