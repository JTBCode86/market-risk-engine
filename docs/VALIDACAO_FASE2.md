# Validação da Fase 2 - Renda Fixa

Comparação com os preços oficiais do Tesouro Direto entre 24/12/2025 e 24/12/2026. Fonte: Tesouro Transparente, licença ODbL.

Para repetir (em `engine-python/`):

```
python scripts/validate_fixed_income.py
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
- **CDB, LCI e LCA:** sem risco de crédito do banco, sem impostos e sem preço oficial para comparar. Foram conferidos só com contas manuais nos testes.
