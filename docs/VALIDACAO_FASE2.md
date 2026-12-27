# Validação da Fase 2 - Renda Fixa

Comparação com fontes de fora do projeto:

| O que foi comparado | Fonte | Script |
|---|---|---|
| Preço e variação dos títulos públicos | preços oficiais do Tesouro Direto, de 24/12/2025 a 24/12/2026 | `validate_fixed_income.py` |
| Rendimento de CDB, LCI e LCA, usado no patrimônio | Calculadora do Cidadão, do Banco Central | `validate_deposits.py` |
| Valor de mercado de CDB, LCI e LCA, usado no VaR | preços oficiais do Tesouro Direto, de 24/12/2025 a 23/12/2026 | `validate_deposits.py` |

Os preços vêm do Tesouro Transparente, com licença ODbL. Para repetir (em `engine-python/`):

```
python scripts/validate_fixed_income.py
python scripts/validate_deposits.py
```

## Preço a partir da taxa oficial

7.699 preços, com liquidação no dia e taxa de venda.

| Título | Diferença mediana | Diferença máxima |
|---|---|---|
| LTN | 0,0007% | 0,002% |
| NTN-F | 0,0005% | 0,001% |
| LFT | 0,004% | 0,024% |
| NTN-B e NTN-B Principal | 0,022% | 0,23% |

Na NTN-B, a diferença vem do IPCA do mês: o preço oficial usava a projeção da época, e o cálculo usa o índice já publicado. Na LFT, vem da taxa oficial com 2 casas.

## Variação dos preços pelas curvas

É o que alimenta o VaR. As curvas são montadas com as taxas do próprio Tesouro, então esta comparação mede só o erro de montar a curva, e não é uma validação independente.

Nos títulos com vencimento a partir de 2028, a correlação de 1 dia com o preço oficial é de 0,99 ou mais, e a perda diária de 95% fica a até 0,04 ponto da oficial.

## Rendimento de CDB, LCI e LCA

Em 27/12/2026, 11 correções foram feitas à mão na [Calculadora do Cidadão](https://www3.bcb.gov.br/CALCIDADAO/publico/exibirFormCorrecaoValores.do?method=exibirFormCorrecaoValores&aba=5). A tabela mostra quanto o sistema fica acima dela, para cada R$ 10.000 aplicados.

| Índice | Período | Banco Central | Diferença |
|---|---|---|---|
| Selic | 23/12/2016 a 23/12/2026 | R$ 24.432,27 | menos de R$ 0,01 |
| 100% do CDI | 23/12/2016 a 23/12/2026 | R$ 24.427,39 | R$ 4,88 |
| 110% do CDI | 23/12/2016 a 23/12/2026 | R$ 26.708,89 | R$ 5,87 |
| 90% do CDI | 23/12/2016 a 24/12/2018 | R$ 11.535,16 | R$ 2,07 |
| 120% do CDI | 05/08/2020 a 17/03/2021 | R$ 10.138,19 | menos de R$ 0,01 |
| 100% do CDI | 02/01/2025 a 02/01/2026 | R$ 11.432,42 | menos de R$ 0,01 |
| 110% do CDI | 02/01/2025 a 02/01/2026 | R$ 11.586,45 | menos de R$ 0,01 |
| 110% do CDI | 01/10/2026 a 03/11/2026 | R$ 10.117,98 | menos de R$ 0,01 |
| IPCA | 12/2016 a 11/2026 | R$ 16.243,69 | R$ 0,05 |
| IPCA | 01/2025 a 12/2025 | R$ 10.426,44 | menos de R$ 0,01 |
| IPCA, com deflação | 07/2022 a 09/2022 | R$ 9.867,55 | menos de R$ 0,01 |

As diferenças no CDI vêm de usar a Selic no lugar dele. Elas aparecem só nos períodos que começam em 2016, e em dez anos somam cerca de 0,002 ponto ao ano. No IPCA, a calculadora multiplica as taxas mensais, que têm 2 casas, e o sistema usa o número-índice.

Os casos de Selic e CDI também rodam a cada mudança no código, sem internet.

## Valor de mercado de CDB, LCI e LCA

Não há preço aberto de CDB. Por isso, a comparação usa CDBs que pagam o mesmo que um título público sem cupom e que, sem o risco do banco, devem valer o preço oficial dele: a LTN, no prefixado, e a NTN-B Principal, no IPCA + taxa.

| Vencimento do CDB | Diferença mediana | Diferença máxima | Diferença na perda diária de 95% |
|---|---|---|---|
| O mesmo de um título que está na curva | até 0,001% | 0,002% | até 0,01 ponto |
| Entre dois títulos, prefixado | 0,12% a 0,23% | 0,59% | até 0,04 ponto |
| Entre dois títulos, IPCA + taxa | 0,19% a 0,53% | 1,98% | até 0,14 ponto |

- **No mesmo vencimento**, a comparação só confere a conta, porque a curva é montada com o próprio título.
- **Entre dois títulos** é o caso comum. Para medi-lo, o título é retirado da curva antes da conta. A maior diferença, na NTN-B Principal 2040, mostra o erro de estimar os juros entre vencimentos distantes.

O teste automático repete a comparação em um dia a cada dez. O script usa o ano inteiro.

## Troca da fonte das curvas

Até 25/12/2026, as curvas vinham de um arquivo da B3. A fonte foi trocada porque a página da B3 proíbe a coleta automatizada. Efeito com os dados de 23/12/2026:

| Medida | Efeito da troca |
|---|---|
| Curva prefixada | 0,1 a 0,3 ponto acima do DI, de 1 a 10 anos |
| Curva IPCA | 0,1 a 0,3 ponto acima de 2 anos em diante; 0,9 ponto no prazo de 1 ano |
| Preço de LTN, NTN-F e NTN-B até 2035 | queda de 0,3% a 0,8% |
| Preço da NTN-B Principal 2050 | queda de 4% |
| VaR histórico de 95% em 1 dia | -0,13 a +0,05 ponto; na NTN-B Principal 2050, de 1,6% para 2,7% do valor |

A perda da NTN-B Principal 2050 agora coincide com a do preço oficial. Com as curvas da B3, o VaR dela estava subestimado.

## Limites conhecidos

- **Sem curva DI:** papéis em CDI e prefixados privados usam a curva prefixada do Tesouro, que inclui um prêmio sobre o DI.
- **Horário:** as taxas do Tesouro são as da manhã, e os preços de ações são os de fechamento. Em carteiras mistas, a relação entre juros e ações no mesmo dia sai menos precisa.
- **Curto prazo no IPCA:** antes do primeiro título (2029, em dezembro de 2026) vale a taxa dele. Os títulos a menos de 21 dias úteis do vencimento ficam fora das curvas.
- **Outubro de 2026 pesa no VaR:** em 26/10/2026, a taxa oficial da LTN 2029 subiu de 12,89% para 15,52%. É um movimento real, e um único dia assim basta para o VaR paramétrico passar bem do histórico de 95%.
- **LFT:** o VaR é zero, porque as curvas não trazem o ágio ou deságio.
- **CDB, LCI e LCA:** sem risco de crédito do banco, sem impostos e sem preço de mercado aberto para comparar.
- **CDI + taxa e % do CDI:** a calculadora do Banco Central não soma uma taxa fixa, e nenhum título público paga como eles. A taxa fixa no patrimônio e o valor de mercado no VaR foram conferidos só com contas manuais nos testes.
