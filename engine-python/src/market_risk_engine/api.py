from __future__ import annotations

from io import StringIO

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from market_risk_engine import __version__
from market_risk_engine.portfolio import Portfolio, PortfolioValidationError

app = FastAPI(title="market-risk-engine", version=__version__)


class CsvPayload(BaseModel):
    csv: str


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "version": __version__}


@app.post("/portfolio/validate")
def validate_portfolio(payload: CsvPayload) -> dict[str, float | int]:
    try:
        portfolio = Portfolio.from_csv(StringIO(payload.csv))
    except PortfolioValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors) from exc
    return {"positions": len(portfolio.positions), "market_value": portfolio.market_value}
