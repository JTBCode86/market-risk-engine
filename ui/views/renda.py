from datetime import date

import pandas as pd
import streamlit as st

from calculation import header, needs_portfolio
from formatting import brl, number, percent
from income_charts import income_chart, income_table, month_name
from on_demand import on_demand
from period_forms import income_period

REASONS = {
    "missing": "Informe não publicado ou sem preencher",
    "negative": "Valor negativo",
    "too_high": "Valor alto demais: mais de 10% de renda ou 100% de amortização no mês",
    "repeated": "O mesmo valor como renda e como amortização",
    "unit_changed": "As cotas foram divididas ou agrupadas neste mês",
    "bad_unit_value": "O valor da cota falta ou mudou demais de um mês para o outro",
}


EXAMPLE = (
    ("ticker", "type", "record_date", "payment_date", "amount"),
    ("ABCD3", "DIVIDENDO", date(2026, 4, 20), date(2026, 5, 10), 0.85),
    ("ABCD3", "JCP", date(2026, 8, 14), None, 0.32),
)


def example_file(excel: bool = False) -> str:
    """O modelo de proventos; com `excel`, no formato do Excel em portugues."""
    separator, decimal, dates = (";", ",", "%d/%m/%Y") if excel else (",", ".", "%Y-%m-%d")

    def cell(value) -> str:
        if isinstance(value, date):
            return value.strftime(dates)
        return "" if value is None else str(value).replace(".", decimal)

    return "".join(separator.join(map(cell, row)) + "\n" for row in EXAMPLE)


def dividends_format() -> None:
    with st.expander("Como informar os proventos das ações?"):
        st.markdown(
            "Não há fonte aberta e gratuita com esses valores, por isso eles vêm de um arquivo seu, "
            "enviado no painel lateral. É uma linha por pagamento:"
        )
        st.code(example_file(), language=None)
        st.markdown(
            "- `type`: DIVIDENDO ou JCP.\n"
            "- `record_date`: a data com, último dia para ter direito.\n"
            "- `payment_date`: quando o dinheiro entra. Sem ela, vale o mês da data com.\n"
            "- `amount`: o valor por ação, antes do imposto.\n\n"
            "Os valores estão na página de relações com investidores de cada empresa. Se a ação "
            "foi dividida ou agrupada depois, corrija o valor antigo."
        )
        st.download_button(
            "Modelo para o Excel em português",
            example_file(excel=True).encode("utf-8-sig"),
            "proventos_modelo.csv",
            "text/csv",
            icon=":material/table_view:",
        )


def notices(result: dict) -> None:
    if result["demo"]:
        st.info(f"Renda fictícia, só para demonstração: {', '.join(result['demo'])}.")
    if result["not_found"]:
        st.warning(
            f"A CVM não tem informes com o código de {', '.join(result['not_found'])}. A renda "
            "deles não está na soma."
        )
    if result["without_dividends"]:
        st.info(
            f"Ações sem proventos informados: {', '.join(result['without_dividends'])}. Se elas "
            "pagaram algum, a renda real é maior."
        )
    if result["unused_dividends"]:
        st.warning(
            "O arquivo de proventos tem tickers que não são ações desta carteira, e eles ficaram "
            f"de fora: {', '.join(result['unused_dividends'])}."
        )
    if result["discarded"]:
        count = len(result["discarded"])
        text = "1 mês ficou" if count == 1 else f"{count} meses ficaram"
        st.warning(f"{text} fora da soma por falta de um valor confiável. A renda pode ser maior.")
        with st.expander("Ver os meses descartados"):
            st.dataframe(
                pd.DataFrame(
                    [
                        (item["ticker"], month_name(item["month"]), REASONS[item["reason"]])
                        for item in result["discarded"]
                    ],
                    columns=["FII", "Mês", "Motivo"],
                ),
                hide_index=True,
                width="stretch",
            )


def funds_view(funds: list[dict], months: int) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "FII": item["ticker"],
                "Fundo": item["name"],
                "Cotas": number(item["quantity"], 0),
                "Renda por cota": brl(item["income_per_unit"]),
                "Renda": brl(item["income"]),
                "Sobre o valor atual": _share(item["income_yield"]),
                "Amortização": brl(item["amortization"]),
                "Meses com renda": f"{item['paid_months']} de {months}",
            }
            for item in funds
        ]
    )


def stocks_view(stocks: list[dict]) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "Ação": item["ticker"],
                "Quantidade": number(item["quantity"], 0),
                "Por ação": brl(item["income_per_unit"]),
                "Proventos": brl(item["income"]),
                "Parte em JCP": brl(item["jcp"]),
                "Sobre o valor atual": _share(item["income_yield"]),
                "Pagamentos": item["payments"],
            }
            for item in stocks
        ]
    )


def show_stocks(stocks: list[dict]) -> None:
    st.subheader("Por ação")
    st.dataframe(stocks_view(stocks), hide_index=True, width="stretch")
    undated = sum(item["without_payment_date"] for item in stocks)
    text = "Valores antes do imposto. O JCP tem imposto retido na fonte."
    if undated:
        text += f" Pagamentos sem a data de pagamento, contados no mês da data com: {undated}."
    st.caption(text)


def years_view(years: list[dict], funds: bool, stocks: bool) -> pd.DataFrame:
    table = pd.DataFrame({"Ano": [item["month"][:4] for item in years]})
    if funds:
        table["Renda dos FIIs"] = [brl(item["income"]) for item in years]
        table["Amortização"] = [brl(item["amortization"]) for item in years]
    if stocks:
        table["Proventos das ações"] = [brl(item["stock_income"]) for item in years]
    return table


def _share(value: float | None) -> str:
    return "-" if value is None else percent(value)


def show(result: dict) -> None:
    st.caption(
        f"De {month_name(result['start'])} a {month_name(result['end'])}, com a quantidade que "
        "você tem hoje. Se você comprou no meio do período, recebeu menos do que isto."
    )
    notices(result)
    funds, stocks = result["funds"], result["stocks"]
    if not funds and not stocks:
        return
    average = (result["income"] + result["stock_income"]) / result["months"]
    values = [("Média por mês", average, None)]
    if stocks:
        values.insert(0, ("Proventos das ações", result["stock_income"], None))
    if funds:
        values.insert(0, ("Renda dos FIIs", result["income"], None))
        returned = "Devolução de parte do dinheiro investido. Não é renda: a cota passa a valer menos."
        values.append(("Amortização", result["amortization"], returned))
    # quatro quadros lado a lado cortam os valores; dois por linha mostram tudo
    per_row = 2 if len(values) == 4 else len(values)
    for start in range(0, len(values), per_row):
        row = values[start : start + per_row]
        for column, (label, value, explanation) in zip(st.columns(per_row), row, strict=True):
            column.metric(label, brl(value), help=explanation, border=True)
    if funds and result["income_yield"] is not None:
        share = percent(result["income_yield"])
        st.markdown(f"A renda dos FIIs equivale a **{share}** do valor atual deles no período inteiro.")
    st.altair_chart(income_chart(income_table(result["by_month"])), width="stretch")

    if funds:
        st.subheader("Por fundo")
        st.dataframe(funds_view(funds, result["months"]), hide_index=True, width="stretch")
    if stocks:
        show_stocks(stocks)
    st.subheader("Por ano")
    st.dataframe(
        years_view(result["by_year"], bool(funds), bool(stocks)),
        hide_index=True,
        width="stretch",
    )
    note = "O primeiro e o último ano podem estar incompletos. Impostos não são descontados."
    if funds:
        note += (
            " A renda dos FIIs é calculada com o que cada fundo informa à CVM por mês, e não com o "
            "extrato: um mês sem renda pode ser um pagamento que o fundo não informou. Fonte: CVM, "
            "dados abertos, licença ODbL."
        )
    st.caption(note)


header("Renda", "Quanto os FIIs e as ações da carteira pagaram?")
if needs_portfolio():
    dividends_format()
    result = on_demand("income", "Calcular renda", {"months": income_period()})
    if result:
        show(result)
