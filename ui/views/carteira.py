from pathlib import Path

import streamlit as st

from charts import value_bars
from formatting import number
from portfolio import class_table, positions_table

EXAMPLE = Path(__file__).parents[1] / "carteira_demo.csv"


def welcome() -> None:
    st.info("Envie a sua carteira em CSV pelo painel lateral.")
    st.markdown(
        "O arquivo usa vírgula entre as colunas e ponto nos decimais. São obrigatórias "
        "`asset_type`, `ticker`, `quantity` (negativa se vendida) e `price`; renda fixa, crédito "
        "e opções pedem mais algumas, explicadas no README. O jeito mais fácil é partir do exemplo, "
        "que usa ativos fictícios:"
    )
    st.download_button(
        "Baixar carteira de exemplo", EXAMPLE.read_bytes(), "carteira_demo.csv", "text/csv"
    )


def show(summary: dict) -> None:
    items = summary["items"]
    sold = sum(item["market_value"] for item in items if item["market_value"] < 0)
    total, bought, short = st.columns(3)
    # o R$ fica no titulo: numeros grandes seriam cortados
    total.metric("Valor de mercado (R$)", number(summary["market_value"]))
    bought.metric("Comprado (R$)", number(summary["market_value"] - sold))
    short.metric("Vendido (R$)", number(sold))
    st.subheader("Valor por classe")
    table = class_table(items)
    st.altair_chart(value_bars(table, "classe", "market_value", "valor", "Classe"), width="stretch")
    st.subheader(f"Posições ({summary['positions']})")
    narrow = {name: st.column_config.Column(width="small") for name in ("Taxa", "Spread")}
    st.dataframe(
        positions_table(items),
        hide_index=True,
        width="stretch",
        placeholder="",
        column_config=narrow,
    )


st.title("Carteira")
if "portfolio_file" in st.session_state:
    show(st.session_state["portfolio_file"]["summary"])
else:
    welcome()
