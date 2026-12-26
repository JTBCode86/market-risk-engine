"""Tabelas da carteira, a partir das posicoes devolvidas pela API."""

import pandas as pd
from pandas.io.formats.style import Styler

from formatting import CLASSES, brl, number, percent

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
    "bid": "Bid (R$)",
    "ask": "Ask (R$)",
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
    "Bid (R$)": number,
    "Ask (R$)": number,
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
