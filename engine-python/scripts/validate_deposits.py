"""Compara a correcao de CDB, LCI e LCA com a Calculadora do Cidadao, do Banco Central.

Uso: `python scripts/validate_deposits.py`. Os casos foram consultados a mao e estao em
tests/bcb_calculator.csv; o script so baixa a Selic e o IPCA, das mesmas fontes do sistema.
Resultados comentados em docs/VALIDACAO_FASE2.md.
"""

from __future__ import annotations

import sys
from pathlib import Path

from market_risk_engine.curve_data import default_cache_dir
from market_risk_engine.index_data import IndexProvider

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from bcb_cases import load_cases


def main() -> None:
    indexes = IndexProvider(default_cache_dir())
    failed = 0
    print("Diferenca em R$ para cada R$ 10.000 aplicados")
    for case in load_cases():
        difference = case.difference(indexes)
        passed = abs(difference) < case.tolerance
        failed += not passed
        print(f"  {case!s:32} {10_000 * case.factor * difference:+8.2f} {'' if passed else 'FORA'}")
    if failed:
        raise SystemExit(f"{failed} casos fora da tolerancia")


if __name__ == "__main__":
    main()
