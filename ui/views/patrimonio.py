from datetime import date

import streamlit as st

from calculation import header, needs_portfolio
from formatting import brl, percent
from on_demand import on_demand
from wealth_charts import drawdown_chart, wealth_chart, wealth_table

PERIODS = {12: "1 ano", 24: "2 anos", 36: "3 anos", 60: "5 anos", 120: "10 anos"}
KINDS = {True: "Sim, são ajustados", False: "Não, são os preços puros"}


def day(text: str) -> str:
    return f"{date.fromisoformat(text):%d/%m/%Y}"


def options(current: dict) -> dict:
    """O que a pessoa escolhe; vai para a API junto com a carteira."""
    held = sum(
        item["market_value"]
        for item in current["summary"].get("items", [])
        if item["asset_type"] in ("ACAO", "FII")
    )
    period, first, each_month = st.columns(3)
    chosen = {
        "months": period.selectbox("Período", list(PERIODS), format_func=PERIODS.get),
        "initial": first.number_input(
            "Valor inicial (R$)",
            min_value=1.0,
            value=max(round(held, 2), 1.0),
            step=1000.0,
            help="Começa com o valor atual das suas ações e FIIs.",
        ),
        "monthly": each_month.number_input(
            "Aporte por mês (R$)", min_value=0.0, value=1000.0, step=100.0
        ),
    }
    with st.expander("Algum ativo é novo demais para o período?"):
        chosen["proxies"] = st.text_input(
            "Substitutos",
            placeholder="NOVO3=ANTIGO3, OUTRO11=FUNDO11",
            help="Antes do primeiro preço do ativo, o cálculo usa as variações do substituto.",
        )
    if "prices_csv" in current["payload"]:
        chosen["csv_adjusted"] = st.radio(
            "Os preços que você enviou já são ajustados por proventos?",
            list(KINDS),
            format_func=KINDS.get,
            index=None,
            horizontal=True,
        )
    return chosen


def warnings(result: dict) -> None:
    """O que torna o resultado diferente da carteira inteira ou dos dados reais."""
    if result["excluded"]:
        st.info(
            f"Ficaram de fora: {', '.join(result['excluded'])}. Por enquanto, o cálculo só usa "
            "ações e FIIs."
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
            "algum."
        )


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
    added_income(result)
    final, saved, drop = st.columns(3)
    final.metric(
        "Patrimônio final",
        brl(result["final"]),
        f"{percent(result['total_return'])} no período",
        border=True,
    )
    saved.metric(
        "Na Selic teria sido",
        brl(result["selic_final"]),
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
    result = on_demand("wealth", "Calcular patrimônio", options(current))
    if result:
        show(result)
