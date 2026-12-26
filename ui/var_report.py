"""Tabelas da tela de VaR, a partir do resultado devolvido pela API."""

from collections import Counter
from datetime import date

import pandas as pd
from pandas.io.formats.style import Styler

from formatting import CLASSES, METHODS, brl, number, percent

# nomes de uma contribuicao positiva e de uma negativa
EFFECTS = ("Aumenta o risco", "Protege a carteira")


def pick(items: list[dict], confidence: float, days: int, method: str | None = None) -> list[dict]:
    """Os itens da confianca e do prazo escolhidos e, se informado, do metodo."""
    return [
        item
        for item in items
        if (item["confidence"], item["horizon_days"]) == (confidence, days)
        and method in (None, item["method"])
    ]


def methods_table(results: list[dict]) -> Styler:
    """Compara os metodos para a mesma confianca e prazo."""
    table = pd.DataFrame(
        {
            "Método": [METHODS[r["method"]] for r in results],
            "VaR (R$)": [r["amount"] for r in results],
            "VaR (% da exposição)": [r["pct"] for r in results],
            "CVaR (R$)": [r["cvar"] for r in results],
        }
    )
    formats = {"VaR (R$)": number, "VaR (% da exposição)": _pct, "CVaR (R$)": number}
    return table.style.format(formats)


def class_table(items: list[dict]) -> pd.DataFrame:
    """VaR de cada classe isolada, do maior para o menor."""
    table = pd.DataFrame(items)
    table["classe"] = table["asset_class"].map(CLASSES)
    table["texto"] = table["amount"].map(brl)
    return table.sort_values("amount", ascending=False, ignore_index=True)


def contribution_table(items: list[dict]) -> pd.DataFrame:
    """Uma linha por posicao, da que mais aumenta o risco para a que mais protege."""
    table = pd.DataFrame(items)
    repeated = Counter(item["ticker"] for item in items)
    table["ativo"] = [_name(item, repeated[item["ticker"]] > 1) for item in items]
    table["classe"] = table["asset_class"].map(CLASSES)
    table["efeito"] = [EFFECTS[item["component"] < 0] for item in items]
    table["texto"] = [f"{brl(i['component'])} ({percent(i['share'] or 0)})" for i in items]
    return table.sort_values("component", ascending=False, ignore_index=True)


def _name(item: dict, repeated: bool) -> str:
    if not repeated or item["maturity"] is None:
        return item["ticker"]
    return f"{item['ticker']} {date.fromisoformat(item['maturity']):%d/%m/%Y}"


def contribution_view(table: pd.DataFrame) -> Styler:
    columns = {
        "ativo": "Ativo",
        "classe": "Classe",
        "exposure": "Exposição (R$)",
        "component": "Contribuição (R$)",
        "share": "Parte do VaR",
        "marginal": "Marginal (R$ por R$ 1)",
    }
    formats = {
        "Exposição (R$)": number,
        "Contribuição (R$)": number,
        "Parte do VaR": percent,
        "Marginal (R$ por R$ 1)": lambda value: number(value, 4),
    }
    return table[list(columns)].rename(columns=columns).style.format(formats, na_rep="")


def liquidity_table(items: list[dict]) -> Styler:
    """Precos de compra e venda e custo de sair de cada posicao; sem cotacao, celulas vazias."""
    table = pd.DataFrame(
        {
            "Ativo": [i["ticker"] for i in items],
            "Classe": [CLASSES[i["asset_type"]] for i in items],
            "Valor (R$)": [i["market_value"] for i in items],
            "Bid (R$)": [i["bid"] for i in items],
            "Ask (R$)": [i["ask"] for i in items],
            "Spread": [i["spread_pct"] for i in items],
            "Custo de sair (R$)": [i["cost"] for i in items],
            "Cotação": [_quote_source(i) for i in items],
        }
    )
    numbers = ["Valor (R$)", "Bid (R$)", "Ask (R$)", "Spread", "Custo de sair (R$)"]
    # uma coluna sem nenhuma cotacao viria como texto
    table[numbers] = table[numbers].astype(float)
    formats = dict.fromkeys(numbers, number) | {"Spread": _pct}
    return table.style.format(formats, na_rep="")


def _quote_source(item: dict) -> str:
    if item["source"] == "treasury":
        return f"Tesouro, {date.fromisoformat(item['quote_day']):%d/%m/%Y}"
    return "Da carteira" if item["source"] else "Não informada"


def _pct(value: float) -> str:
    return percent(value, 2)
