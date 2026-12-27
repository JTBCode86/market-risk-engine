"""Correcoes feitas a mao na Calculadora do Cidadao, do Banco Central, em 27/12/2026.

https://www3.bcb.gov.br/CALCIDADAO, em "Correcao de valores". `bcb_calculator.csv` guarda o "indice
de correcao no periodo", com as 8 casas que ela mostra. No IPCA ela pede meses: de 01/2025 a
12/2025 e a correcao entre 15/01/2025 e 15/01/2026, os dias em que o VNA da NTN-B muda.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from market_risk_engine.deposits import Deposit, DepositIndex
from market_risk_engine.fixed_income_history import accrued_levels
from market_risk_engine.index_data import IndexProvider

# ate o fim de 2018 o CDI rendia um pouco menos que a Selic, que o sistema usa no lugar dele
CDI_BELOW_SELIC_UNTIL = date(2018, 12, 31)
LAST_DAY = date(2026, 12, 23)


@dataclass(frozen=True)
class Case:
    index: str
    share: float
    start: date
    end: date
    factor: float

    @property
    def tolerance(self) -> float:
        if self.index == "IPCA":
            return 1e-5  # ela multiplica as taxas mensais, que tem 2 casas; o sistema usa o indice
        if self.index == "CDI" and self.start <= CDI_BELOW_SELIC_UNTIL:
            return 2.5e-4
        return 1e-8  # o arredondamento da calculadora

    def difference(self, indexes: IndexProvider) -> float:
        """Quanto o sistema fica acima da calculadora, como fracao do valor."""
        if self.index == "IPCA":
            deposit, days = Deposit(DepositIndex.IPCA, 0.0, self.end), [self.start, self.end]
        else:
            # como no sistema, ha dias depois do fim: a taxa do ultimo dia nao pode entrar nele
            deposit = Deposit(DepositIndex.CDI, self.share, self.end)
            days = sorted({self.start, self.end, LAST_DAY})
        return accrued_levels(deposit, days, indexes)[1] / self.factor - 1

    def __str__(self) -> str:
        share = f"{self.share:.0%} " if self.index == "CDI" else ""
        return f"{share}{self.index} {self.start} {self.end}"


def load_cases() -> list[Case]:
    with (Path(__file__).parent / "bcb_calculator.csv").open(encoding="utf-8") as file:
        return [
            Case(
                row["index"],
                float(row["share"] or 1),
                date.fromisoformat(row["start"]),
                date.fromisoformat(row["end"]),
                float(row["factor"]),
            )
            for row in csv.DictReader(file)
        ]
