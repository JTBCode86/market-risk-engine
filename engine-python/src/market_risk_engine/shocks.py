"""Choques nas curvas: cenarios padrao e variacoes historicas."""

from __future__ import annotations

from collections.abc import Callable, Sequence

import numpy as np

from market_risk_engine.bonds import pre_discount_factor
from market_risk_engine.curve_data import CurveSet
from market_risk_engine.curves import DAYS_PER_YEAR

SHOCK_SIZE = 0.01
_MIDDLE, _LONG = 5 * DAYS_PER_YEAR, 10 * DAYS_PER_YEAR


def standard_scenarios(curves: CurveSet, size: float = SHOCK_SIZE) -> dict[str, CurveSet]:
    """Cenarios de `size` (0.01 = 1 ponto percentual), iguais nas tres curvas.

    Inclinacao: o curto cai e o de 10 anos sobe. Achatamento: o contrario. Borboleta: as pontas
    sobem e o de 5 anos cai. Entre esses prazos o choque e linear; depois de 10 anos, constante.
    """

    def between(short: float, middle: float, long: float) -> Callable[[np.ndarray], np.ndarray]:
        return lambda days: size * np.interp(days, (0, _MIDDLE, _LONG), (short, middle, long))

    shapes = {
        "parallel_up": between(1, 1, 1),
        "parallel_down": between(-1, -1, -1),
        "steepening": between(-1, 0, 1),
        "flattening": between(1, 0, -1),
        "butterfly": between(1, -1, 1),
    }
    return {
        name: CurveSet(
            curves.ref_date,
            **{
                key: curve.shifted(shape(np.asarray(curve.business_days)))
                for key, curve in (("di", curves.di), ("pre", curves.pre), ("ipca", curves.ipca))
            },
        )
        for name, shape in shapes.items()
    }


def historical_scenarios(
    history: Sequence[CurveSet], base: CurveSet | None = None
) -> list[CurveSet]:
    """Aplica a `base` (padrao: a ultima curva) as variacoes entre datas, por prazo constante."""
    if len(history) < 2:
        raise ValueError("sao necessarias curvas de pelo menos 2 datas")
    base = base or history[-1]
    levels = {
        "di": _levels([c.di.rate for c in history], [c.di for c in history], base.di),
        "ipca": _levels([c.ipca.rate for c in history], [c.ipca for c in history], base.ipca),
        # a pre termina na ultima LTN, que muda de data para data: usa a extensao pelo DI
        "pre": _levels([_pre_rate(c) for c in history], [c.di for c in history], base.pre),
    }
    changes = {name: np.diff(level, axis=0) for name, level in levels.items()}
    return [
        CurveSet(
            base.ref_date,
            di=base.di.shifted(changes["di"][i]),
            pre=base.pre.shifted(changes["pre"][i]),
            ipca=base.ipca.shifted(changes["ipca"][i]),
        )
        for i in range(len(history) - 1)
    ]


def _levels(rates, curves, base) -> np.ndarray:
    # alguns dias tem curva mais curta: nos prazos que faltam vale a variacao do ultimo comum
    longest = min(curve.max_business_days for curve in curves)
    days = np.minimum(np.asarray(base.business_days), longest)
    return np.array([rate(days) for rate in rates])


def _pre_rate(curves: CurveSet) -> Callable[[np.ndarray], np.ndarray]:
    return lambda days: pre_discount_factor(curves, days) ** (-DAYS_PER_YEAR / days) - 1
