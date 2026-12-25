"""Modelo de debentures, CRI e CRA: contrato e cronograma de pagamentos.

Os juros sao contados a partir do ultimo pagamento, e as datas partem do vencimento para tras.
Eventos fora do padrao (carencia, resgate antecipado, amortizacao irregular) nao sao tratados.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date

from market_risk_engine.deposits import DepositIndex, check_rate, parse_index
from market_risk_engine.portfolio import CREDIT_TYPES, Amortization, Position

COUPON_MONTHS = (0, 1, 3, 6, 12)


@dataclass(frozen=True)
class Payment:
    start: date
    """Inicio do periodo de juros."""
    end: date
    """Data do pagamento."""
    outstanding: float
    """Saldo devedor durante o periodo, como fracao do saldo de hoje."""
    amortization: float
    """Principal pago em `end`, como fracao do saldo de hoje."""


@dataclass(frozen=True)
class CreditBond:
    index: DepositIndex
    rate: float
    """Taxa contratada, nas mesmas unidades dos CDBs (`DepositIndex`)."""
    maturity: date
    coupon_months: int = 6
    """Meses entre pagamentos; 0 = juros e principal so no vencimento."""
    amortization: Amortization = Amortization.BULLET

    def __post_init__(self) -> None:
        check_rate(self.index, self.rate)
        if self.coupon_months not in COUPON_MONTHS:
            raise ValueError(f"coupon_months deve ser um destes: {COUPON_MONTHS}")
        if self.coupon_months == 0 and self.amortization is Amortization.LINEAR:
            raise ValueError("amortizacao LINEAR exige pagamentos periodicos (coupon_months)")

    def schedule(self, ref_date: date) -> list[Payment]:
        """Pagamentos depois de `ref_date`; o primeiro periodo comeca no ultimo pagamento.

        Com `coupon_months` = 0, comeca em `ref_date`: o saldo informado ja inclui os juros.
        Na amortizacao LINEAR, o saldo de hoje cai em parcelas iguais.
        """
        if self.maturity <= ref_date:
            raise ValueError(f"titulo vencido em {self.maturity}")
        if self.coupon_months == 0:
            return [Payment(ref_date, self.maturity, 1.0, 1.0)]
        dates = [self.maturity]
        while dates[-1] > ref_date:
            dates.append(_months_before(self.maturity, len(dates) * self.coupon_months))
        dates.reverse()

        count = len(dates) - 1
        payments = []
        for i in range(count):
            if self.amortization is Amortization.LINEAR:
                outstanding, paid = (count - i) / count, 1 / count
            else:
                outstanding, paid = 1.0, float(i == count - 1)
            payments.append(Payment(dates[i], dates[i + 1], outstanding, paid))
        return payments


def credit_bond_from_position(position: Position) -> CreditBond:
    if position.asset_type not in CREDIT_TYPES:
        raise ValueError(f"{position.ticker}: {position.asset_type.value} nao e credito privado")
    missing = [name for name in ("rate", "index") if getattr(position, name) is None]
    if missing:
        raise ValueError(f"{position.ticker}: informe {', '.join(missing)}")
    options = {
        name: value
        for name in ("coupon_months", "amortization")
        if (value := getattr(position, name)) is not None
    }
    try:
        return CreditBond(
            parse_index(position.index), position.rate, position.maturity, **options
        )
    except ValueError as exc:
        raise ValueError(f"{position.ticker}: {exc}") from exc


def _months_before(day: date, months: int) -> date:
    index = day.year * 12 + day.month - 1 - months
    year, month = index // 12, index % 12 + 1
    # vencimento no dia 31 paga no ultimo dia dos meses mais curtos
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))
