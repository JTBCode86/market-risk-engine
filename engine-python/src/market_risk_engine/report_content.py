"""Conteudo do relatorio, igual para PDF e Excel: a parte do risco e a juncao com as outras."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import date
from typing import Any

from market_risk_engine.backtest import LOOKBACK_DAYS, BacktestReport, compute_backtest
from market_risk_engine.income import compute_income
from market_risk_engine.market_data import PriceRouter
from market_risk_engine.market_history import MarketSources
from market_risk_engine.portfolio import AssetType, Portfolio
from market_risk_engine.report_income import TITLE as INCOME_TITLE
from market_risk_engine.report_income import build_income
from market_risk_engine.report_model import (
    DISCLAIMER,
    Cell,
    Chart,
    Column,
    Headline,
    Report,
    Section,
    Table,
    not_calculated,
)
from market_risk_engine.report_wealth import TITLE as WEALTH_TITLE
from market_risk_engine.report_wealth import build_wealth
from market_risk_engine.stress import StressReport, compute_stress
from market_risk_engine.var_report import VarReport, compute_var_report
from market_risk_engine.wealth import compute_wealth

RISK, WEALTH, INCOME = "risk", "wealth", "income"
TITLES = {RISK: "Risco de mercado", WEALTH: WEALTH_TITLE, INCOME: INCOME_TITLE}

METHODS = {"historical": "Histórico", "parametric": "Paramétrico", "monte_carlo": "Monte Carlo"}
CLASSES = {
    AssetType.ACAO: "Ações",
    AssetType.FII: "FIIs",
    AssetType.OPCAO: "Opções",
    AssetType.CRI: "CRI",
    AssetType.CRA: "CRA",
    AssetType.DEBENTURE: "Debêntures",
    AssetType.RENDA_FIXA: "Renda fixa",
}
ASSESSMENTS = {
    "compatible": "Compatível",
    "underestimates_risk": "Subestima o risco",
    "overestimates_risk": "Superestima o risco",
}
CLUSTERING = {
    "clustered": "Sim",
    "not_clustered": "Não",
    "insufficient": "Poucas exceções",
}
SCENARIOS = {
    "market_crisis": "Crise geral",
    "rates_up": "Alta de juros",
    "credit_crisis": "Crise de crédito",
    "rally": "Alta do mercado",
    "parallel_up": "Juros sobem 1 ponto",
    "parallel_down": "Juros caem 1 ponto",
    "steepening": "Curva mais inclinada",
    "flattening": "Curva menos inclinada",
    "butterfly": "Pontas sobem, meio cai",
    "vol_up": "Volatilidade sobe 25%",
    "vol_down": "Volatilidade cai 25%",
}
BETA_MARKETS = {"funds": "Fundos do Ibovespa", "demo": "Fictício"}


def compute_report(
    portfolio: Portfolio,
    sources: MarketSources,
    end: date,
    *,
    parts: str | None = None,
    scenarios_csv: str | None = None,
    wealth: Mapping[str, Any] | None = None,
    income_months: int = 12,
    dividends_csv: str | None = None,
) -> Report:
    """`parts` e como `risk,wealth,income`, e vazio e so o risco; `wealth`, ver `compute_wealth`."""
    chosen = parse_parts(parts)
    options = dict(wealth or {})
    substitutes: list[str] = []

    def wealth_section() -> Section:
        result = compute_wealth(
            portfolio, sources, end, dividends_csv=dividends_csv, **options
        )
        substitutes.extend(p.proxy for p in result.proxies)
        return build_wealth(result)

    build: dict[str, Callable[[], Section]] = {
        RISK: lambda: _risk_section(portfolio, sources, end, scenarios_csv),
        WEALTH: wealth_section,
        INCOME: lambda: build_income(
            compute_income(
                portfolio, sources, end, months=income_months, dividends_csv=dividends_csv
            )
        ),
    }
    # primeiro o periodo mais longo: assim cada ticker da EODHD gasta uma consulta, e nao duas
    longer = options.get("months", 12) * 31 > LOOKBACK_DAYS
    done: dict[str, Section] = {}
    failures: dict[str, ValueError] = {}
    for part in sorted(chosen, key=lambda p: p != WEALTH if longer else chosen.index(p)):
        try:
            done[part] = build[part]()
        except ValueError as exc:
            failures[part] = exc
            done[part] = not_calculated(TITLES[part], TITLES[part], exc)
    if len(failures) == len(chosen):
        if len(chosen) == 1:
            raise failures[chosen[0]]
        raise ValueError("; ".join(f"{TITLES[p]}: {failures[p]}" for p in chosen))

    sections = [done[part] for part in chosen]
    notices = [DISCLAIMER]
    if RISK in done and RISK not in failures:
        kinds = (AssetType.ACAO, AssetType.FII, AssetType.OPCAO)
        notices += _price_notices(portfolio, sources, kinds, substitutes)
    elif WEALTH in done and WEALTH not in failures:
        kinds = (AssetType.ACAO, AssetType.FII)
        notices += _price_notices(portfolio, sources, kinds, substitutes)
    only_risk = chosen == [RISK]
    return Report(
        title="Relatório de risco de mercado" if only_risk else "Relatório da carteira",
        file_name="relatorio-risco" if only_risk else "relatorio-carteira",
        as_of=next((s.as_of for s in sections if s.as_of), end),
        notices=notices,
        sections=sections,
    )


def parse_parts(text: str | None) -> list[str]:
    """As partes pedidas, sempre na mesma ordem."""
    names = {name.strip() for name in (text or RISK).split(",")}
    if not names <= set(TITLES):
        raise ValueError(f"parts: use {', '.join(TITLES)}, separados por virgula")
    return [part for part in TITLES if part in names]


def _risk_section(
    portfolio: Portfolio, sources: MarketSources, end: date, scenarios_csv: str | None
) -> Section:
    # o backtest primeiro, pelo mesmo motivo: ele usa mais historico que o VaR
    backtest: BacktestReport | str
    try:
        backtest = compute_backtest(portfolio, sources, end)
    except ValueError as exc:
        # pode faltar historico so para o backtest; se for outro problema, o VaR falha abaixo
        backtest = str(exc)
    var = compute_var_report(portfolio, sources, end)
    stress = compute_stress(portfolio, sources, end, scenarios_csv)
    return build_risk(portfolio, var, backtest, stress)


def build_risk(
    portfolio: Portfolio, var: VarReport, backtest: BacktestReport | str, stress: StressReport
) -> Section:
    headline: Headline = [
        ("Valor de mercado (R$)", var.market_value, "money"),
        ("Exposição bruta (R$)", var.gross_exposure, "money"),
    ]
    for item in var.results:
        if (item.method, item.confidence, item.horizon_days) == ("historical", 0.99, 1):
            headline.append(("VaR histórico, 99%, 1 dia (R$)", item.amount, "money"))
            if item.with_liquidity is not None:
                partial = "" if var.liquidity.coverage == 1 else ", parcial"
                label = f"Esse VaR com o custo de sair{partial} (R$)"
                headline.append((label, item.with_liquidity, "money"))
            headline.append(("CVaR histórico, 99%, 1 dia (R$)", item.cvar, "money"))
    worst = min(stress.scenarios, key=lambda s: s.pnl)
    headline.append((f"Pior cenário: {_scenario(worst.scenario.name)} (R$)", worst.pnl, "money"))

    tables = [
        _positions(portfolio, var.gross_exposure),
        _var(var),
        _by_class(var),
        _contributions(var),
        _liquidity(var),
        *_backtest(backtest),
        *_stress(stress),
        _rate_scenarios(var),
        _fixed_income(var),
        _credit(var),
        _options(var),
    ]
    return Section(
        TITLES[RISK],
        headline,
        # uma tabela vazia so aparece quando a nota explica o motivo
        [t for t in tables if t.rows or t.name == "Backtest"],
        var.end,
    )


def _price_notices(
    portfolio: Portfolio,
    sources: MarketSources,
    kinds: tuple[AssetType, ...],
    substitutes: list[str],
) -> list[str]:
    if not isinstance(sources.prices, PriceRouter):
        return []
    names = [
        p.ticker if p.asset_type in (AssetType.ACAO, AssetType.FII) else p.underlying
        for p in portfolio.positions
        if p.asset_type in kinds
    ]
    origins = sources.prices.origins(list(dict.fromkeys([*names, *substitutes])))
    demo = [t for t, origin in origins.items() if origin == "demo"]
    online = [t for t, origin in origins.items() if origin == "online"]
    notices = []
    if demo:
        notices.append(f"Preços fictícios, só para demonstração: {', '.join(demo)}.")
    if online:
        notices.append(
            f"Preços da EODHD ({', '.join(online)}): o plano gratuito é para uso pessoal. "
            "Não mostre este relatório a outras pessoas."
        )
    return notices


def _positions(portfolio: Portfolio, gross: float) -> Table:
    return Table(
        "Posições",
        "Posições da carteira",
        [
            Column("Classe"),
            Column("Ativo"),
            Column("Quantidade", "number"),
            Column("Preço (R$)", "money"),
            Column("Vencimento", "date"),
            Column("Valor (R$)", "money"),
            Column("% da exposição", "percent"),
        ],
        [
            (
                CLASSES[p.asset_type],
                p.ticker,
                p.quantity,
                p.price,
                p.maturity,
                p.market_value,
                p.market_value / gross,
            )
            for p in portfolio.positions
        ],
        note="Quantidade negativa é posição vendida.",
    )


def _var(var: VarReport) -> Table:
    return Table(
        "VaR e CVaR",
        "VaR e CVaR da carteira",
        [
            Column("Método"),
            Column("Confiança", "percent"),
            Column("Prazo (dias)", "integer"),
            Column("VaR (R$)", "money"),
            Column("VaR (%)", "percent"),
            Column("CVaR (R$)", "money"),
            Column("CVaR (%)", "percent"),
            Column("VaR de mercado (R$)", "money", detail=True),
            Column("VaR de spread (R$)", "money", detail=True),
            Column("Diversificação (R$)", "money", detail=True),
            Column("VaR com liquidez (R$)", "money", detail=True),
        ],
        [
            (
                METHODS[r.method],
                r.confidence,
                r.horizon_days,
                r.amount,
                r.pct,
                r.cvar,
                r.cvar_pct,
                r.market_amount,
                r.spread_amount,
                r.diversification,
                r.with_liquidity,
            )
            for r in var.results
        ],
        note=(
            "VaR é a perda que só é superada em 5% ou 1% dos casos; CVaR, a perda média nesses "
            f"casos. Calculados com {var.observations} dias, de {var.start:%d/%m/%Y} a "
            f"{var.end:%d/%m/%Y}. Percentuais sobre a exposição bruta."
        ),
    )


def _by_class(var: VarReport) -> Table:
    def rows(items) -> list[tuple[Cell, ...]]:
        return [
            (
                CLASSES[i.asset_class],
                METHODS[i.method],
                i.confidence,
                i.horizon_days,
                i.amount,
                i.pct,
                i.cvar,
            )
            for i in items
        ]

    return Table(
        "VaR por classe",
        "VaR de cada classe isolada",
        [
            Column("Classe"),
            Column("Método"),
            Column("Confiança", "percent"),
            Column("Prazo (dias)", "integer"),
            Column("VaR (R$)", "money"),
            Column("VaR (% da classe)", "percent"),
            Column("CVaR (R$)", "money"),
        ],
        rows(var.by_class),
        note="A soma das classes costuma passar do total, porque elas nem sempre perdem juntas.",
        summary_rows=rows(i for i in var.by_class if (i.confidence, i.horizon_days) == (0.99, 1)),
        summary_note="Aqui, só 99% e 1 dia; o Excel traz todos os casos.",
    )


def _contributions(var: VarReport) -> Table:
    def rows(items) -> list[tuple[Cell, ...]]:
        return [
            (
                c.ticker,
                CLASSES[c.asset_class],
                METHODS[c.method],
                c.confidence,
                c.horizon_days,
                c.exposure,
                c.component,
                c.share,
                c.marginal,
            )
            for c in items
        ]

    main = [
        c
        for c in var.contributions
        if (c.method, c.confidence, c.horizon_days) == ("parametric", 0.99, 1)
    ]
    return Table(
        "Contribuição",
        "Contribuição de cada posição para o VaR",
        [
            Column("Ativo"),
            Column("Classe"),
            Column("Método", detail=True),
            Column("Confiança", "percent", detail=True),
            Column("Prazo (dias)", "integer", detail=True),
            Column("Exposição (R$)", "money"),
            Column("Contribuição (R$)", "money"),
            Column("% do VaR", "percent"),
            Column("VaR marginal", "number", detail=True),
        ],
        rows(var.contributions),
        note="Contribuição negativa é de posição que protege a carteira.",
        summary_rows=rows(sorted(main, key=lambda c: -c.component)),
        summary_note="Aqui, só o método paramétrico a 99% e 1 dia.",
    )


def _liquidity(var: VarReport) -> Table:
    liquidity = var.liquidity
    sources = {"portfolio": "Da carteira", "treasury": "Tesouro", None: "Não informada"}
    note = (
        "Custo de sair pelo bid (ou pelo ask, em posição vendida), em relação ao preço da "
        "carteira. Nos títulos públicos é zero: o preço de referência já é o de venda. O spread "
        "costuma aumentar em uma crise, e o tamanho da posição não entra na conta."
    )
    if liquidity.coverage < 1:
        note += (
            " Sem cotação, o custo é desconhecido, e não zero: há posições sem cotação, e o VaR "
            "com o custo de sair está incompleto."
        )
    return Table(
        "Liquidez",
        "Custo de liquidez",
        [
            Column("Ativo"),
            Column("Classe", detail=True),
            Column("Valor (R$)", "money"),
            Column("Bid (R$)", "money"),
            Column("Ask (R$)", "money"),
            Column("Spread", "percent"),
            Column("Custo de sair (R$)", "money"),
            Column("Cotação"),
            Column("Dia da cotação", "date", detail=True),
        ],
        # sem nenhuma cotacao, nao ha o que mostrar
        []
        if liquidity.cost is None
        else [
            (
                i.ticker,
                CLASSES[i.asset_type],
                i.market_value,
                i.bid,
                i.ask,
                i.spread_pct,
                i.cost,
                sources[i.source],
                i.quote_day,
            )
            for i in liquidity.items
        ],
        note=note,
    )


def _backtest(backtest: BacktestReport | str) -> list[Table]:
    columns = [
        Column("Método"),
        Column("Confiança", "percent"),
        Column("Exceções", "integer"),
        Column("Esperadas", "number"),
        Column("p-valor", "number"),
        Column("Resultado"),
        Column("Em dias seguidos"),
    ]
    title = "Backtesting do VaR de 1 dia"
    if isinstance(backtest, str):
        return [Table("Backtest", title, columns, [], note=f"Não calculado: {backtest}.")]
    exceptions = [
        (e.day, METHODS[e.method], e.confidence, e.loss, e.var) for e in backtest.exceptions
    ]
    return [
        Table(
            "Backtest",
            title,
            columns,
            [
                (
                    METHODS[r.method],
                    r.confidence,
                    r.exceptions,
                    r.expected,
                    r.kupiec.p_value,
                    ASSESSMENTS[r.kupiec.assessment],
                    CLUSTERING[r.independence.assessment],
                )
                for r in backtest.results
            ],
            note=(
                "Exceção é um dia em que a perda passou do VaR calculado na véspera. Foram "
                f"testados {backtest.observations} dias, de {backtest.start:%d/%m/%Y} a "
                f"{backtest.end:%d/%m/%Y}. O teste de Kupiec aceita a quantidade de exceções "
                "quando o p-valor é de pelo menos 0,05; isso não prova que o VaR está certo. "
                "“Em dias seguidos” usa o teste de Christoffersen: diz se uma exceção aumenta a "
                "chance de outra no dia seguinte."
            ),
        ),
        Table(
            "Exceções",
            "Dias em que a perda passou do VaR",
            [
                Column("Dia", "date"),
                Column("Método"),
                Column("Confiança", "percent"),
                Column("Perda (R$)", "money"),
                Column("VaR (R$)", "money"),
            ],
            exceptions,
            summary_rows=[row for row in exceptions if row[2] == 0.99],
            summary_note="Aqui, só as de 99%.",
        ),
    ]


def _stress(stress: StressReport) -> list[Table]:
    classes = [c.asset_class for c in stress.scenarios[0].by_class]
    # a coluna so aparece quando ha o que mostrar
    with_beta = [Column("Pelo beta (R$)", "money")] if stress.betas else []
    beta_note = f" Resultado pelo beta indisponível: {stress.beta_problem}."
    by_class = [Column(f"{CLASSES[c]} (R$)", "money", detail=True) for c in classes]
    return [
        Table(
            "Stress",
            "Stress tests",
            [
                Column("Cenário"),
                Column("Resultado (R$)", "money"),
                *with_beta,
                Column("% da exposição", "percent"),
                Column("Ações", "percent"),
                Column("FIIs", "percent"),
                Column("Juros prefix. (p.p.)", "points"),
                Column("Juros reais (p.p.)", "points"),
                Column("Spread (p.p.)", "points"),
                Column("Volat.", "percent"),
                *by_class,
            ],
            [
                (
                    _scenario(s.scenario.name),
                    s.pnl,
                    *([s.with_beta.pnl] if s.with_beta else []),
                    s.pct,
                    s.scenario.stocks,
                    s.scenario.funds,
                    s.scenario.nominal_rates,
                    s.scenario.real_rates,
                    s.scenario.spread,
                    s.scenario.volatility,
                    *(c.pnl for c in s.by_class),
                )
                for s in stress.scenarios
            ],
            note=(
                "Resultado negativo é perda. Os cenários não têm probabilidade, e os choques de "
                "ações, FIIs, spread e volatilidade são hipóteses."
                + (beta_note if stress.beta_problem else "")
            ),
            chart=Chart("bars", 0, (1,)),
        ),
        Table(
            "Betas",
            "Beta das ações",
            [
                Column("Ação"),
                Column("Beta", "number"),
                Column("Correlação", "number"),
                Column("Mercado"),
                Column("De", "date"),
                Column("Até", "date"),
            ],
            [
                (b.ticker, b.beta, b.correlation, BETA_MARKETS[b.market], b.start, b.end)
                for b in stress.betas
            ],
            note=(
                "O beta diz quanto a ação se moveu, em média, para cada 1% do mercado. No resultado "
                "pelo beta, ele multiplica o choque de ações. Com correlação perto de zero, o beta "
                "diz pouco. Fundos que copiam o Ibovespa: dados abertos da CVM, licença ODbL."
            ),
        ),
        Table(
            "Piores dias",
            "Piores dias do último ano",
            [
                Column("Dia", "date"),
                Column("Resultado (R$)", "money"),
                Column("% da exposição", "percent"),
                *by_class,
            ],
            [(d.day, d.pnl, d.pct, *(c.pnl for c in d.by_class)) for d in stress.worst_days],
            note="A carteira de hoje com as variações daquele dia, sem o spread de crédito.",
        ),
    ]


def _rate_scenarios(var: VarReport) -> Table:
    return Table(
        "Sensibilidade",
        "Sensibilidade a juros e volatilidade",
        [Column("Cenário"), Column("Resultado (R$)", "money")],
        [(_scenario(s.name), s.pnl) for s in var.scenarios],
        note="Efeito na renda fixa, no crédito privado e nas opções; ações e FIIs não mudam.",
    )


def _fixed_income(var: VarReport) -> Table:
    return Table(
        "Renda fixa",
        "Renda fixa",
        [
            Column("Ativo"),
            Column("Vencimento", "date"),
            Column("Preço (R$)", "money"),
            Column("Preço pelas curvas (R$)", "money"),
            Column("DV01 (R$)", "money"),
            Column("Duration", "number"),
        ],
        [
            (i.ticker, i.maturity, i.price, i.model_price, i.dv01, i.duration)
            for i in var.fixed_income
        ],
        note=(
            "DV01 é a perda se os juros subirem 0,01 ponto; duration, a queda em % se subirem "
            "1 ponto."
        ),
    )


def _credit(var: VarReport) -> Table:
    return Table(
        "Crédito",
        "Crédito privado",
        [
            Column("Ativo"),
            Column("Vencimento", "date"),
            Column("Preço (R$)", "money"),
            Column("Preço pelo modelo (R$)", "money"),
            Column("Spread", "percent"),
            Column("DV01 (R$)", "money"),
            Column("DV01 do spread (R$)", "money"),
            Column("Origem do spread", detail=True),
            Column("Origem da oscilação", detail=True),
        ],
        [
            (
                i.ticker,
                i.maturity,
                i.price,
                i.model_price,
                i.spread,
                i.dv01,
                i.spread_dv01,
                i.spread_detail,
                i.spread_vol_source,
            )
            for i in var.credit
        ],
        note="Não inclui a perda por calote do emissor.",
    )


def _options(var: VarReport) -> Table:
    return Table(
        "Opções",
        "Opções",
        [
            Column("Ativo"),
            Column("Ativo-objeto"),
            Column("Vencimento", "date"),
            Column("Vol. implícita", "percent"),
            Column("Delta", "number"),
            Column("Gama", "number"),
            Column("Vega (R$)", "money"),
            Column("Teta (R$)", "money"),
            Column("Rô (R$)", "money"),
        ],
        [
            (
                i.ticker,
                i.underlying,
                i.maturity,
                i.implied_vol,
                i.greeks.delta,
                i.greeks.gamma,
                i.greeks.vega,
                i.greeks.theta,
                i.greeks.rho,
            )
            for i in var.options
        ],
        note="Gregas da posição inteira. Vega e rô: para 1 ponto percentual; teta: 1 dia útil.",
    )


def _scenario(name: str) -> str:
    return SCENARIOS.get(name, name)
