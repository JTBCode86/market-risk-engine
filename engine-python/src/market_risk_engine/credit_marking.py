"""Marcacao a mercado do credito privado: de onde vem o spread de cada papel.

Ordem: spread informado na carteira, preco dos fundos na CVM (debentures) e premissa.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum

from market_risk_engine.credit import CreditBond, credit_bond_from_position
from market_risk_engine.credit_spread import (
    SpreadAssumptions,
    accrued_cdi_factor,
    implied_spread,
    price_credit,
)
from market_risk_engine.curve_data import CurveSet
from market_risk_engine.cvm_data import CvmPriceProvider
from market_risk_engine.deposits import DepositIndex
from market_risk_engine.index_data import IndexProvider
from market_risk_engine.portfolio import AssetType, Position
from market_risk_engine.treasury_curves import TreasuryCurveProvider

# fora desta faixa, o mais provavel e contrato mal cadastrado
_PLAUSIBLE = (-0.03, 0.5)


class SpreadSource(str, Enum):
    PORTFOLIO = "CARTEIRA"
    CVM = "CVM"
    ASSUMPTION = "PREMISSA"


@dataclass(frozen=True)
class CreditMark:
    spread: float
    source: SpreadSource
    detail: str
    """Como o spread foi obtido e, na premissa, por que a CVM nao foi usada."""
    model_price: float | None
    """Preco unitario com esse spread; None se a carteira nao informa `nominal`."""


class CreditMarker:
    def __init__(
        self,
        curve_provider: TreasuryCurveProvider,
        index_provider: IndexProvider,
        cvm_provider: CvmPriceProvider,
        assumptions: SpreadAssumptions,
    ):
        self._curves = curve_provider
        self._indexes = index_provider
        self._cvm = cvm_provider
        self._assumptions = assumptions

    def mark(self, position: Position, curves: CurveSet) -> CreditMark:
        bond = credit_bond_from_position(position)
        spread, source, detail = self._choose(position, bond, curves.ref_date)
        price = None
        if position.nominal is not None:
            accrued = accrued_cdi_factor(bond, curves.ref_date, self._indexes)
            price = price_credit(bond, curves, position.nominal, spread, accrued)
        return CreditMark(spread, source, detail, price)

    def _choose(
        self, position: Position, bond: CreditBond, ref_date: date
    ) -> tuple[float, SpreadSource, str]:
        if position.spread is not None:
            return position.spread, SpreadSource.PORTFOLIO, "spread informado na carteira"
        reason = ""
        if position.asset_type is AssetType.DEBENTURE:
            try:
                spread, detail = self._from_funds(position, bond, ref_date)
                return spread, SpreadSource.CVM, detail
            except _NotAvailable as exc:
                reason = f"; CVM nao usada: {exc}"
        assumption = self._assumptions.get(position)
        rating = position.rating or "sem rating"
        detail = f"{rating}, origem {assumption.source}{reason}"
        return assumption.spread, SpreadSource.ASSUMPTION, detail

    def _from_funds(
        self, position: Position, bond: CreditBond, ref_date: date
    ) -> tuple[float, str]:
        """Spread implicito no preco dos fundos, com curvas e saldo da data daquele preco."""
        if position.nominal is None:
            raise _NotAvailable("falta o nominal na carteira")
        if bond.coupon_months == 0:
            raise _NotAvailable("papel sem pagamentos periodicos")
        found = self._cvm.get_prices(ref_date).get(position.ticker.strip().upper())
        if found is None:
            raise _NotAvailable("papel com poucos fundos ou precos divergentes")
        curves = self._curves.get_curves(found.ref_date)
        nominal = self._nominal_at(position.nominal, bond, curves.ref_date, ref_date)
        accrued = accrued_cdi_factor(bond, curves.ref_date, self._indexes)
        try:
            spread = implied_spread(bond, curves, nominal, found.price, accrued)
        except ValueError as exc:
            raise _NotAvailable(str(exc)) from exc
        if not _PLAUSIBLE[0] <= spread <= _PLAUSIBLE[1]:
            raise _NotAvailable(f"spread implicito de {spread:.1%}; confira os dados do papel")
        detail = f"preco {found.price:.2f} em {found.ref_date}, {found.funds} registros de fundos"
        return spread, detail

    def _nominal_at(self, nominal: float, bond: CreditBond, day: date, ref_date: date) -> float:
        """Saldo em `day`, desfazendo a amortizacao e a correcao pelo IPCA ate `ref_date`."""
        paid = sum(p.amortization for p in bond.schedule(day) if p.end <= ref_date)
        nominal /= 1 - paid
        if bond.index is DepositIndex.IPCA:
            nominal *= self._indexes.ntnb_vna(day) / self._indexes.ntnb_vna(ref_date)
        return nominal


class _NotAvailable(Exception):
    """O preco dos fundos nao serve para este papel."""
