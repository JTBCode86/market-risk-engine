from io import StringIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from market_risk_engine.api import app
from market_risk_engine.portfolio import AssetType, Portfolio, PortfolioValidationError

SAMPLE = Path(__file__).parent / "sample_portfolio.csv"


def test_sample_portfolio_loads_all_asset_types():
    pf = Portfolio.from_csv(StringIO(SAMPLE.read_text()))
    assert {p.asset_type for p in pf.positions} == set(AssetType)
    assert pf.market_value == pytest.approx(
        1000 * 38.5 + 500 * 62.1 + 200 * 160 - 1000 * 1.2 + 100 * 1050 + 50 * 980 + 50 * 1010 + 30 * 4300
    )


def test_option_requires_strike_and_underlying():
    csv = "asset_type,ticker,quantity,price,maturity\nOPCAO,X,1,1.0,2027-01-01\n"
    with pytest.raises(PortfolioValidationError) as exc:
        Portfolio.from_csv(StringIO(csv))
    assert "strike" in str(exc.value)


def test_invalid_rows_report_line_numbers():
    csv = "asset_type,ticker,quantity,price\nACAO,A,1,-5\nXYZ,B,1,1\n"
    with pytest.raises(PortfolioValidationError) as exc:
        Portfolio.from_csv(StringIO(csv))
    assert any("linha 2" in e for e in exc.value.errors)
    assert any("linha 3" in e for e in exc.value.errors)


def test_api_health_and_validate():
    client = TestClient(app)
    assert client.get("/health").json()["status"] == "ok"
    ok = client.post("/portfolio/validate", json={"csv": SAMPLE.read_text()})
    assert ok.status_code == 200 and ok.json()["positions"] == 8
    items = ok.json()["items"]
    assert len(items) == 8 and items[0]["asset_type"] == "ACAO"
    assert sum(i["market_value"] for i in items) == pytest.approx(ok.json()["market_value"])
    option = next(i for i in items if i["asset_type"] == "OPCAO")
    assert option["market_value"] == -1200 and option["strike"] and option["maturity"]
    bad = client.post("/portfolio/validate", json={"csv": "asset_type,ticker,quantity,price\nACAO,A,1,0\n"})
    assert bad.status_code == 422


HEADER = "asset_type,ticker,quantity,price,maturity\n"


@pytest.mark.parametrize(
    ("csv", "message"),
    [
        ("", "CSV vazio ou mal formado"),
        (HEADER + 'ACAO,"DEMO3,1,2,\n', "CSV vazio ou mal formado"),
        (HEADER, "carteira vazia"),
        ("asset_type;ticker;quantity\nACAO;DEMO3;10\n", "faltam colunas: price"),
        ("asset_type|ticker\nACAO|DEMO3\n", "faltam colunas: asset_type"),
        (HEADER + "BTC,A,1,1,\n", "linha 2 [asset_type]: use 'ACAO', 'FII'"),
        (HEADER + "ACAO,A,1,-5,\n", "linha 2 [price]: deve ser maior que 0"),
        (HEADER + "ACAO,A,inf,5,\n", "linha 2 [quantity]: deve ser um numero"),
        (HEADER + "ACAO,A,,5,\n", "linha 2 [quantity]: deve ser um numero"),
        (HEADER + "ACAO,A,dez,5,\n", "linha 2 [quantity]: deve ser um numero"),
        (HEADER + "ACAO,,1,5,\n", "linha 2 [ticker]: deve ser um texto"),
        (HEADER + "RENDA_FIXA,LTN,1,5,01/01/2031\n", "linha 2 [maturity]: deve ser uma data"),
        (HEADER + "RENDA_FIXA,LTN,1,5,\n", "linha 2 [linha]: RENDA_FIXA exige: maturity"),
    ],
)
def test_file_problems_are_explained(csv, message):
    response = TestClient(app).post("/portfolio/validate", json={"csv": csv})
    assert response.status_code == 422
    assert len(response.json()["detail"]) == 1
    assert response.json()["detail"][0].startswith(message)
