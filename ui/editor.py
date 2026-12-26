"""Montar e editar as posicoes na tela Carteira.

Na sessao: `editing` (a tabela aberta para edicao) e `edited` (o CSV ja aplicado, que vale no lugar
do arquivo enviado ou da carteira aberta ate ser desfeito ou salvo).
"""

import re

import pandas as pd
import streamlit as st

from client import ApiError, api
from formatting import CLASSES
from portfolio import COLUMNS

FIELDS = {name: label for name, label in COLUMNS.items() if name != "market_value"}
PERCENTS = ("rate", "spread")
NUMBERS = (
    "quantity", "price", "strike", "underlying_price", "nominal", "coupon_months", "bid", "ask",
    *PERCENTS,
)  # fmt: skip
CHOICES = {
    "asset_type": list(CLASSES),
    "index": ["PRE", "CDI", "CDI+", "IPCA"],
    "option_type": ["CALL", "PUT"],
    "amortization": ["BULLET", "LINEAR"],
    "exercise_style": ["AMERICAN", "EUROPEAN"],
}
HELP = {
    "quantity": "Negativa em posição vendida.",
    "maturity": "Obrigatório em renda fixa, crédito e opções.",
    "rate": "13 = 13% ao ano. No indexador CDI, 110 = 110% do CDI.",
    "index": "Para CDB, LCI, LCA e crédito privado. CDI+ é CDI mais uma taxa.",
    "spread": "Spread de mercado ao ano: 1,5 = 1,5%. Vazio usa as premissas.",
    "coupon_months": "1, 3, 6, 12 ou 0 (só no vencimento).",
    "bid": "Melhor oferta de compra: por quanto você consegue vender agora.",
    "ask": "Melhor oferta de venda: por quanto você consegue comprar agora.",
}


def to_table(items: list[dict]) -> pd.DataFrame:
    """As posicoes com todas as colunas, prontas para editar; taxas em %."""
    table = pd.DataFrame(items, columns=list(FIELDS))
    for name in FIELDS:
        if name in NUMBERS:
            table[name] = table[name].astype(float)
        elif name == "maturity":
            table[name] = pd.to_datetime(table[name])
        else:
            table[name] = table[name].astype(object)
    for name in PERCENTS:
        table[name] = (table[name] * 100).round(10)
    table["index"] = table["index"].map(lambda v: v.strip().upper(), na_action="ignore")
    return table


def to_csv(table: pd.DataFrame, excel: bool = False) -> str:
    """O CSV que a API le; com `excel`, no formato do Excel em portugues."""
    table = table.copy()
    for name in PERCENTS:
        table[name] = (table[name] / 100).round(12)
    dates = "%d/%m/%Y" if excel else "%Y-%m-%d"
    table["maturity"] = pd.to_datetime(table["maturity"]).dt.strftime(dates)
    separator, decimal = (";", ",") if excel else (",", ".")
    return table.to_csv(index=False, sep=separator, decimal=decimal, lineterminator="\n")


def excel_file(items: list[dict]) -> bytes:
    return to_csv(to_table(items), excel=True).encode("utf-8-sig")


def explain(error: str) -> str:
    """Troca a linha do CSV pela da tabela, e os nomes das colunas pelos que estao na tela."""
    error = re.sub(r"linha (\d+)", lambda m: f"linha {int(m[1]) - 1}", error)
    names = FIELDS | CLASSES
    return re.sub(r"\b[A-Za-z_]+\b", lambda m: names.get(m[0], m[0]), error)


def start(items: list[dict]) -> None:
    st.session_state["editing"] = to_table(items)


def stop() -> None:
    st.session_state.pop("editing", None)


def undo() -> None:
    st.session_state.pop("edited", None)


def show_actions(items: list[dict]) -> None:
    """Editar, baixar e, depois de editar, desfazer."""
    with st.container(horizontal=True):
        st.button("Editar posições", icon=":material/edit:", on_click=start, args=(items,))
        st.download_button(
            "Baixar CSV",
            excel_file(items),
            "carteira.csv",
            "text/csv",
            icon=":material/download:",
            on_click="ignore",
            help="No formato do Excel em português.",
        )
        if "edited" in st.session_state:
            st.button("Desfazer edição", icon=":material/undo:", on_click=undo)
    if "edited" in st.session_state:
        st.caption("Posições editadas na tela. Se não salvar, elas se perdem ao fechar a página.")


def show_editor() -> None:
    table = st.session_state["editing"]
    st.subheader("Editar posições")
    st.markdown(
        "Dê dois cliques em uma célula para mudar o valor. Escreva 4500,50, sem ponto de milhar: "
        "4.500 seria lido como 4,5. A última linha, vazia, inclui uma posição; para "
        "apagar, marque a linha à esquerda e use a lixeira. Ações e FIIs só precisam de classe, "
        "ativo, quantidade e preço."
    )
    with st.form("editor_form", border=False):
        edited = st.data_editor(
            table,
            key="editor",
            num_rows="dynamic",
            width="stretch",
            placeholder="",
            column_config=column_config(),
        )
        with st.container(horizontal=True):
            apply = st.form_submit_button("Aplicar", type="primary")
            st.form_submit_button("Cancelar", on_click=stop)
    st.caption("Aplicar não muda a carteira salva. Mudanças não aplicadas se perdem ao sair da tela.")
    if apply and apply_edit(table, edited):
        st.rerun()


def column_config() -> dict:
    config = {}
    for name, label in FIELDS.items():
        options = {"help": HELP.get(name)}
        if name in PERCENTS:
            label += " (%)"
        if name in CHOICES:
            show = CLASSES.get if name == "asset_type" else str
            column = st.column_config.SelectboxColumn
            options |= {"options": CHOICES[name], "format_func": show}
        elif name in NUMBERS:
            column = st.column_config.NumberColumn
            if name == "coupon_months":
                options["step"] = 1
        elif name == "maturity":
            column = st.column_config.DateColumn
            options["format"] = "DD/MM/YYYY"
        else:
            column = st.column_config.TextColumn
        config[name] = column(label, pinned=name in ("asset_type", "ticker"), **options)
    return config


def apply_edit(before: pd.DataFrame, after: pd.DataFrame) -> bool:
    """Passa a usar a tabela editada; com erro, ele aparece e a edicao continua aberta."""
    csv = to_csv(after)
    if csv != to_csv(before):
        try:
            api("POST", "portfolio/validate", json={"csv": csv})
        except ApiError as e:
            st.error(f"Confira as posições:\n\n{explain(str(e))}")
            return False
        st.session_state["edited"] = csv
    stop()
    return True
