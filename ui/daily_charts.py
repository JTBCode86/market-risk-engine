"""Graficos do resultado diario da carteira."""

import altair as alt
import numpy as np
import pandas as pd

from charts import BAR_COLOR, TEXT_COLOR
from formatting import brl

BINS = 40
WITHIN, BEYOND = "Dentro do VaR", "Além do VaR"
RESULT_COLOR, BEYOND_COLOR = "#9a9a9a", "#dc3c3d"
# o Vega escreve milhares com virgula
THOUSANDS = "replace(format(datum.value, ',.0f'), /,/g, '.')"


def histogram_table(pnl: list[float], var: float) -> pd.DataFrame:
    """Quantos dias cairam em cada faixa de resultado, separando os que passaram do VaR."""
    values = np.array(pnl)
    edges = np.histogram_bin_edges(values, BINS)
    parts = []
    for group, chosen in ((WITHIN, values[values >= -var]), (BEYOND, values[values < -var])):
        days = np.histogram(chosen, edges)[0]
        parts.append(pd.DataFrame({"de": edges[:-1], "ate": edges[1:], "dias": days, "grupo": group}))
    table = pd.concat(parts, ignore_index=True)
    table = table[table["dias"] > 0].reset_index(drop=True)
    table["faixa"] = [
        f"{brl(low)} a {brl(high)}" for low, high in zip(table["de"], table["ate"], strict=True)
    ]
    # uma faixa cortada pelo VaR tem os dois grupos, um sobre o outro
    table["topo"] = table.groupby("de")["dias"].cumsum()
    table["base"] = table["topo"] - table["dias"]
    return table


def histogram(table: pd.DataFrame, var: float, cvar: float) -> alt.LayerChart:
    height = table["topo"].max() * 1.35
    x_axis = alt.Axis(labelExpr=THOUSANDS, grid=False)
    bars = (
        alt.Chart(table)
        .mark_rect(stroke="white", strokeWidth=0.5)
        .encode(
            x=alt.X("de:Q", title="Resultado do dia (R$)", axis=x_axis),
            x2="ate:Q",
            y=alt.Y("base:Q", title="Dias", scale=alt.Scale(domain=[0, height], nice=False)),
            y2="topo:Q",
            color=_color([WITHIN, BEYOND], [BAR_COLOR, BEYOND_COLOR]),
            tooltip=[
                alt.Tooltip("faixa:N", title="Resultado"),
                alt.Tooltip("dias:Q", title="Dias"),
                alt.Tooltip("grupo:N", title="Situação"),
            ],
        )
    )
    marks = pd.DataFrame(
        {"x": [-var, -cvar], "texto": [f"VaR {brl(var)}", f"CVaR {brl(cvar)}"], "linha": [30, 10]}
    )
    base = alt.Chart(marks).encode(x="x:Q")
    rules = base.mark_rule(color=TEXT_COLOR, size=2, strokeDash=[6, 4])
    # em alturas diferentes, porque os dois podem ficar muito perto
    labels = base.mark_text(align="left", dx=6, color=TEXT_COLOR, size=13).encode(
        y=alt.Y("linha:Q", scale=None), text="texto:N"
    )
    return (bars + rules + labels).properties(height=320)


def daily_table(daily: list[dict], var: list[float] | None = None) -> pd.DataFrame:
    """Uma linha por dia; com o VaR da vespera, marca os dias em que a perda passou dele."""
    table = pd.DataFrame(daily)
    table["dia"] = pd.to_datetime(table["day"])
    table["resultado"] = table["pnl"].map(brl)
    if var is not None:
        table["limite"] = [-value for value in var]
        table["limite_texto"] = [brl(value) for value in var]
        table["grupo"] = np.where(table["pnl"] < table["limite"], BEYOND, WITHIN)
    return table


def daily_chart(table: pd.DataFrame) -> alt.Chart | alt.LayerChart:
    """Barra do resultado de cada dia e, se houver, a linha do VaR calculado na vespera."""
    x = alt.X("dia:T", title=None, axis=alt.Axis(format="%m/%Y", labelAngle=0, grid=False))
    y = alt.Y("pnl:Q", title="R$", axis=alt.Axis(labelExpr=THOUSANDS))
    tooltip = [
        alt.Tooltip("dia:T", title="Dia", format="%d/%m/%Y"),
        alt.Tooltip("resultado:N", title="Resultado"),
    ]
    if "limite" not in table:
        bars = alt.Chart(table).mark_bar(color=BAR_COLOR, size=2)
        return bars.encode(x=x, y=y, tooltip=tooltip).properties(height=280)
    tooltip.append(alt.Tooltip("limite_texto:N", title="VaR da véspera"))
    base = alt.Chart(table).encode(x=x, tooltip=tooltip)
    names, colors = [WITHIN, BEYOND, "VaR"], [RESULT_COLOR, BEYOND_COLOR, BAR_COLOR]
    bars = base.mark_bar(size=2).encode(y=y, color=_color(names, colors))
    line = (
        base.transform_calculate(grupo="'VaR'")
        .mark_line(size=2, interpolate="step")
        .encode(y=alt.Y("limite:Q", title="R$"), color=_color(names, colors))
    )
    # as barras tem 2 pontos de largura; o ponto deixa as excecoes visiveis
    dots = (
        base.transform_filter(alt.datum.grupo == BEYOND)
        .mark_point(filled=True, size=45)
        .encode(y=y, color=_color(names, colors))
    )
    return (bars + line + dots).properties(height=340)


def _color(names: list[str], colors: list[str]) -> alt.Color:
    scale = alt.Scale(domain=names, range=colors)
    return alt.Color("grupo:N", title=None, scale=scale, legend=alt.Legend(orient="top"))
