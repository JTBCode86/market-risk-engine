from __future__ import annotations

import os
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from functools import partial
from io import StringIO
from typing import Annotated, TypeVar

from fastapi import Depends, FastAPI, HTTPException, Response
from pydantic import BaseModel, Field

from market_risk_engine import __version__
from market_risk_engine.backtest import BacktestReport, compute_backtest
from market_risk_engine.curve_data import CurveSourceError, default_cache_dir
from market_risk_engine.cvm_data import CvmPriceProvider, CvmSourceError
from market_risk_engine.fund_income import FundIncomeProvider
from market_risk_engine.income import IncomeReport, compute_income
from market_risk_engine.index_data import IndexProvider, IndexSourceError
from market_risk_engine.indicators import IndicatorProvider, MarketIndicators
from market_risk_engine.market_data import (
    CsvPriceProvider,
    EodhdPriceProvider,
    PriceProvider,
    PriceRouter,
    PriceSourceError,
)
from market_risk_engine.market_history import MarketSources
from market_risk_engine.market_index import MarketIndexProvider
from market_risk_engine.portfolio import Portfolio, PortfolioValidationError, Position
from market_risk_engine.preload import background_preload
from market_risk_engine.report_content import compute_report
from market_risk_engine.report_excel import render_excel
from market_risk_engine.report_model import Report as ReportContent
from market_risk_engine.report_pdf import render_pdf
from market_risk_engine.stress import StressReport, compute_stress
from market_risk_engine.treasury_curves import TreasuryCurveProvider
from market_risk_engine.var_report import VarReport, compute_var_report
from market_risk_engine.wealth import WealthReport, compute_wealth

Report = TypeVar(
    "Report", VarReport, BacktestReport, StressReport, ReportContent, WealthReport, IncomeReport
)

EXCEL_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    # opcional: sem isso, rodar os testes ou o servico local baixaria dados sem ninguem pedir
    if os.environ.get("MRE_PRELOAD") == "1":
        with background_preload():
            yield
    else:
        yield


app = FastAPI(title="market-risk-engine", version=__version__, lifespan=lifespan)


class CsvPayload(BaseModel):
    csv: str


class VarPayload(CsvPayload):
    prices_csv: str | None = None
    """Precos de acoes e FIIs: coluna `date` e uma por ticker (ver CsvPriceProvider)."""


class StressPayload(VarPayload):
    scenarios_csv: str | None = None
    """Cenarios extras: coluna `name` e uma por choque (ver StressScenario)."""


class IncomePayload(VarPayload):
    months: int = Field(default=12, ge=1, le=120)
    dividends_csv: str | None = None
    """Proventos das acoes, um por linha (ver parse_dividends)."""


class WealthPayload(VarPayload):
    """Os parametros de `compute_wealth`."""

    months: int = Field(default=12, ge=1, le=120)
    monthly: float = Field(default=0, ge=0, le=1e9, allow_inf_nan=False)
    initial: float | None = Field(default=None, gt=0, le=1e12, allow_inf_nan=False)
    proxies: str | None = None
    csv_adjusted: bool | None = None
    """Se `prices_csv` ja traz precos ajustados por proventos; obrigatorio quando ele e usado."""
    dividends_csv: str | None = None


class ReportPayload(StressPayload):
    parts: str | None = None
    """As partes do arquivo, como `risk,wealth,income`; sem elas, so o risco."""
    income_months: int = Field(default=12, ge=1, le=120)
    # os de WealthPayload; o periodo muda de nome para nao se confundir com o da renda
    wealth_months: int = Field(default=12, ge=1, le=120)
    monthly: float = Field(default=0, ge=0, le=1e9, allow_inf_nan=False)
    initial: float | None = Field(default=None, gt=0, le=1e12, allow_inf_nan=False)
    proxies: str | None = None
    csv_adjusted: bool | None = None
    dividends_csv: str | None = None


class PortfolioSummary(BaseModel):
    positions: int
    market_value: float
    items: list[Position]
    """As posicoes na ordem do arquivo."""


def get_price_provider() -> PriceProvider | None:
    """Fonte online, usada so nos tickers que nao sao DEMO nem estao no CSV de precos."""
    key = os.environ.get("EODHD_API_KEY", "").strip()
    return EodhdPriceProvider(key, default_cache_dir()) if key else None


def get_curve_provider() -> TreasuryCurveProvider:
    return TreasuryCurveProvider(default_cache_dir())


def get_index_provider() -> IndexProvider:
    return IndexProvider(default_cache_dir())


def get_cvm_provider() -> CvmPriceProvider:
    return CvmPriceProvider(default_cache_dir())


def get_fund_income_provider() -> FundIncomeProvider:
    return FundIncomeProvider(default_cache_dir())


def get_market_index_provider() -> MarketIndexProvider:
    return MarketIndexProvider(default_cache_dir())


def get_indicator_provider() -> IndicatorProvider:
    return IndicatorProvider(default_cache_dir())


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "version": __version__}


@app.get("/market/indicators")
def market_indicators(
    indicators: Annotated[IndicatorProvider, Depends(get_indicator_provider)],
) -> MarketIndicators:
    try:
        return indicators.get(datetime.now(UTC).date())
    except IndexSourceError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.post("/portfolio/validate")
def validate_portfolio(payload: CsvPayload) -> PortfolioSummary:
    portfolio = _parse(payload)
    return PortfolioSummary(
        positions=len(portfolio.positions),
        market_value=portfolio.market_value,
        items=portfolio.positions,
    )


def get_sources(
    payload: VarPayload,
    online: Annotated[PriceProvider | None, Depends(get_price_provider)],
    curves: Annotated[TreasuryCurveProvider, Depends(get_curve_provider)],
    indexes: Annotated[IndexProvider, Depends(get_index_provider)],
    cvm: Annotated[CvmPriceProvider, Depends(get_cvm_provider)],
    market_index: Annotated[MarketIndexProvider, Depends(get_market_index_provider)],
    fund_income: Annotated[FundIncomeProvider, Depends(get_fund_income_provider)],
) -> MarketSources:
    try:
        csv = CsvPriceProvider(StringIO(payload.prices_csv)) if payload.prices_csv else None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return MarketSources(
        PriceRouter(csv, online), curves, indexes, cvm, market_index, fund_income
    )


@app.post("/portfolio/var")
def portfolio_var(
    payload: VarPayload, sources: Annotated[MarketSources, Depends(get_sources)]
) -> VarReport:
    return _compute(compute_var_report, payload, sources)


@app.post("/portfolio/backtest")
def portfolio_backtest(
    payload: VarPayload, sources: Annotated[MarketSources, Depends(get_sources)]
) -> BacktestReport:
    return _compute(compute_backtest, payload, sources)


@app.post("/portfolio/wealth")
def portfolio_wealth(
    payload: WealthPayload, sources: Annotated[MarketSources, Depends(get_sources)]
) -> WealthReport:
    options = payload.model_dump(exclude={"csv", "prices_csv"})
    return _compute(partial(compute_wealth, **options), payload, sources)


@app.post("/portfolio/income")
def portfolio_income(
    payload: IncomePayload, sources: Annotated[MarketSources, Depends(get_sources)]
) -> IncomeReport:
    options = payload.model_dump(include={"months", "dividends_csv"})
    return _compute(partial(compute_income, **options), payload, sources)


@app.post("/portfolio/stress")
def portfolio_stress(
    payload: StressPayload, sources: Annotated[MarketSources, Depends(get_sources)]
) -> StressReport:
    return _compute(partial(compute_stress, scenarios_csv=payload.scenarios_csv), payload, sources)


@app.post("/portfolio/report/pdf", response_class=Response)
def portfolio_report_pdf(
    payload: ReportPayload, sources: Annotated[MarketSources, Depends(get_sources)]
) -> Response:
    return _file(payload, sources, render_pdf, "pdf", "application/pdf")


@app.post("/portfolio/report/excel", response_class=Response)
def portfolio_report_excel(
    payload: ReportPayload, sources: Annotated[MarketSources, Depends(get_sources)]
) -> Response:
    return _file(payload, sources, render_excel, "xlsx", EXCEL_TYPE)


def _file(
    payload: ReportPayload,
    sources: MarketSources,
    render: Callable[[ReportContent], bytes],
    extension: str,
    media_type: str,
) -> Response:
    wealth = payload.model_dump(include={"monthly", "initial", "proxies", "csv_adjusted"})
    calculate = partial(
        compute_report,
        parts=payload.parts,
        scenarios_csv=payload.scenarios_csv,
        wealth=wealth | {"months": payload.wealth_months},
        income_months=payload.income_months,
        dividends_csv=payload.dividends_csv,
    )
    report = _compute(calculate, payload, sources)
    name = f"{report.file_name}-{report.as_of}.{extension}"
    return Response(
        render(report),
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


def _compute(
    calculate: Callable[[Portfolio, MarketSources, date], Report],
    payload: VarPayload,
    sources: MarketSources,
) -> Report:
    portfolio = _parse(payload)
    # ate ontem: o preco de hoje ainda pode nao ser o de fechamento
    end = datetime.now(UTC).date() - timedelta(days=1)
    try:
        return calculate(portfolio, sources, end)
    except (PriceSourceError, CurveSourceError, IndexSourceError, CvmSourceError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _parse(payload: CsvPayload) -> Portfolio:
    try:
        return Portfolio.from_csv(StringIO(payload.csv))
    except PortfolioValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors) from exc
