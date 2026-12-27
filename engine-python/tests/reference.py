"""Teste de referencia: o resultado completo de tres carteiras, guardado em `tests/expected`.

O mercado e sempre o de `frozen_market`. Se um numero mudar, foi o calculo que mudou.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass
from datetime import date
from enum import Enum
from io import StringIO
from pathlib import Path

import numpy as np
import pandas as pd
from frozen_market import AS_OF, frozen_sources

from market_risk_engine.backtest import compute_backtest
from market_risk_engine.income import compute_income
from market_risk_engine.portfolio import Portfolio
from market_risk_engine.stress import compute_stress
from market_risk_engine.var_report import compute_var_report
from market_risk_engine.wealth import compute_wealth

EXPECTED = Path(__file__).parent / "expected"
EXAMPLE = Path(__file__).parents[2] / "examples" / "carteira_demo.csv"
# os contratos sao ficticios: so o codigo da debenture e os dos FIIs existem
PUBLIC = """asset_type,ticker,quantity,price,maturity,rate,index,nominal,coupon_months
ACAO,ABCD3,500,40,,,,,
FII,HGLG11,10,160,,,,,
FII,RBVA11,100,9,,,,,
DEBENTURE,CPLDA1,20,1000,2030-12-15,0.012,CDI+,1000,6
"""
PUBLIC_PRICES = {"ABCD3": 40, "HGLG11": 160, "RBVA11": 9}
# o que falta nas outras duas: posicao repetida, acao nova com substituto, os demais titulos e
# indexadores, credito em parcelas, FII com amortizacao, put americana e venda de opcao
VARIETY = """asset_type,ticker,quantity,price,maturity,rate,index,nominal,coupon_months,\
amortization,rating,strike,option_type,exercise_style,underlying,underlying_price,bid,ask
ACAO,ABCD3,300,40,,,,,,,,,,,,,,
ACAO,ABCD3,200,40,,,,,,,,,,,,,,
ACAO,NOVO3,400,25,,,,,,,,,,,,,,
FII,AUGM11,1000,6,,,,,,,,,,,,,,
RENDA_FIXA,LFT2029,1,20544,2029-03-01,,,,,,,,,,,,,
RENDA_FIXA,NTNF2035,10,868,2035-01-01,,,,,,,,,,,,,
RENDA_FIXA,NTNBP2040,5,1836,2040-08-15,,,,,,,,,,,,,
RENDA_FIXA,CDB PRE,10,1000,2029-06-15,0.14,PRE,,,,,,,,,,,
RENDA_FIXA,CDB MAIS,10,1000,2028-06-15,0.02,CDI+,,,,,,,,,,,
RENDA_FIXA,LCA IPCA,10,1000,2030-06-17,0.06,IPCA,,,,,,,,,,,
DEBENTURE,CPLDA1,10,1000,2030-12-15,0.08,IPCA,1000,6,LINEAR,AA,,,,,,,
CRA,CRA PARCELAS,10,1000,2031-05-15,1.10,CDI,1000,3,LINEAR,A,,,,,,,
OPCAO,ABCD PUT,500,6,2027-12-17,,,,,,,44,PUT,AMERICAN,ABCD3,40,5.9,6.1
OPCAO,ABCD CALL,-200,4,2027-12-17,,,,,,,50,CALL,EUROPEAN,ABCD3,40,3.9,4.3
"""
VARIETY_PRICES = {"ABCD3": 40, "NOVO3": 25, "AUGM11": 6}
DIVIDENDS = """ticker,type,record_date,payment_date,amount
ABCD3,DIVIDENDO,2025-04-22,2025-05-15,0.90
ABCD3,JCP,2025-12-19,2026-01-30,0.45
ABCD3,JCP,2026-08-14,,0.32
NOVO3,DIVIDENDO,2026-03-31,2026-04-15,0.60
"""
# o preco DEMO ja e ajustado: aqui os proventos entram so na renda; os de DEMO4 sao ficticios
DEMO_DIVIDENDS = """ticker,type,record_date,payment_date,amount
DEMO3,DIVIDENDO,2025-11-28,2025-12-10,0.50
DEMO3,JCP,2026-05-29,2026-06-15,0.40
"""
PORTFOLIOS = {
    "demo": "a carteira de exemplo, com precos DEMO",
    "public": "uma debenture e dois FIIs com dados da CVM",
    "variety": "os casos que faltam nas outras duas",
}
# folga para o arredondamento: entre Windows e Linux, a maior diferenca medida foi 3e-10
TOLERANCE = 1e-8
# o lado sem o valor: uma posicao ou um dia que entrou ou saiu do calculo
ABSENT = "(nao existe)"
# o que identifica um item de lista; assim, um dia a mais nao desloca os seguintes
_LABELS = ("day", "month", "ticker", "asset_class", "method", "confidence", "horizon_days")
_MAIN = {
    "VaR historico, 99%, 1 dia": "var.results[historical 0.99 1].amount",
    "VaR parametrico, 99%, 1 dia": "var.results[parametric 0.99 1].amount",
    "VaR Monte Carlo, 99%, 1 dia": "var.results[monte_carlo 0.99 1].amount",
    "CVaR historico, 99%, 1 dia": "var.results[historical 0.99 1].cvar",
    "Excecoes do VaR historico, 99%": "backtest.results[historical 0.99].exceptions",
    "Cenario de crise": "stress.scenarios[0].pnl",
    "Patrimonio final": "wealth.final",
    "Maior queda": "wealth.max_drawdown.pct",
    "Renda dos FIIs": "income.income",
    "Proventos das acoes": "income.stock_income",
}


@dataclass(frozen=True)
class Difference:
    path: str
    before: object
    after: object
    """`ABSENT` se o valor so existe em um dos lados."""

    def __str__(self) -> str:
        return f"{self.path}: {_text(self.before)} -> {_text(self.after)}"


def calculate(name: str, cache_dir: Path) -> dict:
    """Tudo o que o motor calcula para a carteira, como sai do JSON."""
    text, prices, options = EXAMPLE.read_text(encoding="utf-8-sig"), None, {}
    dividends = {"demo": DEMO_DIVIDENDS, "variety": DIVIDENDS}.get(name)
    if name == "public":
        text, prices, options = PUBLIC, PUBLIC_PRICES, {"csv_adjusted": False}
    elif name == "variety":
        text, prices = VARIETY, VARIETY_PRICES
        options = {"csv_adjusted": False, "proxies": "NOVO3=ABCD3, NTNBP2040=NTNBP2035"}
    portfolio = Portfolio.from_csv(StringIO(text))
    sources = frozen_sources(cache_dir, fictitious_prices(prices) if prices else None)
    reports = {
        "var": compute_var_report(portfolio, sources, AS_OF),
        "backtest": compute_backtest(portfolio, sources, AS_OF),
        "stress": compute_stress(portfolio, sources, AS_OF),
        "wealth": compute_wealth(portfolio, sources, AS_OF, months=24, monthly=1000,
                                 dividends_csv=dividends, **options),
        "income": compute_income(
            portfolio, sources, AS_OF, months=24, dividends_csv=dividends
        ),
    }  # fmt: skip
    result = {key: asdict(report) for key, report in reports.items()}
    return json.loads(json.dumps(result, default=_plain, allow_nan=False))


def fictitious_prices(start: dict[str, float]) -> str:
    """Precos em CSV a partir dos valores de `start`, sempre os mesmos."""
    days = pd.bdate_range(end=AS_OF, periods=560)
    steps = np.random.default_rng(1).normal(0, 0.01, (len(days), len(start)))
    prices = pd.DataFrame(
        list(start.values()) * np.exp(steps.cumsum(axis=0)),
        index=days.strftime("%Y-%m-%d"),
        columns=list(start),
    )
    if "NOVO3" in prices:
        # estreou na bolsa em outubro de 2025
        prices.loc[prices.index < "2025-10-01", "NOVO3"] = np.nan
        # um buraco de 3 datas, o maior que o sistema preenche
        prices.iloc[-100:-97, prices.columns.get_loc("NOVO3")] = np.nan
    return prices.rename_axis("date").to_csv()


def load(name: str) -> dict:
    return json.loads(_path(name).read_text(encoding="utf-8"))


def save(name: str, result: dict) -> None:
    EXPECTED.mkdir(exist_ok=True)
    _path(name).write_text(_format(result) + "\n", encoding="utf-8", newline="\n")


def exists(name: str) -> bool:
    return _path(name).exists()


def compare(expected: dict, actual: dict) -> list[Difference]:
    """O que mudou, inclusive valores que surgiram, sumiram ou trocaram de ordem."""
    before, after = flatten(expected), flatten(actual)
    differences = [
        Difference(path, before.get(path, ABSENT), after.get(path, ABSENT))
        for path in before | after
        if path not in before or path not in after or not _same(before[path], after[path])
    ]
    if not differences and list(before) != list(after):
        moved = next(pair for pair in zip(before, after, strict=True) if pair[0] != pair[1])
        differences.append(Difference("ordem das listas", *moved))
    return differences


def describe(name: str, expected: dict, actual: dict, limit: int = 10) -> str:
    """As diferencas em texto: quantas, os numeros principais e as primeiras da lista."""
    differences = compare(expected, actual)
    if not differences:
        return f"{name}: sem diferencas"
    counts: dict[str, int] = {}
    for item in differences:
        area = item.path.split(".")[0]
        counts[area] = counts.get(area, 0) + 1
    areas = ", ".join(f"{area} {count}" for area, count in counts.items())
    lines = [f"{name} ({PORTFOLIOS[name]}): valores diferentes: {len(differences)} ({areas})"]
    added = sum(item.before == ABSENT for item in differences)
    removed = sum(item.after == ABSENT for item in differences)
    if added or removed:
        lines.append(f"Destes, {added} entraram no resultado e {removed} sairam.")
    changed = {item.path: item for item in differences}
    main = [
        f"  {label}: {_text(changed[path].before)} -> {_text(changed[path].after)}"
        for label, path in _MAIN.items()
        if path in changed
    ]
    lines += ["Numeros principais:", *main] if main else ["Nenhum numero principal mudou."]
    lines += ["Primeiras diferencas:", *(f"  {item}" for item in differences[:limit])]
    if len(differences) > limit:
        lines.append(f"  e mais {len(differences) - limit}")
    return "\n".join(lines)


def flatten(value, path: str = "") -> dict[str, object]:
    """Cada valor com o seu caminho, como `var.results[historical 0.99 1].amount`."""
    if isinstance(value, dict):
        # a ordem dos campos nao importa; a das listas, sim
        items = [(f"{path}.{key}" if path else key, value[key]) for key in sorted(value)]
    elif isinstance(value, list):
        labels = [_label(item) for item in value]
        if None in labels or len(set(labels)) < len(labels):
            labels = [str(i) for i in range(len(value))]
        items = [(f"{path}[{label}]", item) for label, item in zip(labels, value, strict=True)]
    else:
        return {path: value}
    if not items:
        return {path: "vazio"}
    return {key: leaf for name, item in items for key, leaf in flatten(item, name).items()}


def _label(item) -> str | None:
    if not isinstance(item, dict):
        return None
    return " ".join(str(item[key]) for key in _LABELS if key in item) or item.get("name")


def _same(before, after) -> bool:
    numbers = [isinstance(v, int | float) and not isinstance(v, bool) for v in (before, after)]
    if all(numbers):
        return math.isclose(before, after, rel_tol=TOLERANCE, abs_tol=1e-10)
    return type(before) is type(after) and before == after


def _text(value) -> str:
    return f"{value:.10g}" if isinstance(value, float) else str(value)


def _plain(value) -> str:
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Enum):
        return value.value
    raise TypeError(f"tipo sem formato na referencia: {type(value).__name__}")


def _format(value, indent: str = "") -> str:
    """JSON com um item por linha: no PR, cada linha alterada e um item que mudou."""
    items = value.values() if isinstance(value, dict) else value
    if not isinstance(value, dict | list) or not any(isinstance(v, dict | list) for v in items):
        return json.dumps(value, ensure_ascii=False)
    inner = indent + " "
    if isinstance(value, dict):
        lines = [f"{inner}{json.dumps(key)}: {_format(v, inner)}" for key, v in value.items()]
        return "{\n" + ",\n".join(lines) + f"\n{indent}}}"
    return "[\n" + ",\n".join(inner + _format(v, inner) for v in value) + f"\n{indent}]"


def _path(name: str) -> Path:
    return EXPECTED / f"{name}.json"
