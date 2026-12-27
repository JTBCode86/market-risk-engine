"""A parte Renda do relatorio: quanto os FIIs e as acoes da carteira pagaram."""

from __future__ import annotations

from market_risk_engine.fund_income import Problem
from market_risk_engine.income import IncomeReport, MonthTotal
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
    if not income.funds and not income.stocks:
        raise ValueError(f"a CVM nao tem informes de {', '.join(income.not_found)}")
    period = "1 mês" if income.months == 1 else f"{income.months} meses"
    headline: Headline = []
    if income.funds:
        headline.append((f"Renda dos FIIs em {period} (R$)", income.income, "money"))
    if income.stocks:
        label = f"Proventos das ações em {period} (R$)"
        headline.append((label, income.stock_income, "money"))
    average = (income.income + income.stock_income) / income.months
    headline.append(("Renda média por mês (R$)", average, "money"))
    tables = [
        _by_month(income),
        _by_fund(income),
        _by_stock(income),
        _by_year(income),
        _discarded(income),
    ]
    return Section(TITLE, headline, [t for t in tables if t.rows])


def _paid(income: IncomeReport, item: MonthTotal) -> tuple[float, ...]:
    """Os valores do mes ou do ano, so dos tipos de ativo que a carteira tem."""
    funds = (item.income, item.amortization) if income.funds else ()
    return (*funds, item.stock_income) if income.stocks else funds


def _paid_columns(income: IncomeReport) -> list[Column]:
    labels = []
    if income.funds:
        # sem acoes, nao ha com o que confundir
        labels = ["Renda dos FIIs (R$)" if income.stocks else "Renda (R$)", "Amortização (R$)"]
    if income.stocks:
        labels.append("Proventos das ações (R$)")
    return [Column(label, "money") for label in labels]


def _by_month(income: IncomeReport) -> Table:
    note = (
        f"De {income.start:%m/%Y} a {income.end:%m/%Y}, com a quantidade de hoje: quem comprou no "
        "meio do período recebeu menos. Impostos não são descontados."
    )
    if income.funds:
        note += " A amortização é devolução de parte do dinheiro investido, e não renda."
    if any(f.ticker not in income.demo for f in income.funds):
        note += (
            " Os valores são os que cada fundo informa à CVM, e não o extrato. Fonte: CVM, dados "
            "abertos, licença ODbL."
        )
    if income.demo:
        note += f" Renda fictícia, só para demonstração: {', '.join(income.demo)}."
    if income.not_found:
        note += f" Fora da soma, por falta de informes na CVM: {', '.join(income.not_found)}."
    if income.without_dividends:
        note += f" Ações sem proventos informados: {', '.join(income.without_dividends)}."
    if income.unused_dividends:
        note += (
            " Proventos informados que ficaram de fora, por não serem de ações da carteira: "
            f"{', '.join(income.unused_dividends)}."
        )
    rows = [(m.month, *_paid(income, m)) for m in income.by_month]
    columns = _paid_columns(income)
    # a amortizacao so entra no grafico se houver alguma
    returned = any(m.amortization for m in income.by_month)
    shown = [i for i, c in enumerate(columns, 1) if returned or c.label != "Amortização (R$)"]
    return Table(
        "Renda por mês",
        "Renda por mês",
        [Column("Mês", "month"), *columns],
        rows,
        note=note,
        chart=Chart("months", 0, tuple(shown)),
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


def _by_stock(income: IncomeReport) -> Table:
    note = "Dividendos e JCP informados por você, antes do imposto. O JCP tem imposto na fonte."
    undated = sum(s.without_payment_date for s in income.stocks)
    if undated:
        note += (
            f" Pagamentos sem a data de pagamento, contados no mês da data com: {undated}."
        )
    return Table(
        "Renda por ação",
        "Renda por ação",
        [
            Column("Ação"),
            Column("Quantidade", "number"),
            Column("Por ação (R$)", "money"),
            Column("Proventos (R$)", "money"),
            Column("Parte em JCP (R$)", "money"),
            Column("Sobre o valor atual", "percent"),
            Column("Pagamentos", "integer"),
        ],
        [
            (
                s.ticker,
                s.quantity,
                s.income_per_unit,
                s.income,
                s.jcp,
                s.income_yield,
                s.payments,
            )
            for s in income.stocks
        ],
        note=note,
    )


def _by_year(income: IncomeReport) -> Table:
    return Table(
        "Renda por ano",
        "Renda por ano",
        [Column("Ano"), *_paid_columns(income)],
        [(str(y.month.year), *_paid(income, y)) for y in income.by_year],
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
