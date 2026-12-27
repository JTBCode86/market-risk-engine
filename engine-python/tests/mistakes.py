"""Erros de proposito, usados para provar que o teste de referencia percebe um calculo errado.

Cada um troca um trecho do motor por outro plausivel: sinal, unidade, prazo, indice ou filtro. Os
trechos sao conferidos em `test_mistakes.py`, para que a prova acompanhe o codigo.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Mistake:
    area: str
    name: str
    file: str
    right: str
    wrong: str
    unit_test: str | None = None
    """O teste comum que percebe o erro, quando nenhuma carteira da referencia passa pelo caso."""


MISTAKES = (
    # VaR
    Mistake("VaR", "prazo multiplicado, sem a raiz do tempo", "var.py",
            "root = math.sqrt(horizon_days)", "root = float(horizon_days)"),
    Mistake("VaR", "quantil sem interpolacao", "var.py",
            "np.quantile(losses, confidence)", 'np.quantile(losses, confidence, method="lower")'),
    Mistake("VaR", "CVaR sem a fracao do ultimo dia da cauda", "var.py",
            "weights[whole:] = size - whole", "weights[whole:] = 0.0"),
    Mistake("VaR", "volatilidade dividida por n, e nao por n - 1", "portfolio_var.py",
            "return returns.cov()", "return returns.cov(ddof=0)"),
    Mistake("VaR", "posicoes repetidas nao somam", "portfolio_var.py",
            "totals[key] = totals.get(key, 0.0) + p.market_value", "totals[key] = p.market_value"),
    Mistake("VaR", "retorno logaritmico no lugar do simples", "market_history.py",
            'linear = compute_returns(prices, "simple")',
            'linear = compute_returns(prices, "log")'),
    Mistake("VaR", "Monte Carlo sem correlacao", "monte_carlo.py",
            "draws @ factor.T * deviations", "draws * deviations"),
    Mistake("VaR", "spread de credito fora do total", "var_report.py",
            "total = var.amount + spread", "total = var.amount"),
    Mistake("VaR", "contribuicao calculada na cauda errada", "risk_contribution.py",
            "[confidence - reach, confidence + reach]", "[confidence - 2 * reach, confidence]"),
    # juros
    Mistake("Juros", "ano de 360 dias na curva", "curves.py",
            "DAYS_PER_YEAR = 252", "DAYS_PER_YEAR = 360"),
    Mistake("Juros", "interpolacao pela taxa, e nao pelo fator", "curves.py",
            "return _unwrap(np.exp(-np.interp(days, self._days, self._log_factors)))",
            "rates = np.interp(days, self.business_days, self.rates)\n        "
            "return _unwrap((1 + rates) ** (-days / DAYS_PER_YEAR))"),
    Mistake("Juros", "taxa de compra no lugar da de venda", "treasury_curves.py",
            'rows["Taxa Venda Manha"]', 'rows["Taxa Compra Manha"]'),
    Mistake("Juros", "feriado de 20 de novembro esquecido", "business_days.py",
            "if with_nov_20 and year >= 2024:", "if False:"),
    Mistake("Juros", "DV01 com o sinal trocado", "rate_risk.py",
            "return (price(down) - price(up)) / 2", "return (price(up) - price(down)) / 2"),
    Mistake("Juros", "choque historico aplicado ao contrario", "shocks.py",
            "np.diff(level, axis=0)", "-np.diff(level, axis=0)"),
    Mistake("Juros", "cupom da NTN-F de 10% dividido por 2", "bonds.py",
            "BondType.NTN_F: 0.0488088", "BondType.NTN_F: 0.05"),
    Mistake("Juros", "pro rata do IPCA ignorado no VNA", "index_data.py",
            "return vna * (index[following] / index[known]) ** (elapsed / total)", "return vna"),
    Mistake("Juros", "VNA da LFT com um dia de Selic a menos", "index_data.py",
            "for day in sorted(rates):\n            vna",
            "for day in sorted(rates)[:-1]:\n            vna"),
    Mistake("Juros", "CDB prefixado sem os juros futuros", "deposits.py",
            "return float(accrued_value * growth * discount)",
            "return float(accrued_value * discount)"),
    # credito
    Mistake("Credito", "spread fora do desconto", "credit_spread.py",
            "discount = curve.discount_factor(terms) * (1 + spread) ** (-terms / DAYS_PER_YEAR)",
            "discount = curve.discount_factor(terms)"),
    Mistake("Credito", "juros ja corridos esquecidos", "credit_spread.py",
            "growth[0] *= accrued_cdi**share", "pass"),
    Mistake("Credito", "parcelas sem reduzir o saldo", "credit.py",
            "outstanding, paid = (count - i) / count, 1 / count",
            "outstanding, paid = 1.0, 1 / count"),
    Mistake("Credito", "preco medio dos fundos, e nao mediano", "cvm_data.py",
            "median = groups.median()", "median = groups.mean()"),
    # opcoes
    Mistake("Opcoes", "vega e rho em unidade cem vezes maior", "greeks.py",
            "_POINT = 0.01", "_POINT = 1.0"),
    Mistake("Opcoes", "theta com o prazo de hoje", "greeks.py",
            "max(round(years * DAYS_PER_YEAR) - 1, 0)", "max(round(years * DAYS_PER_YEAR), 0)"),
    Mistake("Opcoes", "put americana sem exercicio antecipado", "options.py",
            "early = option.style is ExerciseStyle.AMERICAN and (", "early = False and ("),
    Mistake("Opcoes", "choque de 10 dias igual ao de 1 dia", "option_var.py",
            "root = horizon_days**0.5", "root = 1.0"),
    # backtesting e stress
    Mistake("Backtesting", "janela que inclui o proprio dia testado", "backtest.py",
            "past = sliding_window_view(losses, window)[:-1]",
            "past = sliding_window_view(losses, window)[1:]"),
    Mistake("Backtesting", "Kupiec com metade da estatistica", "backtest.py",
            "# o arredondamento pode deixar a estatistica levemente negativa\n"
            "    statistic = max(2 * gap, 0.0)", "statistic = max(gap, 0.0)"),
    Mistake("Stress", "FIIs com o choque das acoes", "stress.py",
            "return scenario.funds", "return scenario.stocks"),
    Mistake("Stress", "beta sobre a variancia da acao", "stress.py",
            'returns["market"].var()', 'returns["stock"].var()'),
    Mistake("Stress", "indice pela media dos fundos, e nao pela mediana", "market_index.py",
            "changes.median(axis=1)", "changes.mean(axis=1)"),
    # liquidez
    Mistake("Liquidez", "vendido sai pelo preco de compra", "liquidity.py",
            "position.price - bid if position.quantity > 0 else ask - position.price",
            "position.price - bid"),
    # patrimonio
    Mistake("Patrimonio", "sem voltar aos pesos no comeco do mes", "wealth.py",
            "starts = np.r_[0, np.flatnonzero(rebalance)]", "starts = np.r_[0]"),
    Mistake("Patrimonio", "aporte rende desde o primeiro dia", "wealth.py",
            "level * np.cumsum(flows / level)", "level * np.cumsum(flows)"),
    Mistake("Patrimonio", "queda medida desde o inicio, e nao do pico", "wealth.py",
            "index / np.maximum.accumulate(index) - 1", "index / index[0] - 1"),
    Mistake("Patrimonio", "Selic rende no proprio dia", "index_data.py",
            "while pending is not None and pending < day:",
            "while pending is not None and pending <= day:"),
    Mistake("Patrimonio", "amortizacao fora do reinvestimento", "wealth.py",
            "paid = m.income + m.amortization", "paid = m.income"),
    Mistake("Patrimonio", "substituto emendado sem acertar o nivel", "wealth.py",
            "raw.loc[before, proxy] * (raw[ticker][first] / path[first])",
            "raw.loc[before, proxy]"),
    Mistake("Patrimonio", "juros semestrais do titulo esquecidos", "fixed_income_history.py",
            "growth[paid_on] *= 1 + coupon * nominal / held[paid_on]", "growth[paid_on] *= 1.0"),
    Mistake("Patrimonio", "juros da NTN-B sobre o valor sem inflacao", "fixed_income_history.py",
            "if bond.kind is BondType.NTN_B:", "if False:"),
    Mistake("Patrimonio", "preco de compra do titulo no lugar do de venda", "treasury_curves.py",
            'columns=["kind", "maturity"], values="bid"',
            'columns=["kind", "maturity"], values="ask"'),
    Mistake("Patrimonio", "110% do CDI como 100%", "fixed_income_history.py",
            "selic_levels(days, share=deposit.rate)", "selic_levels(days)"),
    Mistake("Patrimonio", "CDB de IPCA sem a inflacao", "fixed_income_history.py",
            "return fixed * nominal / nominal[0]", "return fixed"),
    # renda
    Mistake("Renda", "divisao de cotas ignorada", "fund_income.py",
            "factor *= split", "factor *= 1.0"),
    Mistake("Renda", "renda sobre o valor da cota do proprio mes", "fund_income.py",
            "value * previous.nav / factor", "value * row.nav / factor"),
    Mistake("Renda", "renda por cota sem a quantidade", "income.py",
            "totals[m.month][0] += held * m.income", "totals[m.month][0] += m.income"),
    # escritos depois da carteira `variety`, para nao medir so o que ela foi feita para cobrir
    Mistake("VaR", "CVaR normal igual ao VaR", "var.py",
            "return float(norm.pdf(z) / (1 - confidence) / z)", "return 1.0"),
    Mistake("VaR", "buraco de 3 dias nos precos nao preenchido", "returns.py",
            "gap_size > max_gap", "gap_size >= max_gap"),
    Mistake("Juros", "sem o premio da pre depois da ultima LTN", "bonds.py",
            "rates = curves.di.rate(days[~short]) + spread",
            "rates = curves.di.rate(days[~short])",
            unit_test="test_bonds.py"),
    Mistake("Juros", "borboleta com o meio parado", "shocks.py",
            '"butterfly": between(1, -1, 1)', '"butterfly": between(1, 0, 1)'),
    Mistake("Credito", "percentual do CDI ignorado nos juros corridos", "credit_spread.py",
            "accrued_cdi**share", "accrued_cdi"),
    Mistake("Credito", "saldo sem desfazer a parcela ja paga", "credit_marking.py",
            "nominal /= 1 - paid", "pass"),
    Mistake("Opcoes", "rho com o sinal trocado", "greeks.py",
            "rho=float((dear - cheap)", "rho=float((cheap - dear)"),
    Mistake("Opcoes", "volatilidade nao muda no cenario", "option_var.py",
            "vol = max(marked.vol * vol_factor, MIN_VOL)", "vol = marked.vol"),
    Mistake("Backtesting", "um dia a menos na concentracao de excecoes", "backtest.py",
            "broken + PEAK_DAYS", "broken + PEAK_DAYS - 1",
            unit_test="test_backtest.py"),
    Mistake("Backtesting", "VaR negativo aceito como limite", "backtest.py",
            "limits = np.maximum(limits, 0.0)", "limits = limits * 1.0",
            unit_test="test_backtest.py"),
    Mistake("Liquidez", "cobertura sem o modulo da posicao vendida", "liquidity.py",
            "gross = sum(abs(item.market_value) for item in items)",
            "gross = sum(item.market_value for item in items)"),
    Mistake("Patrimonio", "queda recuperada antes de voltar ao pico", "wealth.py",
            "index[trough:] >= index[peak]", "index[trough:] > index[trough]"),
    Mistake("Renda", "primeira versao do informe, e nao a ultima", "fund_income.py",
            'table.drop_duplicates(["fund", "month"], keep="last")',
            'table.drop_duplicates(["fund", "month"], keep="first")',
            unit_test="test_fund_income.py"),
    Mistake("Renda", "media do ano em aberto como ano inteiro", "income.py",
            "date(year, 1, 1),\n            sum(m.income for m in items),",
            "date(year, 1, 1),\n            sum(m.income for m in items) / len(items) * 12,"),
)
