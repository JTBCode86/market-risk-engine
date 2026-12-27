from typing import NamedTuple

import streamlit as st

from calculation import header, use_example


class Card(NamedTuple):
    title: str
    what: str
    example: str
    page: str


# as contas dos exemplos sao refeitas em tests/test_sobre.py
VAR = [
    Card(
        "VaR: a perda de um dia ruim",
        "É a perda que só deve ser superada em poucos dias. Com 99% de confiança, em 1 de cada "
        "100 dias.",
        "um VaR de R$ 1.159 a 99% em um dia quer dizer que, em 99 de cada 100 dias, a perda não "
        "deve passar de R$ 1.159.",
        "var",
    ),
    Card(
        "VaR histórico",
        "Aplica à carteira de hoje o que aconteceu em cada dia do último ano e olha os piores.",
        "em 100 dias, as seis maiores perdas foram R$ 500, 300, 280, 260, 240 e 220. O VaR de 95% "
        "é de cerca de R$ 220, porque só 5 dias foram piores.",
        "retornos",
    ),
    Card(
        "CVaR: quando o VaR é superado",
        "O VaR não diz de quanto é a perda nos dias piores que ele. O CVaR é a média desses dias.",
        "nos mesmos 100 dias, a média das 5 maiores perdas (R$ 500, 300, 280, 260 e 240) é R$ 316. "
        "Esse é o CVaR de 95%.",
        "retornos",
    ),
    Card(
        "VaR paramétrico",
        "Usa só o tamanho da oscilação diária e supõe que ela segue a curva normal, em forma de "
        "sino. Nessa curva, 99% dos casos ficam abaixo de 2,33 oscilações.",
        "R$ 10.000 em uma ação que oscila 1,2% ao dia: 10.000 × 1,2% × 2,33 = cerca de R$ 279.",
        "var",
    ),
    Card(
        "VaR Monte Carlo",
        "Sorteia 50 mil dias possíveis, com as oscilações do último ano e a relação entre os "
        "ativos, e recalcula a carteira em cada um.",
        "dos 50 mil resultados, só os 500 piores (1%) ficam além do VaR de 99%.",
        "var",
    ),
    Card(
        "Prazo de 10 dias",
        "A perda possível cresce com o prazo, mas não na mesma proporção: ela é multiplicada pela "
        "raiz quadrada do número de dias.",
        "um VaR de R$ 279 em 1 dia vira 279 × 3,16 = cerca de R$ 882 em 10 dias, e não R$ 2.790.",
        "var",
    ),
    Card(
        "Custo de liquidez",
        "Na bolsa há dois preços: o bid, de quem quer comprar, e o ask, de quem quer vender. Quem "
        "vende recebe o bid, e essa diferença se soma ao VaR.",
        "1.000 ações a R$ 10,00, com bid de R$ 9,90: vender agora custa R$ 100. Com um VaR de "
        "R$ 300, o VaR com liquidez é R$ 400.",
        "var",
    ),
]
SOURCES = [
    Card(
        "Diversificação e contribuição",
        "Os ativos não caem todos no mesmo dia, e por isso o risco da carteira costuma ser menor "
        "que a soma das partes. A contribuição mostra quanto cada posição pesa no total.",
        "ações com VaR de R$ 300 e FIIs com R$ 200, que oscilam sem relação entre si, somam R$ 361, "
        "e não R$ 500. As ações respondem por R$ 250 e os FIIs por R$ 111.",
        "var",
    ),
    Card(
        "Renda fixa",
        "O preço de um título é o valor de hoje do que ele vai pagar. Quando os juros sobem, esse "
        "valor cai.",
        "um título paga R$ 1.000 em 2 anos. Com juros de 10% ao ano, vale R$ 826,45; se subirem "
        "para 11%, vale R$ 811,62: perda de quase R$ 15.",
        "var",
    ),
    Card(
        "Crédito privado",
        "Debêntures, CRI e CRA pagam um juro a mais, o spread, pelo risco da empresa. Se o mercado "
        "passa a exigir um spread maior, o preço cai.",
        "um papel perde R$ 3 a cada 0,01 ponto a mais de spread. Se o spread sobe 0,20 ponto, a "
        "perda é de cerca de R$ 60.",
        "var",
    ),
    Card(
        "Opções",
        "O preço de uma opção não acompanha a ação em linha reta. Por isso, no VaR histórico e no "
        "Monte Carlo, ela é recalculada em cada cenário.",
        "uma opção de compra perde R$ 0,60 quando a ação de R$ 40 cai R$ 1. Se a ação cai R$ 4, a "
        "linha reta diria R$ 2,40, mas a perda recalculada é de R$ 1,87.",
        "var",
    ),
]
CHECKS = [
    Card(
        "Stress",
        "Mostra a perda em uma crise definida de antemão, sem dizer a chance de ela acontecer.",
        "na crise de mercado, ações caem 30% e FIIs, 15%. Com R$ 6.000 em ações e R$ 4.000 em "
        "FIIs, a perda é 1.800 + 600 = R$ 2.400.",
        "stress",
    ),
    Card(
        "Backtesting",
        "Confere se o VaR teria funcionado: conta em quantos dias a perda passou dele.",
        "em 250 dias, um VaR de 99% deve ser superado 2 ou 3 vezes. De 1 a 6 ainda é aceitável; 10 "
        "indica que ele mostra menos risco do que existe.",
        "backtesting",
    ),
    Card(
        "Patrimônio",
        "Refaz o passado com a carteira de hoje: um valor inicial, um aporte por mês e a "
        "comparação com o mesmo dinheiro na Selic.",
        "R$ 1.000 que rendem 10% viram R$ 1.100. Se no caminho a carteira foi de R$ 1.200 para "
        "R$ 900, a maior queda foi de 25%.",
        "patrimonio",
    ),
    Card(
        "Patrimônio com renda fixa",
        "Os títulos públicos entram pelo preço do Tesouro Direto em cada dia, e por isso podem "
        "cair no caminho. CDB, LCI e LCA não têm preço de mercado aberto e rendem a taxa "
        "contratada.",
        "um Tesouro Prefixado comprado por R$ 600 que hoje vale R$ 570 aparece com queda de 5%, "
        "mesmo que pague o combinado no vencimento. Já R$ 10.000 em um CDB de 110% do CDI, com o "
        "CDI a 10% no ano, viram cerca de R$ 11.105.",
        "patrimonio",
    ),
    Card(
        "Renda",
        "Soma o que os FIIs e as ações da carteira pagaram por mês. A amortização dos FIIs fica "
        "separada, porque é a devolução de parte do dinheiro investido.",
        "100 cotas que pagam R$ 0,80 por mês rendem R$ 960 em um ano. Se o fundo devolve mais "
        "R$ 5 por cota, os R$ 500 não são renda.",
        "renda",
    ),
    Card(
        "Proventos das ações",
        "Dividendos e JCP vêm de um arquivo seu, com o valor por ação. Eles entram na Renda e, se "
        "os preços forem puros, também no Patrimônio, comprando mais ações.",
        "500 ações que pagam R$ 0,85 rendem R$ 425. Se por isso o preço cai de R$ 40,00 para "
        "R$ 39,15, as ações passam a valer R$ 19.575, e com os R$ 425 a soma continua em "
        "R$ 20.000.",
        "renda",
    ),
    Card(
        "Limites",
        "Você define o VaR máximo que aceita, e o sistema mostra quanto dele já está em uso.",
        "com limite de R$ 1.500 e VaR de R$ 1.200, o consumo é 80%: hora de prestar atenção. Acima "
        "de R$ 1.500, o limite estourou.",
        "limites",
    ),
    Card(
        "Relatórios",
        "Junta em um PDF ou Excel as partes que você escolher: risco, patrimônio e renda. "
        "O arquivo é gerado em segundo plano, e a tela fica livre.",
        "para guardar o mês, peça as três partes com 2 anos de patrimônio e 1 ano de renda. Se uma "
        "delas não puder ser calculada, o motivo aparece no lugar dela, e as outras saem.",
        "relatorios",
    ),
]
SCREENS = {
    "var": "VaR",
    "retornos": "Retornos",
    "stress": "Stress",
    "backtesting": "Backtesting",
    "patrimonio": "Patrimônio",
    "renda": "Renda",
    "limites": "Limites",
    "relatorios": "Relatórios",
}


def text(content: str) -> None:
    # entre dois cifroes, o Markdown do Streamlit le uma formula; o espaco fixo mantem R$ e o
    # numero na mesma linha
    st.markdown(content.replace("R$ ", "R\\$\N{NO-BREAK SPACE}"))


def cards(items: list[Card]) -> None:
    """Um quadro por calculo, dois por linha."""
    for start in range(0, len(items), 2):
        columns = st.columns(2)
        for column, card in zip(columns, items[start : start + 2], strict=False):
            with column.container(border=True, height="stretch"):
                st.markdown(f"##### {card.title}")
                text(card.what)
                text(f"**Exemplo:** {card.example}")
                st.page_link(
                    f"views/{card.page}.py",
                    label=f"Ver em {SCREENS[card.page]}",
                    icon=":material/arrow_forward:",
                )


header("Market Risk Engine", "Quanto a sua carteira pode perder, e por quê.")
text(
    "O sistema recebe uma carteira de investimentos e calcula o risco de mercado dela: a perda "
    "possível quando preços, juros e spreads mudam. Trabalha com ações, FIIs, opções, renda fixa, "
    "debêntures, CRI e CRA."
)
if "portfolio_file" not in st.session_state and st.button(
    "Experimentar com a carteira de exemplo", type="primary", icon=":material/play_arrow:"
):
    use_example()
    st.switch_page("views/carteira.py")

st.subheader("O problema que ele resolve")
text(
    "O extrato mostra quanto a carteira vale hoje, mas não quanto ela pode perder amanhã. Somar o "
    "risco de cada ativo também não resolve, porque eles não caem todos juntos. Este sistema "
    "responde:"
)
text(
    "- Quanto posso perder em um dia ruim? E em uma crise?\n"
    "- Quais posições trazem mais risco, e quais protegem a carteira?\n"
    "- O risco está dentro do que eu aceito?\n"
    "- Dá para confiar nesse cálculo?\n"
    "- Quanto a carteira teria rendido no passado, e quanto os FIIs e as ações pagaram?"
)
text(
    "É um projeto de estudo, para quem quer aprender risco de mercado vendo a conta funcionar com "
    "ativos brasileiros."
)

st.subheader("Os cálculos, com exemplos")
st.caption("Os números dos exemplos são inventados e arredondados.")
measures, sources, checks = st.tabs(["Medir a perda", "Entender o risco", "Testar e controlar"])
with measures:
    cards(VAR)
with sources:
    cards(SOURCES)
with checks:
    cards(CHECKS)

st.subheader("O que o modelo não vê")
text(
    "- **O futuro:** os cálculos de risco usam o último ano, e uma crise maior que as desse "
    "período só aparece no stress. O patrimônio mostra o passado, e não quanto a carteira vai "
    "render.\n"
    "- **O calote:** o risco de a empresa ou o banco não pagar fica de fora.\n"
    "- **A falta de comprador:** supõe que tudo pode ser vendido pelo preço de mercado.\n"
    "- **Quedas extremas:** o paramétrico e o Monte Carlo usam a curva normal, que as subestima."
)
st.warning(
    "Projeto educacional. Os resultados são estimativas e não são recomendação de investimento.",
    icon=":material/school:",
)

st.subheader("De onde vêm os dados")
text(
    "Só de fontes gratuitas: juros e preços dos títulos do [Tesouro Direto](https://www.tesourotransparente.gov.br/ckan/"
    "dataset/taxas-dos-titulos-ofertados-pelo-tesouro-direto), inflação e CDI do IBGE e do Banco "
    "Central, e, da CVM, preços de [debêntures](https://dados.cvm.gov.br/dataset/fi-doc-cda), "
    "cotas dos [fundos que copiam o Ibovespa](https://dados.cvm.gov.br/dataset/fi-doc-inf_diario), "
    "usadas no beta das ações, e a [renda dos FIIs](https://dados.cvm.gov.br/dataset/"
    "fii-doc-inf_mensal). Os dados do Tesouro e da CVM são abertos, com licença ODbL. Os preços de ações e FIIs vêm do seu "
    "arquivo ou da sua chave da EODHD; os da carteira de exemplo são fictícios. Os proventos das "
    "ações só vêm do seu arquivo, porque não há fonte aberta com eles."
)
text(
    "O código é aberto, com licença MIT: "
    "[JTBCode86/market-risk-engine](https://github.com/JTBCode86/market-risk-engine)."
)
