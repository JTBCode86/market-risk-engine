"""Entrada da interface: painel lateral, comum a todas as telas, menu e atalhos entre elas.

O que fica na sessao esta em `calculation.py`, `saved.py` e `editor.py`. As telas de stress, backtesting e comparacao guardam
tambem `stress`, `backtest`, `wealth`, `income` e `comparison`.
"""

from pathlib import Path

import streamlit as st

from calculation import calculate, use_example
from client import ApiError, api
from formatting import brl
from saved import choose_saved, close, drop_opened, opened_id

IMAGES = Path(__file__).with_name("images")
LOGO = IMAGES / "logo.svg"


def read_text(uploaded) -> str | None:
    if uploaded is None:
        return None
    content = uploaded.getvalue()
    try:
        # utf-8-sig: o Excel grava uma marca invisivel no inicio do arquivo
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        # o "CSV (separado por virgulas)" do Excel em portugues
        return content.decode("cp1252")


def sidebar() -> None:
    choose_saved()
    portfolio_file = st.file_uploader(
        "Carteira (CSV)",
        type="csv",
        key=f"upload_{st.session_state.get('upload', 0)}",
        on_change=drop_opened,
    )
    prices_file = st.file_uploader(
        "Preços de ações e FIIs (CSV, opcional)",
        type="csv",
        key=f"prices_{st.session_state.get('prices_upload', 0)}",
        help="Coluna date e uma por ticker, com ao menos 101 dias do último ano. "
        "Os tickers DEMO não precisam.",
    )
    dividends_file = st.file_uploader(
        "Proventos das ações (CSV, opcional)",
        type="csv",
        key=f"dividends_{st.session_state.get('dividends_upload', 0)}",
        help="Uma linha por pagamento, com o valor por ação. O formato e um modelo estão na tela "
        "Renda. Os FIIs não precisam: a renda deles vem da CVM.",
    )
    name = st.text_input(
        "Nome da carteira",
        max_chars=60,
        key="name",
        help="Serve para salvar a carteira e para gravar o consumo dos limites. Sem nome, nada é "
        "gravado.",
    ).strip()
    opened = st.session_state.get("opened")
    try:
        payload = dict(opened["payload"]) if opened else {"csv": read_text(portfolio_file)}
        original = None
        if "edited" in st.session_state:
            original = payload["csv"]
            payload["csv"] = st.session_state["edited"]
        if prices_file is not None:
            payload["prices_csv"] = read_text(prices_file)
        if dividends_file is not None:
            payload["dividends_csv"] = read_text(dividends_file)
    except UnicodeDecodeError:
        forget()
        st.error("Não foi possível ler o arquivo. No Excel, salve como “CSV UTF-8”.")
        return
    if payload["csv"] is None:
        forget()
        st.button("Usar carteira de exemplo", on_click=use_example, width="stretch")
        return
    current = st.session_state.get("portfolio_file")
    if current is None or current["payload"] != payload:
        forget()
        try:
            summary = api("POST", "portfolio/validate", json={"csv": payload["csv"]})
        except ApiError as e:
            st.error(f"Carteira inválida ou não conferida:\n\n{e}")
            return
        current = st.session_state["portfolio_file"] = {"payload": payload, "summary": summary}
    current["name"] = name
    # como estava antes da edicao, para a tela Comparar; vazio sem edicao ou se foi montada do zero
    current["original"] = original
    if opened:
        label = "Tirar carteira de exemplo" if opened_id() is None else "Fechar carteira"
        st.button(label, on_click=close, width="stretch")
    st.success(f"{current['summary']['positions']} posições: {brl(current['summary']['market_value'])}")
    if st.button("Calcular VaR e conferir limites", type="primary", width="stretch") and calculate():
        st.success("VaR calculado. Veja **VaR**, **Retornos** e **Limites**.")


def forget() -> None:
    """Um resultado nunca fica na tela ao lado de uma carteira que nao e a dele."""
    for key in ("portfolio_file", "report", "stress", "backtest", "wealth", "income", "comparison"):
        st.session_state.pop(key, None)


def shortcuts(pages: list, current) -> None:
    """Links para a tela anterior e a seguinte, na ordem do menu."""
    titles = [page.title for page in pages]
    position = titles.index(current.title)
    st.divider()
    with st.container(horizontal=True, horizontal_alignment="distribute"):
        if position > 0:
            before = pages[position - 1]
            st.page_link(before, label=f"Anterior: {before.title}", icon=":material/arrow_back:")
        if position + 1 < len(pages):
            after = pages[position + 1]
            st.page_link(
                after,
                label=f"Próxima: {after.title}",
                icon=":material/arrow_forward:",
                icon_position="right",
            )


st.set_page_config(page_title="Market Risk Engine", page_icon=LOGO, layout="wide")
# com o painel lateral fechado, so o simbolo
st.logo(IMAGES / "logo_name.svg", size="large", icon_image=LOGO)
menu = {
    "Início": [
        st.Page("views/sobre.py", title="Sobre", icon=":material/info:"),
        st.Page("views/mercado.py", title="Mercado", icon=":material/public:"),
        st.Page("views/carteira.py", title="Carteira", icon=":material/account_balance_wallet:"),
    ],
    "Risco": [
        st.Page("views/var.py", title="VaR", icon=":material/trending_down:"),
        st.Page("views/retornos.py", title="Retornos", icon=":material/bar_chart:"),
        st.Page("views/stress.py", title="Stress", icon=":material/bolt:"),
        st.Page("views/backtesting.py", title="Backtesting", icon=":material/fact_check:"),
        st.Page("views/patrimonio.py", title="Patrimônio", icon=":material/savings:"),
        st.Page("views/renda.py", title="Renda", icon=":material/payments:"),
        st.Page("views/comparar.py", title="Comparar", icon=":material/compare_arrows:"),
    ],
    "Controle": [
        st.Page("views/limites.py", title="Limites", icon=":material/speed:"),
        st.Page("views/relatorios.py", title="Relatórios", icon=":material/description:"),
    ],
}
page = st.navigation(menu)
with st.sidebar:
    sidebar()
page.run()
shortcuts([item for group in menu.values() for item in group], page)
