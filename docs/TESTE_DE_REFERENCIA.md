# Teste de referência

Os testes comuns conferem cada fórmula com um caso pequeno. O teste de referência confere o conjunto: guarda o resultado completo de três carteiras e falha se qualquer número mudar.

## Como funciona

```mermaid
flowchart LR
    M[Mercado congelado<br/>em 23/12/2026] --> C[Cálculo]
    P[Três carteiras] --> C
    C --> R{Igual ao<br/>guardado?}
    R -- sim --> V[Teste passa]
    R -- não --> D[Mostra o valor antigo e o novo]
    D -- não era esperado --> E[Corrigir o código]
    D -- era esperado --> A[Atualizar e explicar no PR]
```

- **Mercado:** dados públicos do Tesouro, do Banco Central e da CVM, sempre os mesmos e lidos sem internet. As fontes, a licença e o que é fictício estão na [nota da pasta](../engine-python/tests/market/README.md).
- **Resultado:** VaR, backtesting, stress, patrimônio e renda, com cerca de 19 mil valores, em `engine-python/tests/expected`.
- **Tolerância:** 1 parte em 100 milhões. Entre Windows e Linux, a maior diferença de arredondamento medida foi quase 40 vezes menor.

| Carteira | O que cobre |
|---|---|
| `demo` | a carteira de exemplo: ações, FII, LTN, NTN-B, CDB em CDI, CRI e opções europeias, com preços DEMO |
| `public` | uma debênture com o preço da CVM, dois FIIs reais, um deles com divisão de cotas, e o índice de mercado |
| `variety` | o que falta nas outras: LFT, NTN-F, NTN-B Principal, CDB prefixado, CDI+ e IPCA, crédito pago em parcelas, FII com amortização, put americana, opção vendida, posição repetida, ação nova com substituto e proventos das ações com preços puros |

## Quando o teste falha

A mensagem mostra quantos valores mudaram, os números principais e as primeiras diferenças:

```
demo (a carteira de exemplo, com precos DEMO): valores diferentes: 224 (var 224)
Numeros principais:
  VaR Monte Carlo, 99%, 1 dia: 1481.650553 -> 1481.660391
```

Se a mudança não era esperada, é um erro a corrigir. Se era, atualize a referência em `engine-python`:

```
python scripts/update_reference.py
```

O comando mostra o mesmo resumo e grava o resultado novo. Os arquivos de `tests/expected` vão no mesmo PR, com o motivo da mudança.

## Prova com erros propositais

Um teste que nunca falha não prova nada. Por isso, 66 erros plausíveis foram colocados no cálculo, um por vez, em uma cópia do código. Exemplos: esquecer a raiz do tempo no prazo de 10 dias, trocar o sinal do DV01 e ignorar a divisão de cotas de um FII.

| Rodada | Erros | Percebidos pela referência |
|---|---|---|
| Duas carteiras | 42 | 34 |
| Depois de criar a `variety` para cobrir os 8 que faltavam | os mesmos 42 | 42 |
| Erros novos, sem mudar as carteiras | 14 | 9 |

A terceira rodada é a medida mais honesta, porque a `variety` foi feita sabendo quais erros tinham escapado. Os 5 que ela deixou passar:

- **Buraco de 3 dias nos preços:** entrou na `variety`, e agora a referência percebe.
- **Prêmio da curva pré depois da última LTN e versão antiga de um informe de FII:** com as curvas do Tesouro, esse prêmio é sempre zero, e o recorte não tem informes corrigidos. Os testes comuns percebem os dois.
- **Janela da concentração de exceções e VaR negativo no backtesting:** nenhum teste percebia. O cálculo estava certo, e ganhou os dois testes que faltavam.

Quando a renda fixa entrou no patrimônio, foram criados mais 5 erros, como esquecer os juros semestrais e calcular 110% do CDI como 100%. A referência percebeu todos. Com os proventos das ações, vieram outros 5, como somar o provento a um preço que já o inclui, e ela também percebeu todos.

Resultado final:

| Área | Erros | Percebidos pela referência | Só por um teste comum |
|---|---|---|---|
| VaR | 11 | 11 | 0 |
| Juros | 12 | 11 | 1 |
| Crédito | 6 | 6 | 0 |
| Opções | 6 | 6 | 0 |
| Backtesting | 4 | 2 | 2 |
| Stress | 3 | 3 | 0 |
| Liquidez | 2 | 2 | 0 |
| Patrimônio | 14 | 14 | 0 |
| Renda | 8 | 7 | 1 |
| **Total** | **66** | **62** | **4** |

Para repetir, em `engine-python`:

```
python scripts/prove_reference.py
```

Leva cerca de 5 minutos, mostra o que cada erro mudou e não roda no CI. A lista fica em `tests/mistakes.py`, e um teste rápido confere se cada erro ainda se aplica ao código atual.

## Limites

- **Não prova que o número está certo:** mostra só que ele mudou. A conferência com preços oficiais está em [Validação da renda fixa](VALIDACAO_FASE2.md).
- **Só vê o que as carteiras usam:** um tipo de ativo ou caminho novo precisa entrar em uma delas.
- **Os erros foram escolhidos à mão:** perceber todos não garante perceber qualquer erro.
- **Não cobre a API Java, a interface nem os relatórios:** eles têm os próprios testes.
- **Sorteios:** uma versão nova do numpy pode mudar os números do Monte Carlo e dos preços fictícios, e exigir uma atualização.
