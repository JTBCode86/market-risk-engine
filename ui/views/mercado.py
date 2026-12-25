from datetime import date
from typing import NamedTuple

import streamlit as st

from calculation import header
from client import ApiError, api
from formatting import brl, number


class Info(NamedTuple):
    title: str
    what: str
    source: str


INDICATORS = {
    "selic_target": Info(
        "Selic, meta (ao ano)", "Juro básico do país, definido pelo Copom.", "Banco Central"
    ),
    "selic": Info(
        "Selic efetiva (ao ano)", "Juro praticado de fato, de um dia para o outro.", "Banco Central"
    ),
    "ipca_12m": Info("IPCA em 12 meses", "Inflação oficial ao consumidor.", "IBGE"),
    "usd": Info("Dólar (R$)", "Cotação de venda da PTAX, a taxa de referência.", "Banco Central"),
    "eur": Info("Euro (R$)", "Cotação de venda da PTAX.", "Banco Central"),
}
CURRENCIES = ("usd", "eur")
PER_ROW = 3

B3 = "https://www.b3.com.br/pt_br/market-data-e-indices"
LINKS = {
    "Bolsa": [
        ("Ibovespa", f"{B3}/indices/indices-amplos/ibovespa.htm", "O principal índice da bolsa, na B3."),
        ("Cotações", f"{B3}/servicos-de-dados/market-data/cotacoes/", "Preço das ações, na B3."),
        (
            "Taxa DI (CDI)",
            f"{B3}/indices/indices-de-segmentos-e-setoriais/serie-historica-do-di.htm",
            "Série histórica, na B3.",
        ),
    ],
    "Juros e câmbio": [
        ("Tesouro Direto", "https://www.tesourodireto.com.br/", "Preços e taxas dos títulos públicos."),
        ("Copom e Selic", "https://www.bcb.gov.br/controleinflacao/taxaselic", "Decisões sobre a Selic."),
        (
            "Câmbio",
            "https://www.bcb.gov.br/estabilidadefinanceira/historicocotacoes",
            "Outras moedas e datas, no Banco Central.",
        ),
        ("ANBIMA Data", "https://data.anbima.com.br/", "Títulos públicos, debêntures e fundos."),
    ],
    "Economia": [
        ("Focus", "https://www.bcb.gov.br/publicacoes/focus", "O que o mercado espera, toda semana."),
        ("IPCA", "https://www.ibge.gov.br/explica/inflacao.php", "A inflação explicada pelo IBGE."),
        ("CVM", "https://www.gov.br/cvm/pt-br", "Regras, fundos e companhias abertas."),
    ],
    "Notícias": [
        ("Agência Brasil", "https://agenciabrasil.ebc.com.br/economia", "Notícias de economia."),
        (
            "Agência Brasil (RSS)",
            "https://agenciabrasil.ebc.com.br/rss/economia/feed.xml",
            "Feed para o seu leitor de notícias.",
        ),
        ("InfoMoney", "https://www.infomoney.com.br/mercados/", "Notícias de mercado."),
    ],
}
ICONS = {
    "Bolsa": ":material/candlestick_chart:",
    "Juros e câmbio": ":material/currency_exchange:",
    "Economia": ":material/account_balance:",
    "Notícias": ":material/newspaper:",
}


def show_indicator(name: str, history: list[dict]) -> None:
    info = INDICATORS[name]
    values = [item["value"] for item in history]
    write = brl if name in CURRENCIES else lambda value: number(value) + "%"
    day = date.fromisoformat(history[-1]["day"])
    # o IPCA e do mes inteiro
    when = f"{day:%m/%Y}" if name == "ipca_12m" else f"{day:%d/%m/%Y}"
    with st.container(border=True, height="stretch"):
        st.metric(
            info.title,
            write(values[-1]).removeprefix("R$ "),
            f"{write(values[0])} há um ano".replace("$", r"\$"),
            delta_color="violet",
            delta_arrow="off",
            chart_data=values,
        )
        st.caption(f"**{when}**, {info.source}. {info.what}")


def show_indicators() -> None:
    try:
        market = api("GET", "market/indicators", timeout=150)
    except ApiError as e:
        st.error(f"Não foi possível buscar os indicadores agora. Os links continuam abaixo.\n\n{e}")
        st.button("Tentar de novo", icon=":material/refresh:")
        return
    found = market["indicators"]
    for start in range(0, len(found), PER_ROW):
        columns = st.columns(PER_ROW)
        for column, item in zip(columns, found[start : start + PER_ROW], strict=False):
            with column:
                show_indicator(item["name"], item["history"])
    if market["missing"]:
        names = ", ".join(INDICATORS[name].title for name in market["missing"])
        st.warning(f"Fora do ar agora: {names}.")
    st.caption(
        "As linhas mostram o último ano. Fontes: dados abertos do Banco Central, com licença ODbL, "
        "e IBGE. O Ibovespa e o CDI ficam só como links, porque os dados são da B3."
    )


def show_links(group: str) -> None:
    st.markdown(f"##### :violet[{ICONS[group]}] {group}")
    for name, url, what in LINKS[group]:
        button, description = st.columns([1, 1], vertical_alignment="center")
        button.link_button(name, url, icon=":material/open_in_new:", width="stretch")
        description.caption(what)


header("Mercado", "Como estão os juros, a inflação e o câmbio, e onde acompanhar o resto.")
show_indicators()
st.subheader("Onde acompanhar")
groups = list(LINKS)
for start in range(0, len(groups), 2):
    for column, group in zip(st.columns(2), groups[start : start + 2], strict=True):
        with column.container(border=True, height="stretch"):
            show_links(group)
st.caption("Sites externos, que abrem em outra aba. O projeto não tem ligação com eles.")
