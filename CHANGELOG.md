# Mudanças

As versões seguem o [versionamento semântico](https://semver.org/lang/pt-BR/).

## Próxima versão
- Tela Renda: quanto os FIIs pagaram, com a amortização separada, pelos dados da CVM (`POST /api/portfolio/income`). Com preços puros, essa renda também entra no patrimônio.
- Tela Patrimônio: quanto a carteira teria rendido com aportes mensais, a maior queda e o mesmo dinheiro na Selic (`POST /api/portfolio/wealth`).
- Backtesting: teste de Christoffersen, que diz se as exceções vêm em dias seguidos, e o trecho de 20 pregões com mais exceções.
- Relatório em PDF com o logotipo e o nome do sistema no topo.

## [1.1.0]

O VaR agora também mostra quanto custa sair das posições.

### Custo de liquidez
- Colunas opcionais `bid` e `ask` na carteira, no CSV ou na tela.
- Spread e custo de sair de cada posição, e o VaR com esse custo, na tela de VaR, nos relatórios e na API. O VaR em si e os limites não mudam.
- Nos títulos públicos, o spread vem do Tesouro Direto e não soma custo: o preço de referência já é o de venda.
- Sem cotação, o custo aparece como desconhecido, e nunca como zero.

### Aparência
- Logotipo no painel lateral, na aba do navegador e no README.

### Limites conhecidos
- O spread é o do momento informado, e costuma aumentar em uma crise.
- O tamanho da posição não entra no custo de sair.

## [1.0.0]

Primeira versão. Projeto educacional: os resultados são estimativas, e não recomendação de investimento.

### Cálculo de risco
- VaR histórico, paramétrico e Monte Carlo, a 95% e 99%, em 1 e 10 dias, com CVaR.
- VaR por classe, efeito da diversificação e contribuição de cada posição.
- Stress com cenários prontos, pelo beta de cada ação, com os piores dias do ano e com cenários próprios (pela API).
- Backtesting com o teste de Kupiec.

### Ativos
- Ações, FIIs e opções, com gregas e recálculo completo do preço.
- Títulos públicos, CDB, LCI e LCA, com duration e DV01. Os títulos públicos foram conferidos com os preços oficiais do Tesouro Direto.
- Debêntures, CRI e CRA, com o risco de juros separado do risco de spread.

### Uso
- Carteira enviada em CSV, inclusive o do Excel em português, ou montada na tela.
- Carteiras salvas, comparação entre duas carteiras e limites de VaR com alerta e histórico.
- Relatórios em PDF e Excel, gerados em segundo plano.
- Dados públicos do Tesouro, Banco Central, IBGE e CVM, guardados para o cálculo continuar se uma fonte sair do ar.

### Limites conhecidos
- Não há login: o sistema é para uso no próprio computador.
- O calote do emissor e a falta de liquidez não entram no cálculo.
- Preços reais de ações e FIIs dependem de um CSV seu ou da sua chave gratuita da EODHD.

[1.1.0]: https://github.com/JTBCode86/market-risk-engine/releases/tag/v1.1.0
[1.0.0]: https://github.com/JTBCode86/market-risk-engine/releases/tag/v1.0.0
