"""A parte Renda do relatorio: quanto os FIIs da carteira pagaram."""

from __future__ import annotations

from market_risk_engine.fund_income import Problem
from market_risk_engine.income import IncomeReport
from market_risk_engine.report_model import Chart, Column, Headline, Section, Table

TITLE = "Renda"
REASONS: dict[Problem, str] = {
    "missing": "Informe não publicado ou sem preencher",
    "negative": "Valor negativo",
    "too_high": "Valor alto demais: mais de 10% de renda ou 100% de amortização no mês",
    "repeated": "O mesmo valor como renda e como amortização",
    "unit_changed": "As cotas foram divididas ou agrupadas neste mês",
    "bad_unit_value": "O valor da cota falta ou mudou demais de um mês para o outro",
}


def build_income(income: IncomeReport) -> Section:
    if not income.funds:
        raise ValueError(f"a CVM nao tem informes de {', '.join(income.not_found)}")
    period = "1 mês" if income.months == 1 else f"{income.months} meses"
    headline: Headline = [
        (f"Renda dos FIIs em {period} (R$)", income.income, "money"),
        ("Renda média por mês (R$)", income.income / income.months, "money"),
    ]
    tables = [_by_month(income), _by_fund(income), _by_year(income), _discarded(income)]
    return Section(TITLE, headline, [t for t in tables if t.rows])


def _by_month(income: IncomeReport) -> Table:
    note = (
        f"De {income.start:%m/%Y} a {income.end:%m/%Y}, com as cotas de hoje: quem comprou no "
        "meio do período recebeu menos. A amortização é devolução de parte do dinheiro "
        "investido, e não renda. Impostos não são descontados."
    )
    if any(f.ticker not in income.demo for f in income.funds):
        note += (
            " Os valores são os que cada fundo informa à CVM, e não o extrato. Fonte: CVM, dados "
            "abertos, licença ODbL."
        )
    if income.demo:
        note += f" Renda fictícia, só para demonstração: {', '.join(income.demo)}."
    if income.not_found:
        note += f" Fora da soma, por falta de informes na CVM: {', '.join(income.not_found)}."
    returned = any(m.amortization for m in income.by_month)
    return Table(
        "Renda por mês",
        "Renda por mês",
        [
            Column("Mês", "month"),
            Column("Renda (R$)", "money"),
            Column("Amortização (R$)", "money"),
        ],
        [(m.month, m.income, m.amortization) for m in income.by_month],
        note=note,
        chart=Chart("months", 0, (1, 2) if returned else (1,)),
    )


def _by_fund(income: IncomeReport) -> Table:
    return Table(
        "Renda por fundo",
        "Renda por fundo",
        [
            Column("FII"),
            Column("Fundo"),
            Column("Cotas", "number"),
            Column("Renda por cota (R$)", "money"),
            Column("Renda (R$)", "money"),
            Column("Sobre o valor atual", "percent"),
            Column("Amortização (R$)", "money"),
            Column("Meses com renda", "integer"),
        ],
        [
            (
                f.ticker,
                f.name,
                f.quantity,
                f.income_per_unit,
                f.income,
                f.income_yield,
                f.amortization,
                f.paid_months,
            )
            for f in income.funds
        ],
        note="“Sobre o valor atual” é a renda do período inteiro dividida pelo valor de hoje.",
    )


def _by_year(income: IncomeReport) -> Table:
    return Table(
        "Renda por ano",
        "Renda por ano",
        [
            Column("Ano"),
            Column("Renda (R$)", "money"),
            Column("Amortização (R$)", "money"),
        ],
        [(str(y.month.year), y.income, y.amortization) for y in income.by_year],
        note="O primeiro e o último ano podem estar incompletos.",
    )


def _discarded(income: IncomeReport) -> Table:
    return Table(
        "Meses descartados",
        "Meses fora da soma da renda",
        [Column("FII"), Column("Mês", "month"), Column("Motivo")],
        [(d.ticker, d.month, REASONS[d.reason]) for d in income.discarded],
        note="Não havia um valor confiável nestes meses. A renda pode ser maior.",
    )
