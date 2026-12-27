from __future__ import annotations

from datetime import date
from enum import Enum
from pathlib import Path
from typing import TextIO

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, ValidationError, computed_field, model_validator
from pydantic_core import ErrorDetails

from market_risk_engine.csv_table import CSV_FORMAT, AmbiguousNumberError, read_table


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
    model_config = ConfigDict(allow_inf_nan=False)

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
    # melhores ofertas de compra e de venda no momento de `price`
    bid: float | None = Field(default=None, gt=0)
    ask: float | None = Field(default=None, gt=0)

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
        if (self.bid is None) != (self.ask is None):
            raise ValueError("informe bid e ask juntos")
        if self.bid is not None and self.bid > self.ask:
            raise ValueError("bid maior que ask: o preco de compra e o menor dos dois")
        return self

    @computed_field
    @property
    def market_value(self) -> float:
        """Negativo em posicao vendida."""
        return self.quantity * self.price


REQUIRED_COLUMNS = ("asset_type", "ticker", "quantity", "price")
NUMBER_COLUMNS = {
    "quantity", "price", "rate", "strike", "underlying_price", "nominal", "coupon_months", "spread",
    "bid", "ask",
}  # fmt: skip


def _message(error: ErrorDetails) -> str:
    """Os erros mais comuns em portugues; os demais ficam como o pydantic os escreve."""
    context = error.get("ctx", {})
    match error["type"]:
        case "enum":
            return f"use {context['expected'].replace(' or ', ', ')}"
        case "greater_than":
            return f"deve ser maior que {context['gt']:g}"
        case "less_than_equal":
            return f"deve ser no maximo {context['le']:g}"
        case "float_type" | "float_parsing" | "finite_number":
            return "deve ser um numero"
        case "int_type" | "int_parsing" | "int_from_float":
            return "deve ser um numero inteiro"
        case "string_type" | "string_too_short":
            return "deve ser um texto"
        case "date_type" | "date_parsing" | "date_from_datetime_parsing":
            return "deve ser uma data AAAA-MM-DD"
        case "value_error":
            return str(context["error"])
    return error["msg"]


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
        missing = [name for name in REQUIRED_COLUMNS if name not in df.columns]
        if missing:
            raise PortfolioValidationError([f"faltam colunas: {', '.join(missing)}. {CSV_FORMAT}"])
        df = df.astype(object).where(df.notna(), None)
        positions: list[Position] = []
        errors: list[str] = []
        for i, row in enumerate(df.to_dict(orient="records"), start=2):
            if all(value is None for value in row.values()):
                continue  # o Excel deixa linhas vazias no fim
            try:
                positions.append(Position(**row))
            except ValidationError as exc:
                for err in exc.errors():
                    loc = ".".join(str(x) for x in err["loc"]) or "linha"
                    errors.append(f"linha {i} [{loc}]: {_message(err)}")
        if errors:
            raise PortfolioValidationError(errors)
        if not positions:
            raise PortfolioValidationError(["carteira vazia"])
        return cls(positions=positions)

    @classmethod
    def from_csv(cls, source: TextIO) -> Portfolio:
        try:
            table = read_table(source, ("maturity",), NUMBER_COLUMNS.__contains__)
        except AmbiguousNumberError as exc:
            raise PortfolioValidationError(exc.cells) from exc
        except (pd.errors.EmptyDataError, pd.errors.ParserError) as exc:
            raise PortfolioValidationError([f"CSV vazio ou mal formado. {CSV_FORMAT}"]) from exc
        return cls.from_dataframe(table)

    @classmethod
    def from_excel(cls, source: str | Path) -> Portfolio:
        return cls.from_dataframe(pd.read_excel(source))
