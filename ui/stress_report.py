"""Tabelas da tela de stress, a partir do resultado devolvido pela API."""

from datetime import date

import pandas as pd
from pandas.io.formats.style import Styler

from formatting import CLASSES, brl, number, percent

SCENARIOS = {
    "market_crisis": "Crise de mercado",
    "rates_up": "Alta de juros",
    "credit_crisis": "Crise de crédito",
    "rally": "Alta do mercado",
}
SHOCKS = {
    "stocks": "Ações",
    "funds": "FIIs",
    "nominal_rates": "Juros prefixados e DI",
    "real_rates": "Juros reais",
    "spread": "Spread de crédito",
    "volatility": "Volatilidade",
}
EFFECTS = ("Perda", "Ganho")
# somados as taxas, e nao proporcionais a elas
POINTS = ("nominal_rates", "real_rates", "spread")


def scenario_table(scenarios: list[dict]) -> pd.DataFrame:
    names = [item["scenario"]["name"] for item in scenarios]
    return _with_text(scenarios, [SCENARIOS.get(name, name) for name in names])


def worst_table(days: list[dict]) -> pd.DataFrame:
    return _with_text(days, [f"{date.fromisoformat(item['day']):%d/%m/%Y}" for item in days])


def _with_text(items: list[dict], names: list[str]) -> pd.DataFrame:
    table = pd.DataFrame({"nome": names, "pnl": [item["pnl"] for item in items]})
    table["efeito"] = [EFFECTS[item["pnl"] >= 0] for item in items]
    table["texto"] = [f"{brl(item['pnl'])} ({percent(item['pct'])})" for item in items]
    return table


def shocks_view(scenarios: list[dict]) -> pd.DataFrame:
    """O que muda em cada cenario, uma linha por cenario."""
    rows = []
    for item in scenarios:
        scenario = item["scenario"]
        row = {"Cenário": SCENARIOS.get(scenario["name"], scenario["name"])}
        for shock, title in SHOCKS.items():
            value = number(scenario[shock] * 100, 1)
            unit = " p.p." if shock in POINTS else "%"
            row[title] = f"{'+' if scenario[shock] > 0 else ''}{value}{unit}"
        rows.append(row)
    return pd.DataFrame(rows)


def class_view(items: list[dict], names: list[str], title: str) -> Styler:
    """Resultado de cada classe, uma linha por cenario ou dia."""
    rows = [
        {title: name}
        | {CLASSES[part["asset_class"]]: part["pnl"] for part in item["by_class"]}
        | {"Total": item["pnl"]}
        for name, item in zip(names, items, strict=True)
    ]
    table = pd.DataFrame(rows)
    return table.style.format(number, subset=[column for column in table if column != title])
