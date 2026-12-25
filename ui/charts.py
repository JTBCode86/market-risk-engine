"""Grafico de barras usado em mais de uma tela."""

import altair as alt
import pandas as pd

BAR_COLOR, TEXT_COLOR = "#7c5cf5", "#808080"
# piora e melhora: distinguiveis tambem por quem tem daltonismo
HURTS_COLOR, HELPS_COLOR = "#ee6a24", "#2f86eb"


def value_bars(
    table: pd.DataFrame,
    name: str,
    value: str,
    text: str,
    title: str,
    effects: tuple[str, str] | None = None,
) -> alt.LayerChart:
    """Uma barra por linha, na ordem da tabela, com o texto ao lado; aceita valores negativos.

    `effects` sao os nomes do que piora e do que melhora, escritos na coluna `efeito` da tabela.
    """
    base = alt.Chart(table).encode(
        y=alt.Y(
            f"{name}:N",
            sort=None,
            title=None,
            axis=alt.Axis(ticks=False, domain=False, labelLimit=240),
        ),
        tooltip=[alt.Tooltip(f"{name}:N", title=title), alt.Tooltip(f"{text}:N", title="Valor")],
    )
    low, high = min(table[value].min(), 0), max(table[value].max(), 0)
    # folga a direita para o texto; sem nenhum valor, qualquer escala serve
    domain = [low, high + 0.35 * ((high - low) or 1)]
    scale = alt.Scale(domain=domain, nice=False)
    bars = base.mark_bar(height=18, cornerRadiusEnd=4, color=BAR_COLOR).encode(
        x=alt.X(f"{value}:Q", axis=None, scale=scale)
    )
    if effects:
        colors = alt.Scale(domain=list(effects), range=[HURTS_COLOR, HELPS_COLOR])
        legend = alt.Legend(orient="top")
        bars = bars.encode(color=alt.Color("efeito:N", title=None, scale=colors, legend=legend))
    # o texto de um valor negativo parte do zero, para nao cair sobre a barra
    labels = (
        base.transform_calculate(fim=f"max(datum.{value}, 0)")
        .mark_text(align="left", dx=8, color=TEXT_COLOR, size=13)
        .encode(x=alt.X("fim:Q", axis=None, scale=scale), text=f"{text}:N")
    )
    return (bars + labels).properties(height=alt.Step(34))
