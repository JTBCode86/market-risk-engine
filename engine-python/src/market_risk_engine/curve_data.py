"""Conjunto de curvas de um dia, usado para precificar e para aplicar choques."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date

from market_risk_engine.curves import Curve


class CurveSourceError(RuntimeError):
    """A fonte das curvas falhou, nao tem os dados ou mudou o formato."""


@dataclass(frozen=True)
class CurveSet:
    ref_date: date
    di: Curve
    """Juros usados nos papeis em CDI e nos prefixados privados."""
    pre: Curve
    """Prefixada do Tesouro."""
    ipca: Curve
    """Taxa real acima do IPCA."""


def default_cache_dir() -> str:
    return os.environ.get("MRE_CACHE_DIR", ".cache")
