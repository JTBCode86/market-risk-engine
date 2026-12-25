# Validação da Fase 2 - Renda Fixa

Comparação com os preços oficiais do Tesouro Direto entre 24/12/2025 e 24/12/2026. Fonte: Tesouro Transparente, licença ODbL.

Para repetir (em `engine-python/`, com as curvas já no cache):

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

## Variação dos preços pelas curvas da B3

É o que alimenta o VaR. Títulos com vencimento a partir de 2028:

| Janela | Correlação com o preço oficial |
|---|---|
| 1 dia | 0,64 a 0,81 |
| 10 dias | 0,92 a 0,98 |

Em 10 dias, o desvio padrão fica a até 5% do oficial. Em 1 dia, a correlação é menor, o que é compatível com a diferença de horário: o preço do Tesouro é o da manhã, e a curva é a do fechamento.

## Limites conhecidos

- **NTN-B longa:** a partir de 2045, a perda diária de 95% pelas curvas é de 28% a 39% menor que a do preço oficial (1,67% contra 2,75% na Principal 2050). O preço oficial tem um vaivém diário que a curva não mostra. Em 10 dias, a perda pelas curvas é maior que a oficial. O VaR de 1 dia desses títulos pode estar subestimado.
- **Outubro de 2026 pesa no VaR:** em 26/10/2026, a taxa oficial da LTN 2029 subiu de 12,89% para 15,52%. É um movimento real, e um único dia assim basta para o VaR paramétrico passar bem do histórico de 95%.
- **LFT:** o VaR é zero, porque as curvas não trazem o ágio ou deságio.
- **CDB, LCI e LCA:** sem risco de crédito do banco, sem impostos e sem preço oficial para comparar. Foram conferidos só com contas manuais nos testes.
- **Prefixado além da última LTN:** usa DI mais o spread pré-DI daquele prazo.
- **Curvas antigas:** em 2018 e 2020, a curva pré da B3 se afasta até 1,3 ponto percentual das taxas do Tesouro.
