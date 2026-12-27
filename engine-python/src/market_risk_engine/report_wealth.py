"""A parte Patrimonio do relatorio: a carteira com aportes mensais, contra a Selic."""

from __future__ import annotations

from market_risk_engine.report_model import Chart, Column, Headline, Section, Table
from market_risk_engine.wealth import WealthReport

TITLE = "Patrimônio"


def build_wealth(wealth: WealthReport) -> Section:
    headline: Headline = [
        ("Patrimônio final (R$)", wealth.final, "money"),
        ("O mesmo dinheiro na Selic (R$)", wealth.selic_final, "money"),
    ]
    if wealth.max_drawdown:
        headline.append(("Maior queda do patrimônio", wealth.max_drawdown.pct, "percent"))
    return Section(
        TITLE, headline, [_comparison(wealth), _drawdown(wealth), _evolution(wealth)], wealth.end
    )


def _comparison(wealth: WealthReport) -> Table:
    return Table(
        "Patrimônio",
        "Patrimônio com aportes mensais",
        [
            Column("Onde"),
            Column("Total aplicado (R$)", "money"),
            Column("Valor final (R$)", "money"),
            Column("Ganho (R$)", "money"),
            Column("Retorno no período", "percent"),
        ],
        [
            (name, wealth.invested, final, final - wealth.invested, rate)
            for name, final, rate in (
                ("Carteira", wealth.final, wealth.total_return),
                ("Selic", wealth.selic_final, wealth.selic_return),
            )
        ],
        note=_note(wealth),
    )


def _note(wealth: WealthReport) -> str:
    count = wealth.contributions
    contributions = ""
    if count:
        contributions = f" e {count} {'aporte mensal' if count == 1 else 'aportes mensais'}"
    parts = [
        (
            f"De {wealth.start:%d/%m/%Y} a {wealth.end:%d/%m/%Y}, com o valor inicial"
            f"{contributions}. O retorno não conta os aportes. A carteira volta aos pesos de "
            "hoje em todo primeiro pregão do mês. Custos e impostos não são descontados. Como os "
            "ativos foram escolhidos já se sabendo o que aconteceu, o resultado tende a parecer "
            "melhor do que seria, e não diz quanto a carteira vai render."
        )
    ]
    if wealth.excluded:
        parts.append(f"Ficaram de fora, por não terem histórico de preços: {_names(wealth.excluded)}.")
    parts += [
        f"{p.ticker} só tem preços desde {p.until:%d/%m/%Y}; antes disso, foram usadas as "
        f"variações de {p.proxy}, o que é uma suposição."
        for p in wealth.proxies
    ]
    if wealth.at_market:
        parts.append(
            f"{_names(wealth.at_market)}: preço de venda do Tesouro Direto em cada dia, com os "
            "juros semestrais, quando existem, reinvestidos no próprio título (dados abertos, "
            "licença ODbL)."
        )
    if wealth.contracted:
        parts.append(
            f"{_names(wealth.contracted)}: taxa contratada, a mesma em todo o período, com a Selic "
            "no lugar do CDI. Sem preço de mercado aberto, as quedas e o risco do banco não "
            "aparecem."
        )
    if wealth.without_income:
        parts.append(
            f"Os proventos de {_names(wealth.without_income)} não entram, porque os preços "
            "enviados não são ajustados."
        )
    if wealth.dividends_added:
        parts.append(
            f"Os proventos informados de {_names([i.ticker for i in wealth.dividends_added])} "
            "foram reinvestidos na própria ação, antes do imposto, no pregão seguinte à data com."
        )
    if wealth.dividends_in_price:
        parts.append(
            f"Os proventos informados de {_names(wealth.dividends_in_price)} não foram somados, "
            "porque o preço ajustado já os inclui."
        )
    if wealth.income_added:
        parts.append(
            f"A renda e a amortização de {_names([i.ticker for i in wealth.income_added])}, "
            "informadas à CVM, foram reinvestidas no próprio fundo (dados abertos, licença ODbL)."
        )
        gaps = sum(item.gaps for item in wealth.income_added)
        if gaps:
            parts.append(f"Meses sem um valor confiável, contados como zero: {gaps}.")
    return " ".join(parts)


def _evolution(wealth: WealthReport) -> Table:
    rows = [(d.day, d.value, d.invested, d.selic, d.drawdown) for d in wealth.daily]
    following = [*wealth.daily[1:], None]
    month_ends = [
        row
        for row, after in zip(rows, following, strict=True)
        if after is None or (after.day.year, after.day.month) != (row[0].year, row[0].month)
    ]
    return Table(
        "Evolução",
        "Evolução do patrimônio",
        [
            Column("Dia", "date"),
            Column("Carteira (R$)", "money"),
            Column("Dinheiro aplicado (R$)", "money"),
            Column("Selic (R$)", "money"),
            Column("Abaixo do pico", "percent"),
        ],
        rows,
        note="“Abaixo do pico” não conta os aportes, para não esconder a perda.",
        summary_rows=month_ends,
        summary_note="Aqui, o último pregão de cada mês; o Excel traz todos os dias.",
        chart=Chart("lines", 0, (1, 3, 2)),
    )


def _drawdown(wealth: WealthReport) -> Table:
    worst = wealth.max_drawdown
    if worst is None:
        note = "A carteira não ficou abaixo do pico em nenhum dia."
    elif worst.recovered is None:
        note = "No fim do período, a carteira ainda não tinha voltado ao pico."
    else:
        note = ""
    return Table(
        "Maior queda",
        "Maior queda desde um pico",
        [
            Column("Pico", "date"),
            Column("Fundo", "date"),
            Column("Volta ao pico", "date"),
            Column("Queda", "percent"),
        ],
        [(worst.peak, worst.trough, worst.recovered, worst.pct)] if worst else [],
        note=note,
    )


def _names(tickers: list[str]) -> str:
    return ", ".join(dict.fromkeys(tickers))
