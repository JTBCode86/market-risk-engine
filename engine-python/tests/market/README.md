# Mercado congelado

Dados públicos até 23/12/2026, usados pelos testes para calcular sempre com o mesmo mercado e sem internet. Não são usados pelo sistema.

É um recorte: só as linhas, as colunas e o período que os testes precisam. Os valores estão como a fonte os publicou.

| Arquivo | Conteúdo | Fonte |
|---|---|---|
| `treasury.csv.gz` | Taxas e preços dos títulos públicos, cerca de 2 anos | [Tesouro Transparente](https://www.tesourotransparente.gov.br/ckan/dataset/taxas-dos-titulos-ofertados-pelo-tesouro-direto) |
| `selic.json.gz` | Selic diária desde julho de 2000 | [Banco Central, série 11](https://dadosabertos.bcb.gov.br/dataset/11-taxa-de-juros---selic) |
| `focus.json` | Projeção do IPCA de dezembro de 2026 | [Banco Central, Focus](https://dadosabertos.bcb.gov.br/dataset/expectativas-mercado) |
| `debentures_AAAAMM.zip` | Posições dos fundos em uma debênture | [CVM, carteira dos fundos](https://dados.cvm.gov.br/dataset/fi-doc-cda) |
| `funds.zip` | Fundos que copiam o Ibovespa | [CVM, cadastro](https://dados.cvm.gov.br/dataset/fi-cad) |
| `quotes_AAAAMM.zip` | Cotas diárias desses fundos | [CVM, informe diário](https://dados.cvm.gov.br/dataset/fi-doc-inf_diario) |
| `fund_income_AAAA.zip` | Informes mensais de dois FIIs | [CVM, informe mensal dos FIIs](https://dados.cvm.gov.br/dataset/fii-doc-inf_mensal) |

## Licença

Os arquivos de dados desta pasta **não** seguem a licença MIT do projeto. As fontes os publicam com a [Open Database License (ODbL) 1.0](https://opendatacommons.org/licenses/odbl/1-0/), e este recorte continua com ela. Quem o redistribuir precisa citar as fontes e manter a mesma licença.

## O que é fictício

- **IPCA:** inflação constante de 0,5% ao mês, gerada em `frozen_market.py`. A licença dos dados do IBGE não foi confirmada, e por isso eles não foram copiados.
- **Preços de ações e FIIs:** gerados por sorteio fixo.
- **Contrato da debênture:** o código existe, mas a taxa, o prazo e os juros usados no teste são inventados.

## Refazer o recorte

```
cd engine-python
python scripts/freeze_market.py PASTA
```

O script baixa cerca de 190 MB para `PASTA`, com pausas entre os arquivos. Para usar outro dia, troque `AS_OF` em `tests/frozen_market.py`, apague os arquivos de dados desta pasta e rode o script. A CVM republica os meses recentes, então refazer o mesmo dia pode mudar alguns valores.
