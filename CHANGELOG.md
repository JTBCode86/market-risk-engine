# Mudanças

As versões seguem o [versionamento semântico](https://semver.org/lang/pt-BR/).

## [1.4.1]

Versão de manutenção: troca a versão do Python, sem mudar telas nem cálculos.

### Manutenção
- O cálculo e a interface passam a rodar no Python 3.15, nas imagens e nos testes do GitHub. Antes era o 3.12. Os resultados dos cálculos não mudaram.
- A medição da cobertura dos testes em Java (JaCoCo) foi atualizada.

## [1.4.0]

A renda agora inclui as ações, e a renda fixa foi comparada com fontes oficiais.

### Proventos das ações
- Dividendos e JCP podem ser informados em um CSV, com uma linha por pagamento, no painel lateral ou no campo `dividends_csv` da API. A tela Renda explica o formato e tem um modelo para o Excel.
- A tela Renda mostra o que as ações pagaram por mês, por ano e por ação, separado dos FIIs.
- No patrimônio, com preços puros, os proventos informados são reinvestidos na própria ação. Com preços ajustados, não são somados, porque o preço já os inclui.
- O PDF e o Excel trazem a renda por ação, e a carteira salva guarda também o arquivo de proventos.
- As ações `DEMO` têm proventos fictícios. Por isso, a renda da carteira de exemplo aumenta.
- As carteiras já salvas continuam abrindo como antes. O banco recebe o campo novo sozinho, na primeira vez que a versão nova sobe.

### Conferência da renda fixa
- O rendimento de CDB, LCI e LCA foi comparado com a Calculadora do Cidadão, do Banco Central. Nos casos a partir de 2020, a diferença é menor que R$ 0,01 para cada R$ 10.000 aplicados.
- O valor de mercado de CDB, LCI e LCA prefixados e de IPCA + taxa foi comparado com os preços oficiais de títulos do Tesouro que pagam o mesmo.
- As duas comparações rodam a cada mudança no código, e `validate_deposits.py` mostra todos os casos. Os resultados estão em [Validação da renda fixa](docs/VALIDACAO_FASE2.md).

### Correções
- A documentação dizia que o CDI fica cerca de 0,1 ponto ao ano abaixo da Selic. Nos últimos dez anos, a diferença foi de cerca de 0,002 ponto. Os cálculos não mudaram.

### Limites conhecidos
- Os proventos das ações são os que a pessoa informa, antes do imposto. O sistema não confere se o pagamento existiu nem se falta algum.
- No VaR, CDB em % do CDI e CDI + taxa continuam sem conferência externa, e o risco do banco fica de fora.

## [1.3.0]

O patrimônio agora inclui a renda fixa, e o relatório reúne tudo em um arquivo só.

### Relatório completo
- O PDF e o Excel podem trazer, em um arquivo só, o risco, o patrimônio com aportes e a renda dos FIIs. As partes, os períodos e o aporte são escolhidos na tela Relatórios ou no campo `parts` da API; sem ele, o relatório traz só o risco, como antes.
- Gráficos da evolução do patrimônio e da renda mensal no PDF, e a evolução dia a dia no Excel.
- Uma parte que não pode ser calculada deixa o motivo no lugar dela, e as outras saem.

### Renda fixa no patrimônio
- O patrimônio agora inclui títulos públicos, CDB, LCI e LCA, e aceita carteiras só com renda fixa. Quem já usava a tela vai ver valores diferentes, porque esses títulos ficavam de fora.
- Títulos públicos usam o preço de venda do Tesouro Direto em cada dia, com os juros semestrais reinvestidos. CDB, LCI e LCA rendem a taxa contratada.
- A tela, o PDF e o Excel dizem qual regra valeu para cada título. Na API, são os campos `at_market` e `contracted`.
- Os valores grandes da tela Patrimônio não aparecem mais cortados.
- Um título público novo demais para o período aceita outro como substituto, como `LTN2032=LTN2031`.

### Teste de referência
- O resultado completo de três carteiras fica guardado e é comparado a cada mudança no código, com dois anos de dados públicos congelados. 61 erros colocados de propósito no cálculo foram percebidos pelos testes.

### Tela Sobre
- Explica o patrimônio com renda fixa e os relatórios, e cita as fontes da renda dos FIIs.

### Limites conhecidos
- No patrimônio, CDB, LCI e LCA aparecem sem quedas e sem o risco do banco. A taxa de hoje vale para o período todo, e a Selic faz o papel do CDI.
- Crédito privado e opções continuam fora do patrimônio, e impostos não são descontados.
- A lista de relatórios guardados mostra a carteira e o formato, mas não as partes de cada arquivo.
- Os alertas de limite ainda não aparecem nos relatórios.

## [1.2.0]

O sistema agora também olha para trás: quanto a carteira teria rendido e quanto os FIIs pagaram.

### Patrimônio
- Tela nova e `POST /api/portfolio/wealth`: a carteira de hoje no passado, com valor inicial e aportes mensais, contra o mesmo dinheiro na Selic.
- Rendimento e maior queda sem o efeito dos aportes.
- Substituto para um ativo novo demais, com aviso de até quando ele foi usado.
- Nos preços enviados em CSV, a pessoa informa se já são ajustados por proventos.

### Renda dos FIIs
- Tela nova e `POST /api/portfolio/income`: quanto os FIIs pagaram por mês, por ano e por fundo, pelo informe mensal da CVM.
- A amortização fica separada da renda, e os meses com valores sem sentido ficam fora da soma e são listados.
- Com preços puros, a renda e a amortização também entram no patrimônio.

### Backtesting e relatórios
- Teste de Christoffersen, que diz se as exceções vêm em dias seguidos, e o trecho de 20 pregões com mais exceções.
- Relatório em PDF com o logotipo e o nome do sistema no topo.

### Limites conhecidos
- O patrimônio só usa ações e FIIs comprados, e não desconta custos nem impostos.
- Os proventos das ações não aparecem na renda, por falta de uma fonte aberta.
- A renda depende do que cada fundo informa à CVM. Um pagamento acima de 10% em um mês é descartado.
- As telas Patrimônio e Renda ainda não aparecem nos relatórios em PDF e Excel.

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

[1.3.0]: https://github.com/JTBCode86/market-risk-engine/releases/tag/v1.3.0
[1.2.0]: https://github.com/JTBCode86/market-risk-engine/releases/tag/v1.2.0
[1.1.0]: https://github.com/JTBCode86/market-risk-engine/releases/tag/v1.1.0
[1.0.0]: https://github.com/JTBCode86/market-risk-engine/releases/tag/v1.0.0
