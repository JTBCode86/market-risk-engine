"""Curva de juros: taxas anuais efetivas em base 252 por prazo em dias uteis."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date

import numpy as np
from numpy.typing import ArrayLike

DAYS_PER_YEAR = 252


@dataclass(frozen=True)
class Curve:
    """Curva de um dia, com interpolacao flat forward 252.

    `rates` em decimal (0.135 = 13,5% ao ano). Antes do primeiro vertice vale a taxa dele;
    depois do ultimo nao ha extrapolacao.
    """

    name: str
    ref_date: date
    business_days: Sequence[int]
    rates: Sequence[float]
    _days: np.ndarray = field(init=False, repr=False, compare=False)
    _log_factors: np.ndarray = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        days = np.asarray(self.business_days, dtype=float)
        rates = np.asarray(self.rates, dtype=float)
        if days.ndim != 1 or days.shape != rates.shape or days.size == 0:
            raise ValueError(f"curva {self.name}: prazos e taxas devem ter o mesmo tamanho")
        if days[0] < 1 or (np.diff(days) <= 0).any():
            raise ValueError(f"curva {self.name}: prazos devem ser positivos e crescentes")
        if not np.isfinite(rates).all() or (rates <= -1).any():
            raise ValueError(f"curva {self.name}: taxa invalida")
        # flat forward = interpolacao linear do log do fator de capitalizacao, que e 0 no dia 0
        object.__setattr__(self, "_days", np.concatenate(([0.0], days)))
        log_factors = days / DAYS_PER_YEAR * np.log1p(rates)
        object.__setattr__(self, "_log_factors", np.concatenate(([0.0], log_factors)))

    @property
    def max_business_days(self) -> int:
        return int(self._days[-1])

    def rate(self, business_days: ArrayLike) -> float | np.ndarray:
        """Taxa anual efetiva ate o prazo (>= 1 dia util); aceita um prazo ou varios."""
        days = self._check(business_days, minimum=1)
        logs = np.interp(days, self._days, self._log_factors)
        return _unwrap(np.expm1(logs * DAYS_PER_YEAR / days))

    def discount_factor(self, business_days: ArrayLike) -> float | np.ndarray:
        """Valor hoje de 1 recebido no prazo (>= 0 dias uteis); aceita um prazo ou varios."""
        days = self._check(business_days, minimum=0)
        return _unwrap(np.exp(-np.interp(days, self._days, self._log_factors)))

    def shifted(self, shift: ArrayLike) -> Curve:
        """Mesma curva com `shift` somado as taxas: um valor unico ou um por vertice."""
        rates = np.asarray(self.rates, dtype=float) + shift
        return Curve(self.name, self.ref_date, self.business_days, tuple(rates.tolist()))

    def _check(self, business_days: ArrayLike, minimum: int) -> np.ndarray:
        days = np.asarray(business_days, dtype=float)
        # a negacao tambem rejeita NaN
        if not ((days >= minimum) & (days <= self.max_business_days)).all():
            raise ValueError(
                f"prazo fora da curva {self.name}: use de {minimum} a "
                f"{self.max_business_days} dias uteis"
            )
        return days


def _unwrap(values: np.ndarray) -> float | np.ndarray:
    return float(values) if np.ndim(values) == 0 else values
