from datetime import date

import streamlit as st

from calculation import header, needs_report
from charts import value_bars
from formatting import METHODS, brl, number, percent
from var_report import (
    EFFECTS,
    class_table,
    contribution_table,
    contribution_view,
    methods_table,
    pick,
)

# mais barras que isso nao cabem bem na tela; a tabela mostra todas
MAX_BARS = 15


def show(report: dict) -> None:
    start, end = (f"{date.fromisoformat(report[key]):%d/%m/%Y}" for key in ("start", "end"))
    st.caption(f"Calculado com {report['observations']} dias de dados, de {start} a {end}.")
    left, middle, right = st.columns(3)
    method = left.radio("Método", list(METHODS), format_func=METHODS.get, horizontal=True)
    confidence = middle.radio(
        "Confiança", [0.99, 0.95], format_func=lambda c: percent(c, 0), horizontal=True
    )
    days = right.radio(
        "Prazo", [1, 10], format_func=lambda d: "1 dia" if d == 1 else f"{d} dias", horizontal=True
    )
    (result,) = pick(report["results"], confidence, days, method)
    show_total(result, report)
    show_classes(result, pick(report["by_class"], confidence, days, method))
    show_contributions(report["contributions"], confidence, days, method)


def show_total(result: dict, report: dict) -> None:
    var, share, cvar = st.columns(3)
    var.metric("VaR (R$)", number(result["amount"]), border=True)
    share.metric("Parte da exposição", percent(result["pct"], 2), border=True)
    cvar.metric("CVaR (R$)", number(result["cvar"]), border=True)
    days = result["horizon_days"]
    period = "um dia" if days == 1 else f"{days} dias"
    st.markdown(
        f"Em {percent(result['confidence'], 0)} dos casos, a perda em {period} não deve passar de "
        f"**{brl(result['amount'])}**. Nos outros {percent(1 - result['confidence'], 0)}, a perda "
        f"média é de **{brl(result['cvar'])}** (CVaR)."
    )
    st.subheader("Comparação dos métodos")
    same_case = pick(report["results"], result["confidence"], days)
    st.dataframe(methods_table(same_case), hide_index=True, width="stretch")


def show_classes(result: dict, items: list[dict]) -> None:
    st.subheader("VaR por classe")
    table = class_table(items)
    st.altair_chart(value_bars(table, "classe", "amount", "texto", "Classe"), width="stretch")
    gain = result["diversification"]
    effect = (
        "a menos, porque as classes não perdem todas no mesmo dia"
        if gain >= 0
        else "a mais: neste método, juntar as classes pode aumentar o risco medido"
    )
    st.caption(
        f"Cada classe como se fosse a carteira inteira. A soma é {brl(table['amount'].sum())}; o "
        f"VaR da carteira é {brl(abs(gain))} {effect}."
    )


def show_contributions(items: list[dict], confidence: float, days: int, method: str) -> None:
    st.subheader("Contribuição de cada posição")
    if method == "historical":
        # um ano tem poucos dias muito ruins para dividir o risco por posicao
        method = "parametric"
        st.info(
            "O método histórico não permite dividir o risco por posição com confiança. "
            "Esta parte usa o **paramétrico**, e por isso a soma é a do VaR dele."
        )
    table = contribution_table(pick(items, confidence, days, method))
    # as que mais pesam, para mais ou para menos
    largest = table["component"].abs().nlargest(MAX_BARS).index
    bars = table[table.index.isin(largest)]
    st.altair_chart(value_bars(bars, "ativo", "component", "texto", "Ativo", EFFECTS), width="stretch")
    if len(bars) < len(table):
        st.caption(f"O gráfico mostra as {len(bars)} que mais pesam; a tabela, todas.")
    st.caption(
        "A soma das contribuições é o VaR da carteira. Um valor negativo indica que a posição "
        "protege a carteira. O marginal é quanto o VaR muda para cada R$ 1 a mais comprado."
    )
    st.dataframe(contribution_view(table), hide_index=True, width="stretch")


header("VaR", "Quanto a carteira pode perder em um dia ruim, e de onde vem esse risco.")
report = needs_report()
if report:
    show(report)
