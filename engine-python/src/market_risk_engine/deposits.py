"""CDB, LCI e LCA com pagamento unico no vencimento, marcados a mercado pelas curvas do Tesouro.

Desconta pela curva prefixada (ou IPCA), sem spread de credito do banco: o valor tende a ficar
acima do que o mercado pagaria por emissores de maior risco. Impostos nao entram na conta.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum

import numpy as np

from market_risk_engine.business_days import business_days
from market_risk_engine.curve_data import CurveSet
from market_risk_engine.curves import DAYS_PER_YEAR


class DepositIndex(str, Enum):
    PRE = "PRE"
    """Prefixado: `rate` e a taxa anual (0.13 = 13%)."""
    CDI = "CDI"
    """Percentual do CDI: 1.10 = 110% do CDI."""
    CDI_PLUS = "CDI+"
    """CDI mais uma taxa anual: 0.02 = CDI + 2%."""
    IPCA = "IPCA"
    """IPCA mais uma taxa anual: 0.06 = IPCA + 6%."""


def check_rate(index: DepositIndex, rate: float) -> None:
    """Recusa taxas em unidade errada, como 110 no lugar de 1.10."""
    if index is DepositIndex.CDI:
        if not 0.5 <= rate <= 3:
            raise ValueError(
                f"percentual do CDI invalido: {rate} (110% = 1.10; CDI + 2% usa CDI+)"
            )
    elif not -1 < rate < 1:
        raise ValueError(f"taxa invalida: {rate} (13% = 0.13)")


def parse_index(name: str) -> DepositIndex:
    try:
        return DepositIndex(name.strip().upper())
    except ValueError:
        accepted = ", ".join(i.value for i in DepositIndex)
        raise ValueError(f"indexador {name} desconhecido (use {accepted})") from None


@dataclass(frozen=True)
class Deposit:
    index: DepositIndex
    rate: float
    maturity: date

    def __post_init__(self) -> None:
        check_rate(self.index, self.rate)


def price_deposit(deposit: Deposit, curves: CurveSet, accrued_value: float) -> float:
    """Valor de mercado na data das curvas.

    `accrued_value` e o valor atualizado pela taxa contratada ate essa data (valor "na curva").
    """
    if not accrued_value > 0:
        raise ValueError("o valor atualizado deve ser maior que zero")
    if deposit.maturity <= curves.ref_date:
        raise ValueError(f"titulo vencido em {deposit.maturity}")
    days = business_days(curves.ref_date, deposit.maturity)
    if deposit.index is DepositIndex.CDI:
        factors = curves.di.discount_factor(np.arange(days + 1))
        daily_cdi = factors[:-1] / factors[1:] - 1
        return float(accrued_value * np.prod(1 + daily_cdi * deposit.rate) * factors[-1])

    growth = (1 + deposit.rate) ** (days / DAYS_PER_YEAR)
    if deposit.index is DepositIndex.PRE:
        discount = curves.di.discount_factor(days)
    elif deposit.index is DepositIndex.IPCA:
        # valor real sobre curva real: a inflacao futura se cancela
        discount = curves.ipca.discount_factor(days)
    else:
        # o CDI projetado e o desconto pelo DI se cancelam
        discount = 1.0
    return float(accrued_value * growth * discount)
