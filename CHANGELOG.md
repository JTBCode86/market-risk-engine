# Mudanças

As versões seguem o [versionamento semântico](https://semver.org/lang/pt-BR/).

## Próxima versão
- Custo de liquidez: colunas `bid` e `ask` na carteira e VaR com o custo de sair, na API, na tela de VaR e nos relatórios.
- Logotipo no painel lateral, na aba do navegador e no README.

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

[1.0.0]: https://github.com/JTBCode86/market-risk-engine/releases/tag/v1.0.0
