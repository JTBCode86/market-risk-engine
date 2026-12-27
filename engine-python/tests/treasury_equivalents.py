"""CDBs que pagam o mesmo que um titulo publico sem cupom, para comparar com o preco oficial.

Um CDB prefixado que paga R$ 1.000 no vencimento vale o mesmo que a LTN desse dia; com IPCA + taxa,
o equivalente e a NTN-B Principal. Os precos e as taxas sao os do recorte de `tests/market`.

As curvas vem das taxas do proprio Tesouro. Com o titulo na curva, a comparacao so confere a conta.
Sem ele, mede tambem o erro de avaliar um CDB que vence entre dois titulos, que e o caso comum.
"""

from __future__ import annotations

import gzip
from dataclasses import dataclass
from datetime import date, timedelta

from frozen_market import AS_OF, FOLDER

from market_risk_engine.bonds import Bond, BondType
from market_risk_engine.business_days import business_days
from market_risk_engine.curve_data import CurveSet
from market_risk_engine.deposits import Deposit, DepositIndex, price_deposit
from market_risk_engine.treasury_curves import MIN_BUSINESS_DAYS, build_curves, parse_treasury_file

EQUIVALENT = {
    BondType.LTN: DepositIndex.PRE,
    BondType.NTN_B_PRINCIPAL: DepositIndex.IPCA,
}
_SAME_CURVE = {BondType.LTN: BondType.NTN_F, BondType.NTN_B_PRINCIPAL: BondType.NTN_B}
# qualquer taxa serve: o valor atualizado e escolhido para o pagamento final ser o do titulo
_CONTRACTED = 0.12


@dataclass(frozen=True)
class Quote:
    rate: float
    price: float


Market = dict[Bond, Quote]


def load_year() -> dict[date, Market]:
    """Taxa e preco de referencia de cada titulo que entra nas curvas, no ultimo ano do recorte."""
    table = parse_treasury_file(gzip.decompress((FOLDER / "treasury.csv.gz").read_bytes()))
    table = table[table["day"] > (AS_OF - timedelta(days=365)).isoformat()]
    days: dict[date, Market] = {}
    for row in table[table["kind"] != BondType.LFT.value].itertuples():
        day = date.fromisoformat(row.day)
        bond = Bond(BondType(row.kind), date.fromisoformat(row.maturity))
        if business_days(day, bond.maturity) >= MIN_BUSINESS_DAYS:
            days.setdefault(day, {})[bond] = Quote(row.rate, row.bid)
    return days


def compare(day: date, market: Market, on_curve: bool) -> dict[Bond, tuple[float, float]]:
    """O valor do CDB equivalente e o preco oficial de cada titulo sem cupom."""
    whole = _curves(day, market)
    result = {}
    for bond in market:
        if bond.kind not in EQUIVALENT:
            continue
        reference = max((b for b in market if b.kind is bond.kind), key=lambda b: b.maturity)
        if not on_curve and bond == reference:
            continue  # sem o titulo mais longo, a curva acaba antes dele
        curves = whole if on_curve else _curves(day, _without(market, bond))
        payment = 1000.0
        if bond.kind is BondType.NTN_B_PRINCIPAL:
            # o VNA vem do preco do titulo mais longo, porque o IPCA do recorte e ficticio
            term = business_days(day, reference.maturity) / 252
            payment = market[reference].price * (1 + market[reference].rate) ** term
        result[bond] = _deposit_value(bond, curves, payment), market[bond].price
    return result


def _deposit_value(bond: Bond, curves: CurveSet, payment: float) -> float:
    term = business_days(curves.ref_date, bond.maturity) / 252
    deposit = Deposit(EQUIVALENT[bond.kind], _CONTRACTED, bond.maturity)
    return price_deposit(deposit, curves, payment / (1 + _CONTRACTED) ** term)


def _without(market: Market, bond: Bond) -> Market:
    """Sem o titulo e sem o que tem cupom e vence no mesmo dia, que ocuparia o lugar dele."""
    twin = Bond(_SAME_CURVE[bond.kind], bond.maturity)
    return {other: quote for other, quote in market.items() if other not in (bond, twin)}


def _curves(day: date, market: Market) -> CurveSet:
    return build_curves(day, {bond: quote.rate for bond, quote in market.items()})
