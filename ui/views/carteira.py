import streamlit as st

from calculation import EXAMPLE, excel_example, header, needs_portfolio
from charts import value_bars
from editor import show_actions, show_editor, start
from formatting import number
from portfolio import class_table, positions_table
from saved import show_message, show_storage


def file_format() -> None:
    st.subheader("Como montar o arquivo")
    st.markdown(
        "Use o Excel e salve como CSV, ou qualquer editor de texto. São obrigatórias "
        "`asset_type`, `ticker`, `quantity` (negativa se vendida) e `price`; renda fixa, crédito "
        "e opções pedem mais algumas, explicadas no README. O jeito mais fácil é baixar o exemplo e "
        "trocar as posições pelas suas:"
    )
    with st.container(horizontal=True):
        st.download_button(
            "Exemplo para o Excel em português",
            excel_example(),
            "carteira_demo_excel.csv",
            "text/csv",
            icon=":material/table_view:",
        )
        st.download_button(
            "Exemplo com vírgulas",
            EXAMPLE.read_bytes(),
            "carteira_demo.csv",
            "text/csv",
            icon=":material/description:",
        )
    st.caption(
        "Os dois formatos são aceitos: `;` com vírgula nos decimais e datas DD/MM/AAAA (Excel em "
        "português), ou `,` com ponto nos decimais e datas AAAA-MM-DD. No formato do Excel, "
        "escreva 1234 ou 1.234,00, e não 1.234, que pode ser lido de dois jeitos."
    )


def show(summary: dict) -> None:
    items = summary["items"]
    sold = sum(item["market_value"] for item in items if item["market_value"] < 0)
    total, bought, short = st.columns(3)
    # o R$ fica no titulo: numeros grandes seriam cortados
    total.metric("Valor de mercado (R$)", number(summary["market_value"]), border=True)
    bought.metric("Comprado (R$)", number(summary["market_value"] - sold), border=True)
    short.metric("Vendido (R$)", number(sold), border=True)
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


header("Carteira", "O que você tem e quanto vale cada parte.")
show_message()
if "editing" in st.session_state:
    show_editor()
elif portfolio := needs_portfolio():
    show_storage(portfolio)
    show_actions(portfolio["summary"]["items"])
    show(portfolio["summary"])
else:
    st.button("Montar carteira na tela", icon=":material/edit:", on_click=start, args=([],))
    file_format()
