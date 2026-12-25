from __future__ import annotations

from datetime import date
from enum import Enum
from io import StringIO
from pathlib import Path

import pandas as pd
from pydantic import BaseModel, Field, ValidationError, model_validator


class AssetType(str, Enum):
    ACAO = "ACAO"
    FII = "FII"
    OPCAO = "OPCAO"
    CRI = "CRI"
    CRA = "CRA"
    DEBENTURE = "DEBENTURE"
    RENDA_FIXA = "RENDA_FIXA"


CREDIT_TYPES = {AssetType.CRI, AssetType.CRA, AssetType.DEBENTURE}
FIXED_INCOME_TYPES = CREDIT_TYPES | {AssetType.RENDA_FIXA}


class OptionKind(str, Enum):
    CALL = "CALL"
    PUT = "PUT"


class ExerciseStyle(str, Enum):
    AMERICAN = "AMERICAN"
    """Pode ser exercida ate o vencimento."""
    EUROPEAN = "EUROPEAN"
    """So no vencimento."""


class Amortization(str, Enum):
    BULLET = "BULLET"
    """Todo o principal no vencimento."""
    LINEAR = "LINEAR"
    """Principal em parcelas iguais, junto com os juros."""


class Position(BaseModel):
    asset_type: AssetType
    ticker: str = Field(min_length=1)
    quantity: float
    price: float = Field(gt=0)
    maturity: date | None = None
    rate: float | None = None
    index: str | None = None
    strike: float | None = Field(default=None, gt=0)
    option_type: OptionKind | None = None
    underlying: str | None = None
    exercise_style: ExerciseStyle | None = None
    # preco do ativo no momento de `price`; sem ele, vale o ultimo fechamento
    underlying_price: float | None = Field(default=None, gt=0)
    # credito privado: saldo devedor atualizado por titulo, sem os juros do periodo corrente
    nominal: float | None = Field(default=None, gt=0)
    coupon_months: int | None = None
    amortization: Amortization | None = None
    rating: str | None = None
    # spread de mercado sobre a curva (0.015 = 1,5% ao ano)
    spread: float | None = Field(default=None, gt=-0.1, le=1)

    @model_validator(mode="after")
    def check_required_fields(self) -> Position:
        missing: list[str] = []
        if self.asset_type == AssetType.OPCAO:
            required = {
                "maturity": self.maturity,
                "strike": self.strike,
                "option_type": self.option_type,
                "underlying": self.underlying,
            }
        elif self.asset_type in FIXED_INCOME_TYPES:
            required = {"maturity": self.maturity}
        else:
            required = {}
        missing = [name for name, value in required.items() if value is None]
        if missing:
            raise ValueError(f"{self.asset_type.value} exige: {', '.join(missing)}")
        return self

    @property
    def market_value(self) -> float:
        return self.quantity * self.price


class PortfolioValidationError(ValueError):
    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


class Portfolio(BaseModel):
    positions: list[Position]

    @property
    def market_value(self) -> float:
        return sum(p.market_value for p in self.positions)

    @classmethod
    def from_dataframe(cls, df: pd.DataFrame) -> Portfolio:
        df = df.rename(columns=lambda c: str(c).strip().lower())
        df = df.astype(object).where(df.notna(), None)
        positions: list[Position] = []
        errors: list[str] = []
        for i, row in enumerate(df.to_dict(orient="records"), start=2):
            try:
                positions.append(Position(**row))
            except ValidationError as exc:
                for err in exc.errors():
                    loc = ".".join(str(x) for x in err["loc"]) or "linha"
                    errors.append(f"linha {i} [{loc}]: {err['msg']}")
        if errors:
            raise PortfolioValidationError(errors)
        if not positions:
            raise PortfolioValidationError(["carteira vazia"])
        return cls(positions=positions)

    @classmethod
    def from_csv(cls, source: str | Path | StringIO) -> Portfolio:
        return cls.from_dataframe(pd.read_csv(source))

    @classmethod
    def from_excel(cls, source: str | Path) -> Portfolio:
        return cls.from_dataframe(pd.read_excel(source))
