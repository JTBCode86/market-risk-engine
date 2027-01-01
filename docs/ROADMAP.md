# Roadmap e progresso

Documento de referência para retomar o trabalho: o que cada fase entrega, o que já foi feito e onde está o código.
Atualizar os checkboxes a cada issue concluída. Issues: https://github.com/JTBCode86/market-risk-engine/issues

Legenda: `[x]` feito, `[ ]` pendente. Código: `engine-python/` (cálculo), `api-java/` (API), `ui/` (Streamlit), `infra/` (LocalStack/Terraform).

---

## Fase 0 - Fundação
**Objetivo:** base técnica para as demais fases.
**Entregáveis:** monorepo, lint/testes/CI, modelo de dados da carteira, ambiente local com containers, esqueletos Java/Python/UI.
- [x] #1 Estrutura do repo e pacote Python (engine-python/pyproject.toml, src layout)
- [x] #2 Lint, formatação e testes (ruff, pytest) - 4 testes passando
- [x] #3 CI com GitHub Actions (.github/workflows/ci.yml; jobs python e java verdes)
- [x] #4 Modelo de dados da carteira com validação (engine-python/src/market_risk_engine/portfolio.py; exemplo em tests/sample_portfolio.csv)
- [x] #5 Esqueleto Streamlit (ui/app.py; sobe em container, HTTP 200)
- [x] #6 README
- [x] #7 docker-compose (localstack, postgres, engine, api, ui sobem com `docker compose up -d --build`)
- [x] #8 Scaffold API Java (api-java/, Java 21; `mvn -B verify` verde no CI e API validada em container: health 200, carteira válida 200 e inválida 422 via engine)
- [x] #9 Serviço FastAPI + proxy Java: POST :8080/api/portfolio/validate -> engine, validado (200 e 422)
- [x] #10 Terraform para LocalStack (infra/localstack/main.tf; apply criou 2 buckets S3, 2 filas SQS e 1 secret; rodado via container hashicorp/terraform com --network container:<localstack>)
**Pronto quando:** `docker compose up` sobe o ambiente, CI verde, `/health` responde nos dois serviços e uma carteira CSV de exemplo é validada.

## Fase 1 - Ações e FIIs
**Objetivo:** primeiro VaR de ponta a ponta com ativos lineares.
**Entregáveis:** coleta de preços (CSV, demonstração ou EODHD), retornos, VaR histórico e paramétrico (95%/99%, 1 e 10 dias), covariância, VaR da carteira, endpoint de cálculo.
- [x] #11 Preços históricos (market_data.py: CSV do usuário, tickers DEMO fictícios e EODHD com chave própria; o Yahoo saiu porque seus termos proíbem coleta automatizada)
- [x] #12 Retornos e dados faltantes (returns.py: clean_prices, compute_returns log/simple)
- [x] #13 VaR histórico (var.py: historical_var; quantil das perdas, 95%/99%, raiz do tempo para 10 dias)
- [x] #14 VaR paramétrico (var.py: parametric_var; normal, média zero, desvio padrão amostral)
- [x] #15 Covariância e VaR da carteira (portfolio_var.py: covariance_matrix, portfolio_historical_var, portfolio_parametric_var; só ACAO e FII)
- [x] #16 Endpoint de cálculo e testes (var_report.py; POST /portfolio/var no engine e POST :8080/api/portfolio/var na API Java; validado em containers com preços reais e contra cálculo independente nos testes)
**Pronto quando:** carteira de ações/FIIs retorna VaR em R$ e %, validado contra cálculo independente em testes.

## Fase 2 - Renda Fixa
**Objetivo:** risco de taxa de juros.
**Entregáveis:** curvas DI/pré/IPCA, precificação por fluxo de caixa (pré, pós, IPCA), DV01 e duration, choques paralelos e não paralelos, VaR de renda fixa.
- [x] #17 Curvas pré e IPCA (curves.py: flat forward 252, sem extrapolar; treasury_curves.py: taxas do Tesouro Direto, dados abertos, com cache fora do Git; a curva pré também faz o papel da DI)
- [x] #18 Precificação por fluxo de caixa (bonds.py: títulos públicos, conferidos com preços do Tesouro Direto; deposits.py: CDB, LCI e LCA sem risco de crédito; business_days.py; index_data.py: IPCA, Selic e Focus)
- [x] #19 DV01 e duration (rate_risk.py: Macaulay, modificada e DV01 pela taxa do título; DV01 pelas curvas; taxa implícita no preço)
- [x] #20 Choques na curva e VaR (shocks.py: cenários paralelos, inclinação, achatamento e borboleta; fixed_income.py; RENDA_FIXA entra em POST /portfolio/var, com marcação a mercado, DV01, duration e cenários)
- [x] #21 Testes e validação (docs/VALIDACAO_FASE2.md; engine-python/scripts/validate_fixed_income.py)
**Pronto quando:** títulos públicos e CDB/LCI/LCA são marcados a mercado e entram no VaR da carteira.

## Fase 3 - Crédito Privado
**Objetivo:** debêntures, CRI e CRA.
**Entregáveis:** modelo de dados, spread de crédito como fator de risco, marcação a mercado (ANBIMA ou premissas configuráveis), VaR de crédito.
- [x] #22 Modelo de dados (credit.py: contrato e cronograma de debêntures, CRI e CRA; colunas nominal, coupon_months e amortization na carteira)
- [x] #23 Spread de crédito como fator (credit_spread.py: preço com spread, spread implícito, perda por 0,01 ponto e premissas por papel ou rating em CSV)
- [x] #24 Marcação a mercado (credit_marking.py: spread da carteira, dos preços de fundos na CVM ou da premissa, com a origem na resposta; cvm_data.py)
- [x] #25 VaR de crédito privado e testes (credit_var.py: DEBENTURE, CRI e CRA entram em POST /portfolio/var, com risco de juros e de spread separados e somados; sem risco de calote)
**Pronto quando:** crédito privado entra no VaR consolidado com premissas documentadas.

## Fase 4 - Opções
**Objetivo:** risco não linear.
**Entregáveis:** Black-Scholes e binomial, gregas, reavaliação completa (full revaluation), VaR Monte Carlo.
- [x] #26 Precificação (options.py: Black-Scholes, árvore binomial para exercício americano e volatilidade implícita)
- [x] #27 Gregas (greeks.py: delta, gama, vega, theta e rho por posição, com a volatilidade implícita e o juro da curva)
- [x] #28 Full revaluation (option_var.py: VaR histórico recalcula as opções em cada dia; `option_var` compara com delta histórico e delta-normal; gregas e cenários de volatilidade no `POST /portfolio/var`)
- [x] #29 VaR Monte Carlo e testes (monte_carlo.py: 50 mil cenários normais com semente fixa e a covariância do último ano; método `monte_carlo` no `POST /portfolio/var`)
**Pronto quando:** opções entram no VaR com full revaluation e comparação contra delta-normal.

## Fase 5 - Consolidação
**Objetivo:** visão de risco completa da carteira.
**Entregáveis:** VaR por classe, VaR marginal e componente, CVaR/ES, backtesting (Kupiec), stress tests.
- [x] #30 VaR por classe (class_var.py: `by_class` com o VaR de cada classe isolada e `diversification` em cada resultado do `POST /portfolio/var`)
- [x] #31 VaR marginal e componente (risk_contribution.py: `contributions` no `POST /portfolio/var`, por posição, nos métodos paramétrico e Monte Carlo)
- [x] #32 CVaR / Expected Shortfall (var.py: `cvar` e `cvar_pct` em cada resultado e `cvar` por classe no `POST /portfolio/var`, nos três métodos)
- [x] #33 Backtesting (Kupiec) (backtest.py; `POST /portfolio/backtest` no engine e `POST :8080/api/portfolio/backtest` na API Java; busca de dados separada em market_history.py)
- [x] #34 Stress tests e cenários (stress.py: cenários padrão, do usuário e piores dias do ano; `POST /portfolio/stress` no engine e `POST :8080/api/portfolio/stress` na API Java)

## Fase 6 - Refino
**Entregáveis:** relatórios PDF/Excel, cache de dados de mercado, CI/CD e deploy.
- [x] #35 Relatórios PDF e Excel (report_content.py, report_pdf.py e report_excel.py; `POST /portfolio/report/pdf` e `/excel` no engine e em `:8080/api/portfolio/report/` na API Java)
- [x] #36 Cache de dados (cache.py: um download por vez e dados guardados em uso se a fonte falhar; preload.py: o serviço baixa os dados públicos ao iniciar e quando vencem)
- [x] #37 CI/CD e deploy (cada merge na `main` publica as imagens no GitHub Container Registry, depois dos testes e de uma verificação com os três serviços juntos; `docker-compose.release.yml` roda as imagens prontas; sem servidor no ar, para manter o custo zero)

## Fase 7 - Limites e Monitoramento
**Entregáveis:** limites de VaR, alertas de consumo, dashboard.
- [x] #38 Cadastro de limites (API Java: `/api/limits`, gravado no PostgreSQL com Flyway; um limite por escopo, método, confiança e prazo)
- [x] #39 Alertas de consumo (campo `limits` na resposta de `/api/portfolio/var`: `OK`, `WARNING` ou `BREACHED`)
- [x] #40 Dashboard de monitoramento (Streamlit: consumo atual e evolução por limite; histórico gravado por nome de carteira)

## Fase 8 - Frontend (etapa final)
**Objetivo:** interface final para o usuário, consumindo a API Java. Feita em Streamlit, em `ui/`, com uma tela por assunto e um painel lateral comum para enviar a carteira e calcular.
**Entregáveis:** stack definida, upload da carteira, dashboard de VaR, gráficos, tela de limites e alertas, autenticação, testes e deploy.
- [x] #41 Definir stack (Streamlit evoluído ou React/TypeScript) e design: Streamlit
- [x] #42 Upload e visualização da carteira (valor por classe e tabela de posições)
- [x] #43 Dashboard de VaR (total, por classe, marginal, componente)
- [x] #44 Gráficos: retornos, CVaR, stress, backtesting
- [x] #45 Tela de limites e alertas
- [x] #46 Integração com a API Java. O login fica de fora: o sistema é de uso local e só abre portas no próprio computador
- [x] #47 Testes de interface e deploy: todas as telas são usadas com a API de verdade antes de cada publicação das imagens

**Melhorias depois da fase:**
- [x] Cores e navegação: tema claro e escuro, menu em grupos, carteira de exemplo com um clique e atalhos entre as telas
- [x] Página Sobre: o projeto, o problema que resolve e os cálculos, com exemplos simples
- [x] Página Mercado: principais indicadores (Selic, IPCA, dólar e euro) e links para as fontes de mercado
- [x] Relatórios no S3 simulado: gerar, listar, baixar e apagar em `/api/reports` e na tela Relatórios; primeiro uso real do LocalStack
- [x] CSV do Excel em português na carteira e nos preços (csv_table.py): ponto e vírgula, vírgula nos decimais e datas DD/MM/AAAA
- [x] Carteiras salvas com nome no PostgreSQL (`/api/portfolios`), abertas pelo painel lateral
- [x] Posições montadas e editadas na tela Carteira, com opção de desfazer e de baixar o CSV
- [x] Tela Comparar: risco de duas carteiras lado a lado e o que mudou nas posições
- [x] Relatórios gerados em segundo plano: pedidos em uma fila SQS simulada, com novas tentativas, fila de falhas e a situação de cada um na tela
- [x] Stress pelo beta: cada ação cai conforme acompanha o mercado, medido pelos fundos que copiam o Ibovespa (CVM)
- [x] README reorganizado, com GIFs de uso; telas e rotas da API em docs/REFERENCIA.md
- [x] Cobertura de testes mínima de 95% exigida no CI, no motor, na API e na interface
- [x] Custo de liquidez no cálculo (liquidity.py): colunas `bid` e `ask` na carteira, spread do Tesouro Direto e `with_liquidity` no `POST /portfolio/var`
- [x] Custo de liquidez na tela de VaR, nos relatórios em PDF e Excel e na carteira de exemplo
- [x] Logotipo no painel lateral, na aba do navegador e no README
- [x] Versão 1.0.0: CHANGELOG.md e imagens com o número da versão, a partir da tag do release
- [x] Versão 1.1.0: custo de liquidez e logotipo
- [x] Exceções agrupadas no backtesting (backtest.py): teste de Christoffersen e maior concentração em 20 pregões, na API, na tela e nos relatórios
- [x] Logotipo e nome do sistema no relatório em PDF (report_logo.py)
- [x] Patrimônio com aportes mensais (wealth.py): rendimento, maior queda e comparação com a Selic, em `POST /portfolio/wealth` e na tela Patrimônio
- [x] Renda dos FIIs pelo informe mensal da CVM (fund_income.py e income.py), com a amortização separada, em `POST /portfolio/income` e na tela Renda; somada ao patrimônio quando o preço é puro
- [x] Versão 1.2.0: patrimônio com aportes, renda dos FIIs e exceções agrupadas
- [x] Mercado congelado para os testes (tests/market e freeze_market.py): recorte do Tesouro, BCB e CVM, lido sem internet
- [x] Teste de referência (tests/reference.py e update_reference.py): o resultado completo de três carteiras guardado e comparado a cada mudança
- [x] Prova do teste de referência com erros propositais no cálculo (docs/TESTE_DE_REFERENCIA.md e prove_reference.py)
- [x] Relatório completo no motor: um arquivo com as partes escolhidas em `parts` (risco, patrimônio e renda), com gráficos no PDF (report_wealth.py, report_income.py e report_charts.py)
- [x] Relatório completo na tela Relatórios: escolha das partes, do período e do aporte (ui/period_forms.py)
- [x] Relatório completo na documentação (README, REFERENCIA.md e CHANGELOG.md)
- [x] Renda fixa no patrimônio, no motor (fixed_income_history.py): Tesouro pelo preço de mercado; CDB, LCI e LCA pela taxa contratada
- [x] Renda fixa no patrimônio, na tela e no relatório: valor inicial, substitutos e a regra usada em cada título
- [x] Renda fixa no patrimônio, na documentação e na tela Sobre
- [x] Versão 1.3.0: relatório completo, renda fixa no patrimônio e teste de referência
- [x] Conferência externa da renda fixa, no patrimônio: CDB, LCI e LCA contra a Calculadora do Cidadão, do Banco Central (tests/bcb_calculator.csv e validate_deposits.py)
- [x] Conferência externa da renda fixa, no VaR: valor de mercado do CDB contra os preços oficiais do Tesouro (tests/treasury_equivalents.py e validate_deposits.py)
- [x] Conferência externa da renda fixa, na documentação (docs/VALIDACAO_FASE2.md)
- [x] Proventos das ações por CSV, no motor (dividends.py): renda, patrimônio com preços puros e relatórios
- [x] Proventos das ações por CSV, na API e nas telas, guardados com a carteira salva (V5__saved_dividends.sql e ui/views/renda.py)
- [x] Proventos das ações por CSV, na documentação e na tela Sobre
- [x] Versão 1.4.0: proventos das ações e conferência externa da renda fixa
- [x] Versão 1.4.1: Python 3.15 nas imagens e nos testes

---

## Registro de decisões
- Python faz o cálculo (FastAPI); Java (Spring Boot) faz API e orquestração; UI em Streamlit; AWS simulada via LocalStack.
- Interface final em Streamlit, e não em React (#41): o foco do projeto são os cálculos de risco, e o painel de limites já existia. React exigiria refazê-lo e manter mais uma linguagem.
- Renda fixa no patrimônio em modelo misto: preço de mercado onde ele é público (Tesouro) e taxa contratada onde não é (CDB, LCI e LCA). Tudo pela taxa contratada esconderia as quedas do Tesouro; tudo a mercado exigiria estimar o preço do CDB sem o risco do banco.
- Proventos das ações em um arquivo próprio, com uma linha por pagamento, a data com e a do pagamento, e só o valor bruto: colunas no CSV de preços não teriam lugar para o tipo, a data com define a queda do preço e a do pagamento define o mês da renda, e a regra do imposto muda com o tempo.
- Repositório público `JTBCode86/market-risk-engine`; acompanhamento em GitHub Projects #4 e milestones por fase.
- Ambiente local: Python 3.13, Docker disponível; Java local é 8 (Spring Boot 3 exige 17+), então o build Java roda em container ou com JDK 17+ instalado.




