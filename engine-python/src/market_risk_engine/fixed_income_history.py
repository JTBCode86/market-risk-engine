"""Quanto cada titulo de renda fixa valeu em cada dia do passado.

Titulos publicos: preco de venda do Tesouro Direto, com os juros semestrais reinvestidos no proprio
titulo. CDB, LCI e LCA: a taxa contratada de hoje em todo o periodo, porque eles nao tem preco de
mercado aberto. A Selic faz o papel do CDI: em dez anos, a diferenca foi de 0,002 ponto ao ano.
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

from market_risk_engine.bonds import FACE_VALUE, Bond, BondType
from market_risk_engine.business_days import business_days
from market_risk_engine.curves import DAYS_PER_YEAR
from market_risk_engine.deposits import Deposit, DepositIndex
from market_risk_engine.index_data import IndexProvider


def bond_levels(bond: Bond, prices: pd.Series, indexes: IndexProvider) -> pd.Series:
    """Valor de quem comprou uma unidade no comeco e reinvestiu os juros no preco do dia."""
    held = prices.dropna()
    if held.empty:
        return prices
    coupons = bond.coupons(held.index[0].date(), held.index[-1].date())
    if not coupons:
        return prices
    nominals = [FACE_VALUE] * len(coupons)
    if bond.kind is BondType.NTN_B:
        nominals = indexes.ntnb_vnas([day for day, _ in coupons])
    growth = pd.Series(1.0, index=prices.index)
    for (day, coupon), nominal in zip(coupons, nominals, strict=True):
        # o preco de venda so deixa de incluir os juros no primeiro dia util a partir do pagamento
        paid_on = held.index[held.index.searchsorted(pd.Timestamp(day))]
        growth[paid_on] *= 1 + coupon * nominal / held[paid_on]
    return prices * growth.cumprod()


def accrued_levels(deposit: Deposit, days: list[date], indexes: IndexProvider) -> np.ndarray:
    """Quanto vale em cada dia 1 aplicado no primeiro, pela taxa contratada."""
    if deposit.index is DepositIndex.CDI:
        return np.array(indexes.selic_levels(days, share=deposit.rate))
    years = np.array([business_days(days[0], day, as_of=day) for day in days]) / DAYS_PER_YEAR
    fixed = (1 + deposit.rate) ** years
    if deposit.index is DepositIndex.PRE:
        return fixed
    if deposit.index is DepositIndex.CDI_PLUS:
        return fixed * np.array(indexes.selic_levels(days))
    nominal = np.array(indexes.ntnb_vnas(days))
    return fixed * nominal / nominal[0]
