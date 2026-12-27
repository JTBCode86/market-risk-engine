"""As partes do relatorio: risco, patrimonio e renda no mesmo arquivo."""

from dataclasses import replace
from datetime import date, datetime, timedelta
from io import BytesIO, StringIO

import openpyxl
import pytest
from fastapi.testclient import TestClient
from frozen_market import AS_OF, frozen_sources
from pypdf import PdfReader
from reference import PUBLIC, PUBLIC_PRICES, VARIETY, VARIETY_PRICES, fictitious_prices

from market_risk_engine import report_charts
from market_risk_engine.api import app, get_sources
from market_risk_engine.cvm_data import CvmSourceError
from market_risk_engine.income import Discarded, compute_income
from market_risk_engine.portfolio import Portfolio
from market_risk_engine.report_content import compute_report, parse_parts
from market_risk_engine.report_excel import render_excel
from market_risk_engine.report_income import build_income
from market_risk_engine.report_pdf import format_cell, render_pdf
from market_risk_engine.report_wealth import build_wealth
from market_risk_engine.wealth import AddedIncome, compute_wealth

HEADER = "asset_type,ticker,quantity,price\n"
STOCK, FUND = "ACAO,DEMO3,100,40\n", "FII,DEMO11,-100,100\n"
DEMO = HEADER + STOCK + "FII,DEMO11,100,100\n"
ALL = "risk,wealth,income"


@pytest.fixture
def report(tmp_path):
    def build(csv=DEMO, prices=None, **options):
        sources = frozen_sources(tmp_path, fictitious_prices(prices) if prices else None)
        portfolio = Portfolio.from_csv(StringIO(csv))
        return compute_report(portfolio, sources, AS_OF, **options)

    return build


def _tables(content):
    return {table.name: table for section in content.sections for table in section.tables}


def _pages(content):
    return [page.extract_text() for page in PdfReader(BytesIO(render_pdf(content))).pages]


def _text(content):
    return " ".join("\n".join(_pages(content)).split())


def _book(content):
    return openpyxl.load_workbook(BytesIO(render_excel(content)))


def _rows(book, sheet):
    return [[c.value for c in row] for row in book[sheet].iter_rows(min_row=5)]


def test_without_parts_the_report_has_only_the_risk(report):
    content = report()
    assert [s.title for s in content.sections] == ["Risco de mercado"]
    assert (content.title, content.file_name) == (
        "Relatório de risco de mercado",
        "relatorio-risco",
    )
    # sem um titulo de parte: e o mesmo arquivo de antes
    assert "Risco de mercado" not in _text(content)


def test_excel_has_the_same_numbers_as_the_calculations(report, tmp_path):
    sources = frozen_sources(tmp_path, fictitious_prices(PUBLIC_PRICES))
    portfolio = Portfolio.from_csv(StringIO(PUBLIC))
    options = {"months": 24, "monthly": 1000, "csv_adjusted": False}
    wealth = compute_wealth(portfolio, sources, AS_OF, **options)
    income = compute_income(portfolio, sources, AS_OF, months=18)
    content = report(PUBLIC, PUBLIC_PRICES, parts=ALL, wealth=options, income_months=18)
    book = _book(content)

    assert [r[1:3] for r in _rows(book, "Patrimônio")] == [
        [pytest.approx(wealth.invested), pytest.approx(wealth.final)],
        [pytest.approx(wealth.invested), pytest.approx(wealth.selic_final)],
    ]
    days = _rows(book, "Evolução")
    assert [r[0].date() for r in days] == [d.day for d in wealth.daily]
    assert [r[1] for r in days] == pytest.approx([d.value for d in wealth.daily])
    assert [r[2] for r in days] == pytest.approx([d.invested for d in wealth.daily])
    assert [r[3] for r in days] == pytest.approx([d.selic for d in wealth.daily])
    assert _rows(book, "Maior queda")[0][3] == pytest.approx(wealth.max_drawdown.pct)
    paid = _rows(book, "Renda por mês")
    assert [r[1] for r in paid] == pytest.approx([m.income for m in income.by_month])
    assert book["Renda por mês"]["A5"].number_format == "mm/yyyy"
    assert [r[4] for r in _rows(book, "Renda por fundo")] == pytest.approx(
        [f.income for f in income.funds]
    )
    assert sum(r[1] for r in _rows(book, "Renda por ano")) == pytest.approx(income.income)
    assert "VaR e CVaR" in book.sheetnames
    summary = {row[0].value: row[1].value for row in book["Resumo"].iter_rows(min_row=4)}
    assert summary["Patrimônio final (R$)"] == pytest.approx(wealth.final)
    assert summary["Renda dos FIIs em 18 meses (R$)"] == pytest.approx(income.income)


def test_pdf_starts_each_part_on_a_new_page_and_shows_only_month_ends(report):
    content = report(parts=ALL, wealth={"months": 24, "monthly": 1000})
    pages = _pages(content)
    assert "Risco de mercado" in pages[0] and "Relatório da carteira" in pages[0]
    assert any(page.startswith("Patrimônio\n") for page in pages[1:])
    assert any(page.startswith("Renda\n") for page in pages[1:])
    evolution = _tables(content)["Evolução"]
    shown = [row[0] for row in evolution.summary_rows]
    assert len(evolution.rows) > 480 and len(shown) == 25
    assert shown[0] == date(2024, 12, 31) and shown[-1] == AS_OF
    text = _text(content)
    assert "24 aportes mensais" in text and "Dinheiro aplicado" in text
    assert format_cell(evolution.rows[-1][1], "money") in text


def test_parts_come_in_a_fixed_order():
    assert parse_parts(" income, risk") == ["risk", "income"]
    assert parse_parts(None) == parse_parts("") == ["risk"]
    with pytest.raises(ValueError, match="parts: use risk, wealth, income"):
        parse_parts("risk,taxes")


def test_a_part_that_fails_leaves_its_reason(report):
    # vendido em FII: o risco e a renda saem; o patrimonio nao aceita
    content = report(HEADER + STOCK + FUND, parts=ALL)
    assert _tables(content)["Patrimônio"].note == (
        "Não calculado: posicao vendida nao entra neste calculo: DEMO11."
    )
    assert "Não calculado: posicao vendida" in _text(content)
    assert "Não calculado" in _book(content)["Patrimônio"]["A2"].value
    assert "VaR e CVaR" in _tables(content) and "Renda por mês" in _tables(content)

    bond = "asset_type,ticker,quantity,price,maturity\nRENDA_FIXA,LTN2031,1,600,2031-01-01\n"
    without_income = _tables(report(bond, parts="risk,income"))
    assert "a carteira nao tem FIIs nem acoes" in without_income["Renda"].note

    bad = _tables(report(parts=ALL, scenarios_csv="name,x\na,1\n"))
    assert "Não calculado" in bad["Risco de mercado"].note and "Evolução" in bad


def test_nothing_calculated_is_an_error(report):
    with pytest.raises(ValueError, match="^posicao vendida"):
        report(HEADER + FUND, parts="wealth")
    bond = "asset_type,ticker,quantity,price,maturity\nCRI,CRI DEMO,1,1000,2029-01-15\n"
    with pytest.raises(ValueError, match="Patrimônio: a carteira .*; Renda: a carteira"):
        report(bond, parts="wealth,income")


def test_a_source_that_is_down_stops_the_whole_report(report, monkeypatch):
    # e passageiro: a API Java tenta de novo, em vez de guardar um arquivo incompleto
    def down(*_, **__):
        raise CvmSourceError("fora do ar")

    monkeypatch.setattr("market_risk_engine.report_content.compute_income", down)
    with pytest.raises(CvmSourceError):
        report(parts=ALL)


@pytest.mark.parametrize(("months", "first"), [(12, "risk"), (60, "wealth")])
def test_the_longest_period_is_calculated_first(report, monkeypatch, months, first):
    # cada ticker da EODHD gasta uma consulta quando o periodo maior vem antes
    order = []
    module = "market_risk_engine.report_content."
    for name, function in (("risk", "_risk_section"), ("wealth", "compute_wealth")):

        def record(*_, name=name, **__):
            order.append(name)
            raise ValueError("parou")

        monkeypatch.setattr(module + function, record)
    content = report(parts=ALL, wealth={"months": months})
    assert order[0] == first and len(order) == 2
    assert [s.title for s in content.sections] == ["Risco de mercado", "Patrimônio", "Renda"]


def test_notes_say_what_is_different_from_the_whole_portfolio(report):
    options = {"months": 24, "csv_adjusted": False, "proxies": "NOVO3=ABCD3, NTNBP2040=NTNBP2035"}
    tables = _tables(report(VARIETY, VARIETY_PRICES, parts="wealth,income", wealth=options))
    note = tables["Patrimônio"].note
    assert "com o valor inicial. O retorno" in note
    assert "Ficaram de fora, por não terem histórico de preços: CPLDA1" in note
    assert "NOVO3 só tem preços desde 01/10/2025" in note and "variações de ABCD3" in note
    assert "Os proventos de ABCD3, NOVO3 não entram" in note
    assert "LFT2029, NTNF2035, NTNBP2040: preço de venda do Tesouro Direto" in note
    assert "CDB PRE, CDB MAIS, LCA IPCA: taxa contratada" in note
    assert "A renda e a amortização de AUGM11, informadas à CVM" in note
    assert "licença ODbL" in tables["Renda por mês"].note

    demo = report(parts="wealth,income", wealth={"months": 1, "monthly": 10}, income_months=1)
    assert "e 1 aporte mensal." in _tables(demo)["Patrimônio"].note
    stocks = _tables(report(HEADER + STOCK, parts="wealth"))["Patrimônio"].note
    assert "Tesouro" not in stocks and "taxa contratada" not in stocks
    note = _tables(demo)["Renda por mês"].note
    assert "Renda fictícia, só para demonstração: DEMO11, DEMO3." in note and "CVM" not in note
    assert "Renda dos FIIs em 1 mês (R$)" in _text(demo)


DIVIDENDS = """ticker,type,record_date,payment_date,amount
ABCD3,DIVIDENDO,2026-04-20,2026-05-10,0.85
ABCD3,JCP,2026-08-14,,0.32
ZZZZ3,JCP,2026-08-14,,0.32
"""


def test_informed_dividends_are_in_both_parts_and_both_files(report):
    options = {"csv_adjusted": False}
    content = report(
        PUBLIC, PUBLIC_PRICES, parts="wealth,income", wealth=options, dividends_csv=DIVIDENDS
    )
    tables = _tables(content)
    assert "Os proventos informados de ABCD3 foram reinvestidos" in tables["Patrimônio"].note
    assert "Os proventos de ABCD3" not in tables["Patrimônio"].note
    month = tables["Renda por mês"]
    assert "não serem de ações da carteira: ZZZZ3." in month.note
    assert [c.label for c in month.columns] == [
        "Mês", "Renda dos FIIs (R$)", "Amortização (R$)", "Proventos das ações (R$)",
    ]  # fmt: skip
    (stock,) = tables["Renda por ação"].rows
    assert stock == ("ABCD3", 500, *map(pytest.approx, (1.17, 585, 160, 585 / 20000)), 2)
    assert "no mês da data com: 1." in tables["Renda por ação"].note
    headline = {label: value for label, value, _ in content.sections[1].headline}
    assert headline["Proventos das ações em 12 meses (R$)"] == pytest.approx(585)
    total = headline["Renda dos FIIs em 12 meses (R$)"] + 585
    assert headline["Renda média por mês (R$)"] == pytest.approx(total / 12)
    assert "Proventos das ações" in _text(content)
    assert _rows(_book(content), "Renda por ação")[0][3] == pytest.approx(585)

    adjusted = report(
        PUBLIC, PUBLIC_PRICES, parts="wealth", wealth={"csv_adjusted": True},
        dividends_csv=DIVIDENDS,
    )  # fmt: skip
    assert "porque o preço ajustado já os inclui" in _tables(adjusted)["Patrimônio"].note


def test_income_only_from_stocks_has_no_fund_columns(report):
    content = report(HEADER + STOCK, parts="income")
    tables = _tables(content)
    assert [c.label for c in tables["Renda por ano"].columns] == ["Ano", "Proventos das ações (R$)"]
    assert "Renda por fundo" not in tables and "amortização" not in tables["Renda por mês"].note
    assert "Renda dos FIIs" not in _text(content)
    missing = _tables(report(DEMO + "ACAO,ABCD3,1,1\n", parts="income"))["Renda por mês"].note
    assert "Ações sem proventos informados: ABCD3." in missing


def test_funds_without_data_are_named(report):
    unknown = "FII,ZZZZ11,10,100\n"
    note = _tables(report(DEMO + unknown, parts="income"))["Renda por mês"].note
    assert "Fora da soma, por falta de informes na CVM: ZZZZ11." in note
    with pytest.raises(ValueError, match="a CVM nao tem informes de ZZZZ11"):
        report(HEADER + unknown, parts="income")


def test_discarded_months_are_listed_with_the_reason(tmp_path):
    portfolio = Portfolio.from_csv(StringIO(DEMO))
    income = compute_income(portfolio, frozen_sources(tmp_path), AS_OF)
    assert "Meses descartados" not in [t.name for t in build_income(income).tables]
    income = replace(income, discarded=[Discarded("DEMO11", date(2026, 5, 1), "negative")])
    table = build_income(income).tables[-1]
    assert (table.name, table.rows) == (
        "Meses descartados",
        [("DEMO11", date(2026, 5, 1), "Valor negativo")],
    )


def test_wealth_without_a_drop_and_with_months_missing(tmp_path):
    wealth = compute_wealth(
        Portfolio.from_csv(StringIO(DEMO)), frozen_sources(tmp_path), AS_OF, months=1
    )
    wealth = replace(wealth, max_drawdown=None, income_added=[AddedIncome("AAAA11", 1, 2)])
    section = build_wealth(wealth)
    comparison, drop, _ = section.tables
    assert "Meses sem um valor confiável, contados como zero: 2." in comparison.note
    assert drop.rows == [] and "não ficou abaixo do pico" in drop.note
    assert "Maior queda do patrimônio" not in [label for label, *_ in section.headline]


def test_price_warnings_follow_the_parts(report):
    assert "Preços fictícios, só para demonstração: DEMO3, DEMO11." in report(parts="wealth").notices
    only_income = report(parts="income")
    assert len(only_income.notices) == 1 and only_income.as_of == AS_OF
    assert "DEMO4" in report(
        parts="wealth", csv=HEADER + "ACAO,NOVO3,1,25\n", prices=VARIETY_PRICES,
        wealth={"months": 24, "csv_adjusted": True, "proxies": "NOVO3=DEMO4"},
    ).notices[1]  # fmt: skip


def test_endpoint_accepts_text_values_as_the_java_api_sends(tmp_path, monkeypatch):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls.combine(AS_OF + timedelta(days=1), cls.min.time(), tz)

    # o calculo vai ate a vespera, e o recorte termina em AS_OF
    monkeypatch.setattr("market_risk_engine.api.datetime", Clock)
    app.dependency_overrides[get_sources] = lambda: frozen_sources(tmp_path)
    payload = {
        "csv": DEMO, "parts": "wealth,income", "wealth_months": "24", "monthly": "1000.5",
        "initial": "5000", "csv_adjusted": "false", "income_months": "6", "dividends_csv": DIVIDENDS.replace("ABCD3", "DEMO3"),
    }  # fmt: skip
    try:
        client = TestClient(app)
        resp = client.post("/portfolio/report/excel", json=payload)
        assert client.post(
            "/portfolio/report/pdf", json=payload | {"parts": "x"}
        ).status_code == 422  # fmt: skip
        assert client.post(
            "/portfolio/report/pdf", json=payload | {"wealth_months": "0"}
        ).status_code == 422  # fmt: skip
    finally:
        app.dependency_overrides.clear()
    assert resp.status_code == 200, resp.text
    assert "relatorio-carteira-" in resp.headers["content-disposition"]
    book = openpyxl.load_workbook(BytesIO(resp.content))
    evolution = _rows(book, "Evolução")
    assert evolution[0][1] == pytest.approx(5000)
    assert evolution[-1][2] == pytest.approx(5000 + 24 * 1000.5)
    assert _rows(book, "Renda por ação")[0][2] == pytest.approx(0.32)
    assert len(_rows(book, "Renda por mês")) == 6 and "VaR e CVaR" not in book.sheetnames


@pytest.mark.parametrize("value", [0.0, 0.004, 1.0, 1e9, -50.0])
def test_charts_accept_any_scale(value):
    days = [date(2026, 1, 1), date(2026, 2, 2)]
    for draw in (report_charts.lines, report_charts.months):
        drawing = draw(days, [("A", [value, value]), ("B", [value, -value])], 500)
        texts = [s for s in drawing.contents if hasattr(s, "text")]
        assert texts and all(0 <= s.y <= drawing.height for s in texts)
        for shape in drawing.contents:
            if hasattr(shape, "points"):
                assert all(0 <= y <= drawing.height for y in shape.points[1::2])
            if hasattr(shape, "height") and shape is not drawing:
                assert shape.y >= 0 and shape.y + shape.height <= drawing.height


def test_line_chart_accepts_a_single_day():
    assert report_charts.lines([date(2026, 1, 1)], [("A", [10.0])], 500).contents
