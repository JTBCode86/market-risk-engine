from datetime import date

import streamlit as st

from calculation import header, needs_portfolio
from formatting import brl, number, percent
from on_demand import on_demand
from period_forms import wealth_options
from wealth_charts import drawdown_chart, wealth_chart, wealth_table


def day(text: str) -> str:
    return f"{date.fromisoformat(text):%d/%m/%Y}"


def warnings(result: dict) -> None:
    """O que torna o resultado diferente da carteira inteira ou dos dados reais."""
    if result["excluded"]:
        st.info(
            f"Ficaram de fora: {', '.join(result['excluded'])}. O cálculo só usa ações, FIIs e "
            "renda fixa."
        )
    for item in result["proxies"]:
        st.warning(
            f"**{item['ticker']}** só tem preços desde {day(item['until'])}. Antes disso, o "
            f"resultado usa as variações de **{item['proxy']}**: é uma suposição."
        )
    if result["without_income"]:
        st.warning(
            f"Os proventos de {', '.join(result['without_income'])} não estão no resultado, porque "
            "os preços enviados não são ajustados. O retorno real teria sido maior se eles pagaram "
            "algum. Para incluir os das ações, envie o CSV de proventos no painel lateral."
        )


def fixed_income(result: dict) -> None:
    """Cada tipo de titulo segue uma regra, e as duas aparecem juntas no mesmo resultado."""
    rules = []
    if result["at_market"]:
        rules.append(
            f"**{', '.join(result['at_market'])}**: preço de venda do Tesouro Direto em cada dia. "
            "Os juros semestrais, quando existem, são reinvestidos no próprio título."
        )
    if result["contracted"]:
        rules.append(
            f"**{', '.join(result['contracted'])}**: taxa contratada, a mesma em todo o período, "
            "com a Selic no lugar do CDI. Como não há preço de mercado aberto, as quedas e o risco "
            "do banco não aparecem aqui."
        )
    if rules:
        st.info("Como a renda fixa foi calculada:\n" + "".join(f"\n- {rule}" for rule in rules))


def added_income(result: dict) -> None:
    items = result["income_added"]
    if not items:
        return
    gaps = sum(item["gaps"] for item in items)
    missing = ""
    if gaps:
        count = "1 mês" if gaps == 1 else f"{gaps} meses"
        missing = f" Em {count} não havia um valor confiável, e nada foi somado."
    st.info(
        f"O resultado inclui a renda e a amortização de {', '.join(i['ticker'] for i in items)}, "
        "reinvestidas no próprio fundo. Os valores são os informados à CVM, contados no último "
        f"pregão de cada mês.{missing}"
    )


def dividends(result: dict) -> None:
    added = result["dividends_added"]
    if added:
        names = ", ".join(item["ticker"] for item in added)
        count = sum(item["payments"] for item in added)
        st.info(
            f"O resultado inclui os proventos que você informou de {names} "
            f"({'1 pagamento' if count == 1 else f'{count} pagamentos'} no período), antes do "
            "imposto e reinvestidos na própria ação no pregão seguinte à data com."
        )
    if result["dividends_in_price"]:
        st.info(
            f"Os proventos que você informou de {', '.join(result['dividends_in_price'])} não "
            "foram somados aqui, porque o preço ajustado já os inclui."
        )


def show(result: dict) -> None:
    count = result["contributions"]
    contributions = (
        f", mais {count} {'aporte' if count == 1 else 'aportes'} de {brl(result['monthly'])}"
        if count
        else ", sem aportes"
    )
    st.caption(
        f"De {day(result['start'])} a {day(result['end'])}: {brl(result['initial'])} no início"
        f"{contributions}. Total aplicado: {brl(result['invested'])}.".replace("$", "\\$")
    )
    warnings(result)
    fixed_income(result)
    added_income(result)
    dividends(result)
    # sem os centavos: com eles, um valor de seis digitos aparece cortado no quadro
    final, saved, drop = st.columns(3)
    final.metric(
        "Patrimônio final",
        f"R$ {number(result['final'], 0)}",
        f"{percent(result['total_return'])} no período",
        border=True,
    )
    saved.metric(
        "Na Selic teria sido",
        f"R$ {number(result['selic_final'], 0)}",
        f"{percent(result['selic_return'])} no período",
        border=True,
    )
    worst = result["max_drawdown"]
    drop.metric("Maior queda", percent(worst["pct"]) if worst else "Nenhuma", border=True)
    st.altair_chart(wealth_chart(wealth_table(result["daily"])), width="stretch")

    st.subheader("Quanto ela caiu no caminho?")
    if worst:
        back = (
            f"voltou ao pico em {day(worst['recovered'])}"
            if worst["recovered"]
            else "ainda não tinha voltado ao pico no fim do período"
        )
        st.markdown(
            f"A maior queda foi de {day(worst['peak'])} a {day(worst['trough'])}, e a carteira "
            f"{back}. Os aportes não entram nesta conta, para não esconder a perda."
        )
        st.altair_chart(drawdown_chart(result["daily"]), width="stretch")
    else:
        st.info("A carteira não ficou abaixo do pico em nenhum dia.")
    st.caption(
        "A carteira volta aos pesos de hoje em todo primeiro pregão do mês. Custos de compra e "
        "venda e impostos não são descontados, nem da carteira nem da Selic. Como você escolheu "
        "os ativos já sabendo o que aconteceu, o resultado tende a parecer melhor do que seria, e "
        "não diz quanto ela vai render."
    )


header("Patrimônio", "Quanto a carteira teria rendido com aportes todo mês?")
current = needs_portfolio()
if current:
    result = on_demand("wealth", "Calcular patrimônio", wealth_options(current))
    if result:
        show(result)
