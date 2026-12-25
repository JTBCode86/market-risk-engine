"""Tabelas e grafico da carteira, a partir das posicoes devolvidas pela API."""

import altair as alt
import pandas as pd
from pandas.io.formats.style import Styler

from formatting import CLASSES, brl, number, percent

LONG_COLOR, TEXT_COLOR = "#338ced", "#808080"
COLUMNS = {
    "asset_type": "Classe",
    "ticker": "Ativo",
    "quantity": "Quantidade",
    "price": "Preço (R$)",
    "market_value": "Valor (R$)",
    "maturity": "Vencimento",
    "rate": "Taxa",
    "index": "Indexador",
    "rating": "Rating",
    "spread": "Spread",
    "option_type": "Tipo",
    "strike": "Strike (R$)",
    "underlying": "Ativo-objeto",
    "underlying_price": "Preço do objeto (R$)",
    "nominal": "Saldo devedor (R$)",
    "coupon_months": "Juros a cada (meses)",
    "amortization": "Amortização",
    "exercise_style": "Exercício",
}
FORMATS = {
    "Quantidade": lambda value: number(value, 0 if value == int(value) else 4),
    "Preço (R$)": number,
    "Valor (R$)": number,
    "Vencimento": lambda value: value.strftime("%d/%m/%Y"),
    "Taxa": lambda value: percent(value, 2),
    "Spread": lambda value: percent(value, 2),
    "Strike (R$)": number,
    "Preço do objeto (R$)": number,
    "Saldo devedor (R$)": number,
    "Juros a cada (meses)": lambda value: number(value, 0),
}


def positions_table(items: list[dict]) -> Styler:
    """Uma linha por posicao, na ordem do arquivo, sem as colunas que ninguem preencheu.

    Os valores continuam numericos por baixo do formato, para a tabela poder ser ordenada.
    """
    table = pd.DataFrame(items)[list(COLUMNS)].dropna(axis="columns", how="all")
    table["asset_type"] = table["asset_type"].map(CLASSES)
    if "maturity" in table:
        table["maturity"] = pd.to_datetime(table["maturity"])
    table = table.rename(columns=COLUMNS)
    formats = {column: f for column, f in FORMATS.items() if column in table}
    return table.style.format(formats, na_rep="")


def class_table(items: list[dict]) -> pd.DataFrame:
    """Valor de cada classe, do maior para o menor; posicoes vendidas descontam."""
    table = pd.DataFrame(items).groupby("asset_type", as_index=False)["market_value"].sum()
    table["classe"] = table["asset_type"].map(CLASSES)
    table["valor"] = table["market_value"].map(brl)
    return table.sort_values("market_value", ascending=False, ignore_index=True)


def class_chart(table: pd.DataFrame) -> alt.LayerChart:
    base = alt.Chart(table).encode(
        y=alt.Y("classe:N", sort=None, title=None, axis=alt.Axis(ticks=False, domain=False)),
        tooltip=[alt.Tooltip("classe:N", title="Classe"), alt.Tooltip("valor:N", title="Valor")],
    )
    largest = table["market_value"].abs().max()
    low = min(table["market_value"].min(), 0)
    # folga a direita para o valor escrito ao lado da barra
    domain = [low, max(table["market_value"].max(), 0) + 0.3 * largest]
    x = alt.X("market_value:Q", axis=None, scale=alt.Scale(domain=domain, nice=False))
    bars = base.mark_bar(height=18, cornerRadiusEnd=4, color=LONG_COLOR).encode(x=x)
    # o texto de uma classe negativa parte do zero, para nao cair sobre a barra
    labels = (
        base.transform_calculate(fim="max(datum.market_value, 0)")
        .mark_text(align="left", dx=8, color=TEXT_COLOR, size=13)
        .encode(x=alt.X("fim:Q", axis=None, scale=alt.Scale(domain=domain, nice=False)), text="valor:N")
    )
    return (bars + labels).properties(height=alt.Step(34))
