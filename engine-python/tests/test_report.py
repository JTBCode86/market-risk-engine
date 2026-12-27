from datetime import date
from io import BytesIO
from pathlib import Path

import openpyxl
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader
from test_fixed_income import FakeCurves, FakeIndexes
from test_option_var import FakePrices, _option

from market_risk_engine.api import (
    app,
    get_curve_provider,
    get_index_provider,
    get_price_provider,
)
from market_risk_engine.report_logo import BELL, ORANGE, TAIL, VIOLET
from market_risk_engine.report_pdf import format_cell

HEADER = (
    "asset_type,ticker,quantity,price,maturity,strike,option_type,underlying,"
    "exercise_style,underlying_price\n"
)
STOCK, FUND = "ACAO,AAA,500,40,,,,,,\n", "FII,BBB,-100,100,,,,,,\n"
LTN = "RENDA_FIXA,LTN2029,100,770,2029-01-01,,,,,\n"
EVERYTHING = STOCK + FUND + LTN + _option("CALL1", -100, 3.7, "CALL")


@pytest.fixture
def market():
    def build(days=501):
        curves = FakeCurves(days)
        curves.stocks = FakePrices(curves.dates)
        app.dependency_overrides[get_curve_provider] = lambda: curves
        app.dependency_overrides[get_index_provider] = FakeIndexes
        app.dependency_overrides[get_price_provider] = lambda: curves.stocks
        return curves

    yield build
    app.dependency_overrides.clear()


def _post(path, rows, **extra):
    return TestClient(app).post(f"/portfolio/{path}", json={"csv": HEADER + rows, **extra})


def _excel(rows, **extra):
    resp = _post("report/excel", rows, **extra)
    assert resp.status_code == 200, resp.text
    return openpyxl.load_workbook(BytesIO(resp.content))


def _pdf(rows, **extra):
    resp = _post("report/pdf", rows, **extra)
    assert resp.status_code == 200, resp.text
    return "\n".join(page.extract_text() for page in PdfReader(BytesIO(resp.content)).pages)


def _rows(book, sheet):
    return [[c.value for c in row] for row in book[sheet].iter_rows(min_row=5)]


def test_excel_has_the_same_numbers_as_the_api(market):
    market()
    book = _excel(EVERYTHING)
    var = _post("var", EVERYTHING).json()
    backtest = _post("backtest", EVERYTHING).json()
    stress = _post("stress", EVERYTHING).json()

    assert [r[3] for r in _rows(book, "VaR e CVaR")] == pytest.approx(
        [r["amount"] for r in var["results"]]
    )
    assert [r[5] for r in _rows(book, "VaR e CVaR")] == pytest.approx(
        [r["cvar"] for r in var["results"]]
    )
    assert [r[4] for r in _rows(book, "VaR por classe")] == pytest.approx(
        [r["amount"] for r in var["by_class"]]
    )
    assert [r[6] for r in _rows(book, "Contribuição")] == pytest.approx(
        [r["component"] for r in var["contributions"]]
    )
    assert [r[2] for r in _rows(book, "Backtest")] == [r["exceptions"] for r in backtest["results"]]
    assert len(_rows(book, "Exceções")) == len(backtest["exceptions"])
    rows = _rows(book, "Stress")
    assert [r[1] for r in rows] == pytest.approx([s["pnl"] for s in stress["scenarios"]])
    # as colunas por classe somam o total; os juros aparecem em pontos percentuais
    assert [sum(r[9:]) for r in rows] == pytest.approx([r[1] for r in rows])
    assert rows[0][5] == pytest.approx(2.5)
    assert [r[1] for r in _rows(book, "Piores dias")] == pytest.approx(
        [d["pnl"] for d in stress["worst_days"]]
    )


def test_excel_cells_are_numbers_and_dates_with_format(market):
    market()
    sheet = _excel(EVERYTHING)["Posições"]
    fund, bond = sheet[6], sheet[7]
    assert [c.value for c in fund][:4] == ["FIIs", "BBB", -100, 100]
    assert fund[5].value == -10000 and fund[5].number_format == "#,##0.00"
    assert fund[6].number_format == "0.00%"
    assert bond[4].value.date() == date(2029, 1, 1) and bond[4].number_format == "dd/mm/yyyy"


def test_pdf_shows_every_section_with_brazilian_numbers(market):
    market()
    resp = _post("report/pdf", EVERYTHING)
    assert resp.headers["content-type"] == "application/pdf"
    assert resp.headers["content-disposition"] == (
        'attachment; filename="relatorio-risco-2026-12-23.pdf"'
    )
    text = _pdf(EVERYTHING)
    for title in (
        "Market Risk Engine",
        "Data-base: 23/12/2026",
        "Posições da carteira",
        "VaR e CVaR da carteira",
        "VaR de cada classe isolada",
        "Contribuição de cada posição para o VaR",
        "Backtesting do VaR de 1 dia",
        "Stress tests",
        "Piores dias do último ano",
        "Renda fixa",
        "Página 1 de",
        "Não é recomendação de investimento",
    ):
        assert title in text
    assert "20.000,00" in text and "-10.000,00" in text
    crisis = _post("stress", EVERYTHING).json()["scenarios"][0]["pnl"]
    assert format_cell(crisis, "money") in text


def test_pdf_logo_is_the_same_as_in_the_interface():
    svg = (Path(__file__).parents[2] / "ui/images/logo.svg").read_text(encoding="utf-8")
    for points, color in ((TAIL, ORANGE), (BELL, "#fff")):
        path = "L".join(pair.replace(",", " ") for pair in points.split())
        assert f'fill="{color}" d="M{path}Z"' in svg
    assert f'fill="{VIOLET}"' in svg


def test_names_from_the_portfolio_are_plain_text(market):
    # nem formula no Excel, nem marcacao no PDF
    market()
    days = pd.bdate_range(end="2026-12-23", periods=300)
    name = "=1+1<b>&"
    prices = f"date,{name}\n" + "".join(
        f"{d:%Y-%m-%d},{60 + i % 7}\n" for i, d in enumerate(days)
    )
    extra = {"prices_csv": prices, "scenarios_csv": "name,stocks\n=cmd<i>,-0.9\n"}
    rows = f"ACAO,{name},10,60,,,,,,\n"
    book = _excel(rows, **extra)
    cell = book["Posições"]["B5"]
    assert (cell.value, cell.data_type) == (name, "s")
    assert (book["Stress"]["A9"].value, book["Stress"]["A9"].data_type) == ("=cmd<i>", "s")
    text = _pdf(rows, **extra)
    assert name in text and "=cmd<i>" in text


def test_short_history_only_leaves_the_backtest_out(market):
    market(150)
    book = _excel(STOCK)
    assert "Não calculado: historico insuficiente" in book["Backtest"]["A2"].value
    assert "Exceções" not in book.sheetnames and len(_rows(book, "VaR e CVaR")) == 12
    assert "Não calculado: historico insuficiente" in _pdf(STOCK)


def test_only_sections_with_data_appear(market):
    market()
    names = _excel(STOCK).sheetnames
    assert names[0] == "Resumo"
    assert not {"Renda fixa", "Crédito", "Opções", "Sensibilidade"} & set(names)


def test_report_warns_about_the_origin_of_prices(market):
    market()
    online = _pdf(STOCK)
    assert "Não mostre este relatório" in online and "(AAA)" in online
    demo = _pdf("ACAO,DEMO3,10,40,,,,,,\n")
    assert "Preços fictícios" in demo and "DEMO3" in demo
    assert "EODHD" not in demo


def test_errors_are_the_same_as_in_the_other_routes(market):
    market(90)
    for path in ("report/pdf", "report/excel"):
        resp = _post(path, STOCK)
        assert resp.status_code == 422 and "historico insuficiente" in resp.json()["detail"]
        assert _post(path, STOCK, scenarios_csv="name,x\na,1\n").status_code == 422


def test_many_positions_and_long_names_fit(market):
    market()
    days = pd.bdate_range(end="2026-12-23", periods=300)
    names = [f"ATIVO{'X' * 60}{i}" for i in range(60)]
    prices = "date," + ",".join(names) + "\n"
    prices += "".join(
        f"{d:%Y-%m-%d}," + ",".join(str(60 + (i * (n + 3)) % 7) for n in range(60)) + "\n"
        for i, d in enumerate(days)
    )
    rows = "".join(f"ACAO,{n},10,60,,,,,,\n" for n in names)
    scenarios = f"name,stocks\n{'cenario muito longo ' * 5},-0.5\n"
    assert "Página 3 de" in _pdf(rows, prices_csv=prices, scenarios_csv=scenarios)


@pytest.mark.parametrize(
    ("value", "kind", "expected"),
    [
        (1234567.891, "money", "1.234.567,89"),
        (-0.001, "money", "0,00"),
        (0.0031, "number", "0,0031"),
        (0.12345, "percent", "12,35%"),
        (0.025, "points", "2,50"),
        (3, "integer", "3"),
        (date(2026, 1, 5), "date", "05/01/2026"),
        (None, "money", "-"),
    ],
)
def test_brazilian_format(value, kind, expected):
    assert format_cell(value, kind) == expected


def test_stress_by_beta_enters_the_report_when_there_is_an_index(market):
    # DEMO nao depende do indice baixado
    rows = "ACAO,DEMO3,10,40,,,,,,\nACAO,DEMO4,10,40,,,,,,\n"
    stress = _post("stress", rows).json()
    book = _excel(rows)
    assert [r[2] for r in _rows(book, "Stress")] == pytest.approx(
        [s["with_beta"]["pnl"] for s in stress["scenarios"]]
    )
    assert [r[:4] for r in _rows(book, "Betas")] == [
        [b["ticker"], pytest.approx(b["beta"]), pytest.approx(b["correlation"]), "Fictício"]
        for b in stress["betas"]
    ]
    assert "Beta das ações" in _pdf(rows)


def test_report_says_why_the_beta_is_missing(market):
    market()
    assert "Betas" not in _excel(EVERYTHING).sheetnames
    assert "Resultado pelo beta indisponível" in _pdf(EVERYTHING)


def test_cost_of_leaving_appears_only_with_quotes(market):
    market()
    quoted = "asset_type,ticker,quantity,price,maturity,bid,ask\nACAO,AAA,500,40,,39.9,40.1\n"
    quoted += "RENDA_FIXA,LTN2029,100,770,2029-01-01,,\n"
    client = TestClient(app)
    excel = client.post("/portfolio/report/excel", json={"csv": quoted})
    book = openpyxl.load_workbook(BytesIO(excel.content))
    stock, bond = _rows(book, "Liquidez")
    assert stock[3:8] == [39.9, 40.1, pytest.approx(0.005), pytest.approx(50), "Da carteira"]
    assert bond[3:8] == [None, None, None, None, "Não informada"]
    assert all(r[10] == pytest.approx(r[3] + 50) for r in _rows(book, "VaR e CVaR"))
    pdf = client.post("/portfolio/report/pdf", json={"csv": quoted})
    text = "\n".join(p.extract_text() for p in PdfReader(BytesIO(pdf.content)).pages)
    assert "Custo de liquidez" in text and "Esse VaR com o custo de sair, parcial (R$)" in text
    assert "Liquidez" not in _excel(STOCK).sheetnames
