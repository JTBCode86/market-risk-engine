"""Liga as posicoes RENDA_FIXA da carteira aos titulos publicos e aos CDB, LCI e LCA.

O tipo vem do inicio do `ticker`: LTN, NTNF, NTNB, NTNBP (principal), LFT, CDB, LCI ou LCA.
`price` e o preco de mercado do titulo publico, ou o valor atualizado ("na curva") do CDB.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from market_risk_engine.bonds import Bond, BondType, price_from_curves
from market_risk_engine.curve_data import CurveSet
from market_risk_engine.deposits import Deposit, parse_index, price_deposit
from market_risk_engine.index_data import IndexProvider
from market_risk_engine.portfolio import Position

# NTNBP antes de NTNB: vale o primeiro prefixo que combina
_BOND_PREFIXES = {
    "LTN": BondType.LTN,
    "NTNF": BondType.NTN_F,
    "NTNBP": BondType.NTN_B_PRINCIPAL,
    "NTNB": BondType.NTN_B,
    "LFT": BondType.LFT,
}
_DEPOSIT_PREFIXES = ("CDB", "LCI", "LCA")


def instrument_from_position(position: Position) -> Bond | Deposit:
    ticker = position.ticker.upper().replace("-", "").replace(" ", "")
    try:
        for prefix, kind in _BOND_PREFIXES.items():
            if ticker.startswith(prefix):
                return Bond(kind, position.maturity)
        if ticker.startswith(_DEPOSIT_PREFIXES):
            return _deposit(position)
    except ValueError as exc:
        raise ValueError(f"{position.ticker}: {exc}") from exc
    accepted = ", ".join((*_BOND_PREFIXES, *_DEPOSIT_PREFIXES))
    raise ValueError(f"{position.ticker}: o ticker de RENDA_FIXA deve comecar com {accepted}")


def bond_from_name(name: str, available: Iterable[Bond]) -> Bond:
    """O titulo publico de um texto como `LTN2031` ou `LTN 2031-01-01`, entre os disponiveis."""
    match = re.fullmatch(r"([A-Z]+)(\d{4})(\d{4})?", re.sub(r"[-\s]", "", name.upper()))
    if match is None or match[1] not in _BOND_PREFIXES:
        raise ValueError(f"{name} nao e um titulo publico; use, por exemplo, LTN2031")
    kind, year, day = _BOND_PREFIXES[match[1]], int(match[2]), match[3]
    found = sorted(
        bond.maturity
        for bond in available
        if bond.kind is kind
        and bond.maturity.year == year
        and day in (None, f"{bond.maturity:%m%d}")
    )
    if not found:
        raise ValueError(f"o Tesouro Direto nao tem precos de {name} no periodo")
    if len(found) > 1:
        options = " ou ".join(f"{match[1]} {maturity}" for maturity in found)
        raise ValueError(f"{name} pode ser mais de um titulo: use {options}")
    return Bond(kind, found[0])


def relative_change(instrument: Bond | Deposit, base: CurveSet, shocked: CurveSet) -> float:
    """Variacao do valor entre duas curvas, como fracao do `price` da posicao."""
    before, after = _unit_value(instrument, base), _unit_value(instrument, shocked)
    # o preco do titulo publico ja e o de mercado; o do CDB e o valor atualizado
    return after / before - 1 if isinstance(instrument, Bond) else after - before


def model_price(
    instrument: Bond | Deposit, price: float, curves: CurveSet, indexes: IndexProvider
) -> float:
    """Preco unitario marcado a mercado pelas curvas."""
    if isinstance(instrument, Deposit):
        return price_deposit(instrument, curves, price)
    vna = None
    if instrument.kind is BondType.LFT:
        vna = indexes.lft_vna(curves.ref_date)
    elif instrument.kind in (BondType.NTN_B, BondType.NTN_B_PRINCIPAL):
        vna = indexes.ntnb_vna(curves.ref_date)
    return price_from_curves(instrument, curves, vna)


def _unit_value(instrument: Bond | Deposit, curves: CurveSet) -> float:
    if isinstance(instrument, Deposit):
        return price_deposit(instrument, curves, 1.0)
    # o VNA multiplica todos os pagamentos e se cancela na variacao
    return price_from_curves(instrument, curves, vna=1.0)


def _deposit(position: Position) -> Deposit:
    if position.rate is None:
        raise ValueError("informe a taxa contratada (rate)")
    return Deposit(parse_index(position.index or "PRE"), position.rate, position.maturity)
