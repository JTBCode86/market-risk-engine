"""Compara CDB, LCI e LCA com fontes de fora do projeto.

Uso: `python scripts/validate_deposits.py`. Leva cerca de meio minuto.

1. O valor de mercado, usado no VaR, contra os precos oficiais do Tesouro Direto no ultimo ano do
   recorte dos testes (tests/treasury_equivalents.py).
2. A correcao, usada no patrimonio, contra a Calculadora do Cidadao, do Banco Central. Os casos
   foram consultados a mao (tests/bcb_calculator.csv); o script so baixa a Selic e o IPCA.
"""

from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

from market_risk_engine.curve_data import default_cache_dir
from market_risk_engine.index_data import IndexProvider

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from bcb_cases import load_cases
from treasury_equivalents import compare, load_year


def main() -> None:
    compare_market_values()
    compare_accrual()


def compare_market_values() -> None:
    year = load_year()
    for on_curve in (True, False):
        found = defaultdict(list)
        for day, market in year.items():
            for bond, values in compare(day, market, on_curve).items():
                found[bond].append(values)
        print(f"Valor de mercado, com o titulo {'na' if on_curve else 'fora da'} curva")
        print("  titulo: diferenca mediana e maxima | perda diaria de 95% (CDB, oficial), em %")
        for bond, values in sorted(found.items(), key=lambda x: (x[0].kind.value, x[0].maturity)):
            model, official = np.array(values).T
            difference = np.abs(model / official - 1) * 100
            losses = [-np.quantile(np.diff(v) / v[:-1], 0.05) * 100 for v in (model, official)]
            print(
                f"  {bond.kind.value:15} {bond.maturity} {np.median(difference):.4f} "
                f"{difference.max():.4f} | {losses[0]:.2f} {losses[1]:.2f}"
            )


def compare_accrual() -> None:
    indexes = IndexProvider(default_cache_dir())
    failed = 0
    print("Correcao: diferenca em R$ para cada R$ 10.000 aplicados")
    for case in load_cases():
        difference = case.difference(indexes)
        passed = abs(difference) < case.tolerance
        failed += not passed
        print(f"  {case!s:32} {10_000 * case.factor * difference:+8.2f} {'' if passed else 'FORA'}")
    if failed:
        raise SystemExit(f"{failed} casos fora da tolerancia")


if __name__ == "__main__":
    main()
