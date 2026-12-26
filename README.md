# market-risk-engine

Motor de risco de mercado e tesouraria: calcula VaR (e CVaR) de carteiras com Ações, FIIs, Opções, CRI, CRA, Debêntures e Renda Fixa.

## Arquitetura (monorepo)

| Pasta | Papel | Tecnologia |
|---|---|---|
| `engine-python/` | Cálculo de risco (VaR, CVaR, Monte Carlo, precificação) | Python, FastAPI, numpy/pandas/scipy |
| `api-java/` | API, ingestão/validação de carteiras, orquestração, limites | Java, Spring Boot |
| `ui/` | Interface | Streamlit |
| `infra/` | AWS simulada localmente e IaC | LocalStack, Terraform |

Ambiente local: `docker compose up` (LocalStack + PostgreSQL + serviços).

**Não há login.** O sistema é para uso no próprio computador, e por isso todas as portas só abrem nele (`127.0.0.1`). Não o exponha à rede ou à internet: quem tiver acesso pode mudar os limites, ver o histórico e gastar a sua cota da EODHD.

### Rodar sem compilar

Cada merge na `main` publica as imagens prontas no GitHub. Só é preciso ter o Docker e uma cópia do repositório:

```powershell
docker compose -f docker-compose.release.yml up -d
```

A interface fica em http://localhost:8501 e a API em http://localhost:8080, acessíveis só deste computador, porque a API não tem login. Para atualizar, rode antes o mesmo comando com `pull` no lugar de `up -d`. Para usar uma versão específica, defina `MRE_VERSION` com o hash completo do commit.

A tela **Relatórios** precisa também do LocalStack, que simula o S3 e o SQS da AWS. A imagem dele é grande (cerca de 2 GB em disco), e por isso só sobe com `--profile s3`:

```powershell
docker compose -f docker-compose.release.yml --profile s3 up -d
```

## Teste rápido

Com o ambiente no ar, calcule o VaR da carteira de exemplo no PowerShell. Não precisa de conta nem de chave:

```powershell
$corpo = @{ csv = "$(Get-Content -Raw examples/carteira_demo.csv)" } | ConvertTo-Json
Invoke-RestMethod http://localhost:8080/api/portfolio/var -Method Post -ContentType application/json -Body $corpo
```

## Interface

Abra <http://localhost:8501> e clique em **Usar carteira de exemplo**, ou envie a sua em CSV pelo painel lateral. O menu agrupa as telas por assunto, e no fim de cada uma há atalhos para a anterior e a próxima.

- **Sobre:** o que o sistema faz, o problema que resolve e cada cálculo com um exemplo simples. É a tela inicial.
- **Mercado:** Selic, IPCA, dólar e euro no último ano, e links para acompanhar bolsa, juros, economia e notícias (veja [Indicadores de mercado](#indicadores-de-mercado)).
- **Carteira:** valor por classe e a tabela de posições, com os erros do arquivo explicados linha a linha. Com um nome, a carteira pode ser salva e aberta de novo pelo painel lateral (veja [Carteiras salvas](#carteiras-salvas)). As posições também podem ser montadas do zero ou editadas na própria tela, com as taxas em %, para ver o efeito no risco; a carteira salva só muda em **Salvar alterações**. **Baixar CSV** entrega o resultado no formato do Excel em português.
- **VaR:** VaR e CVaR da carteira, comparação dos métodos, VaR por classe e contribuição de cada posição, com filtros de método, confiança e prazo.
- **Retornos:** resultado diário da carteira de hoje no último ano e a distribuição dele, com o VaR e o CVaR históricos.
- **Stress:** ganho ou perda em cada cenário e nos piores dias, no total e por classe.
- **Backtesting:** perdas de cada dia contra o VaR da véspera, exceções e teste de Kupiec.
- **Comparar:** valor, VaR, CVaR e VaR por classe da carteira aberta e de outra, salva ou como estava antes da edição, com a diferença e as posições que mudaram. O cálculo não entra no histórico dos limites.
- **Limites:** cadastro dos limites, consumo de cada um e a evolução dele (veja [Painel de monitoramento](#painel-de-monitoramento)).
- **Relatórios:** pede o relatório da carteira em PDF ou Excel, que é gerado em segundo plano, e mostra a situação de cada um; guarda, baixa e apaga (veja [Relatórios guardados no S3](#relatórios-guardados-no-s3)).

As cores seguem o tema claro ou escuro do navegador. Laranja é o que piora e azul o que melhora; verde, amarelo e vermelho indicam a situação dos limites, os avisos e as perdas além do VaR.

O CSV da carteira e o de preços podem vir em dois formatos, reconhecidos sozinhos:

| | Entre as colunas | Decimais | Datas |
|---|---|---|---|
| Excel em português | `;` | `1234,56` ou `1.234,56` | `DD/MM/AAAA` ou `AAAA-MM-DD` |
| Comum | `,` | `1234.56` | `AAAA-MM-DD` |

No formato do Excel, **`1.234` é recusado**, porque pode ser 1234 ou 1,234: escreva `1234` ou `1.234,00`. Células com `R$` ou `%` também não são aceitas; use números simples (9,5% ao ano é `0,095`). A tela **Carteira** tem um exemplo pronto em cada formato. O CSV de cenários de stress, que só a API recebe, aceita apenas o formato comum.

Para calcular ações e FIIs sem chave da EODHD, envie também o arquivo de preços, descrito a seguir.

## Preços de ações e FIIs

Cada ticker usa a primeira fonte disponível, todas gratuitas:

1. **Seu arquivo CSV**, enviado no campo `prices_csv` junto com a carteira: coluna `date` e uma coluna por ticker, com pelo menos 101 dias do último ano.
2. **Preços fictícios**, para os tickers `DEMO3`, `DEMO4`, `DEMO11` e outros com `DEMO` e até dois números. Servem para aulas e demonstrações.
3. **[EODHD](https://eodhd.com/pricing)**, com a sua própria chave: copie `.env.example` para `.env`, preencha `EODHD_API_KEY` e recrie os containers. O plano gratuito dá 20 consultas por dia, e cada ticker gasta uma por dia (duas, se o VaR for calculado antes do backtest, que pede um período maior).

**Limite de uso da EODHD:** a chave é pessoal, e os dados e resultados obtidos com ela [não podem ser mostrados a outras pessoas](https://eodhd.com/help/personal-use). Não publique o serviço com uma chave configurada. Para mostrar o projeto, use os tickers `DEMO`.

## VaR de renda fixa

O cálculo usa um ano de curvas prefixada e IPCA, montadas com as [taxas do Tesouro Direto](https://www.tesourotransparente.gov.br/ckan/dataset/taxas-dos-titulos-ofertados-pelo-tesouro-direto) (dados abertos, licença ODbL). O download é automático (veja [Cache de dados](#cache-de-dados)).

Não há curva DI aberta. Os papéis em CDI e os prefixados privados usam a curva prefixada do Tesouro como aproximação.

Na carteira, use `asset_type` = `RENDA_FIXA`:

| Título | Início do `ticker` | `price` | `rate` e `index` |
|---|---|---|---|
| Títulos públicos | `LTN`, `NTNF`, `NTNB`, `NTNBP` (principal), `LFT` | preço de mercado | não usados |
| CDB, LCI e LCA | `CDB`, `LCI`, `LCA` | valor atualizado (na curva) | `0.13` e `PRE`; `1.10` e `CDI` (110% do CDI); `0.02` e `CDI+`; `0.06` e `IPCA` |

## Crédito privado na carteira

Debêntures, CRI e CRA (`asset_type` = `DEBENTURE`, `CRI` ou `CRA`) exigem `maturity`, `rate` e `index`, nas mesmas unidades dos CDBs. `price` é o preço de mercado, com os juros já corridos. Colunas opcionais:

| Coluna | Significado | Se ficar vazia |
|---|---|---|
| `nominal` | saldo devedor atualizado por título, sem os juros do período corrente | sem valor |
| `coupon_months` | meses entre pagamentos: `1`, `3`, `6`, `12` ou `0` (só no vencimento) | `6` |
| `amortization` | `BULLET` (principal no vencimento) ou `LINEAR` (parcelas iguais) | `BULLET` |
| `rating` | rating do papel, para buscar a premissa de spread | `SEM_RATING` |
| `spread` | spread de mercado ao ano sobre a curva (`0.015` = 1,5%) | escolhido pela ordem abaixo |

O spread de cada papel vem da primeira fonte disponível:

1. a coluna `spread` da carteira;
2. nas debêntures com `nominal` e pagamentos periódicos, o preço mediano informado pelos fundos à [CVM](https://dados.cvm.gov.br/dataset/fi-doc-cda) (dados abertos, licença ODbL). É um preço de fim de mês, usado só com 5 ou mais registros de fundos e preços próximos entre si;
3. a premissa do papel ou do rating.

As premissas de spread ficam em `engine-python/src/market_risk_engine/data/credit_assumptions.csv`. **Os valores que vêm no projeto são só exemplos: revise-os antes de confiar no resultado.** Para usar o seu arquivo, informe o caminho em `MRE_CREDIT_ASSUMPTIONS`. Uma linha com `scope` = `TICKER` vale mais que a do rating.

Em `POST /portfolio/var`, cada resultado traz o total (`amount`) separado em duas partes:

- `market_amount`: ações, FIIs e juros, inclusive os juros do crédito privado;
- `spread_amount`: alta do spread de crédito, calculada com a oscilação diária das premissas.

As duas partes são somadas, e todos os spreads pioram juntos: é uma escolha conservadora. A lista `credit` mostra, por papel, o spread, a origem dele e as perdas por 0,01 ponto.

Limites: **o risco de calote do emissor não está no VaR**, e carência, resgate antecipado e amortização irregular não são tratados.

## Opções

As opções entram no `POST /portfolio/var`. Na carteira, cada uma usa `strike`, `option_type` (`CALL` ou `PUT`), `underlying`, `maturity` e, se necessário, `exercise_style`:

- `AMERICAN`: pode ser exercida até o vencimento. É o padrão das calls;
- `EUROPEAN`: só no vencimento. É o padrão das puts.

Esses padrões seguem o mais comum no mercado brasileiro, mas há exceções: confira a série na sua corretora. A volatilidade é calculada a partir do `price` da própria opção. **O preço da ação precisa ser do mesmo momento:** informe-o em `underlying_price`; sem essa coluna, vale o último fechamento. O modelo não prevê dividendos: supõe que o strike é ajustado quando a empresa paga proventos.

No VaR, o tratamento muda com o método:

- **histórico:** o preço da opção é recalculado em cada dia do último ano (reavaliação completa);
- **paramétrico:** o preço muda em linha reta, por delta e rho (delta-normal);
- **Monte Carlo:** o preço é recalculado em 50 mil cenários simulados (veja abaixo).

A lista `option_var` compara os três com um VaR histórico só com delta e rho. A diferença entre `full_revaluation` e `delta_historical` é o efeito da curvatura das opções; entre `monte_carlo` e `delta_normal`, também. Nos cenários, `vol_up` e `vol_down` mudam a volatilidade de cada opção em 25% do valor dela.

Limites: **a volatilidade e o prazo ficam constantes no VaR**, então o risco de volatilidade aparece só nos cenários. O VaR de 10 dias aplica de uma vez a oscilação de 1 dia multiplicada por raiz de 10. Se o preço de uma put americana é só o ganho de exercer na hora, ela é tratada como já exercida, e `implied_vol` fica vazia.

As gregas valem para a posição inteira e mostram o ganho (+) ou a perda (-) em R$, exceto a gama:

- **delta:** o ativo sobe R$ 1;
- **gama:** quanto a delta muda quando o ativo sobe R$ 1;
- **vega:** a volatilidade sobe 1 ponto percentual;
- **theta:** passa 1 dia útil;
- **rho:** o juro anual sobe 1 ponto percentual.

## VaR Monte Carlo

O método `monte_carlo` do `POST /portfolio/var` simula 50 mil variações diárias de ações, FIIs, títulos e juros, com as volatilidades e correlações do último ano. A semente é fixa: a mesma carteira com os mesmos dados dá sempre o mesmo resultado.

- **Sem opções**, ele repete o paramétrico, a menos de um erro de amostragem de cerca de 1%.
- **Com opções**, mostra perdas que o paramétrico não vê, porque recalcula o preço delas em cada cenário.

Limite: **os retornos simulados seguem a distribuição normal**, que subestima quedas extremas. O histórico não tem esse limite, mas só conhece os dias do último ano.

## CVaR (Expected Shortfall)

O VaR diz qual perda só é superada em 5% ou 1% dos casos, mas não diz de quanto é a perda quando isso acontece. O CVaR responde: é a **perda média nesses piores casos**. Ele aparece em `cvar` e `cvar_pct` em cada item de `results`, e em `cvar` em cada item de `by_class`. A lista `daily` traz o resultado de cada dia usado no VaR histórico, sem o spread de crédito; `market_cvar` é o CVaR também sem ele.

- **Histórico:** média dos piores dias do último ano. A 99% são só 2 ou 3 dias, então o número muda bastante quando um deles sai do período.
- **Paramétrico e Monte Carlo:** supõem retornos normais e tendem a subestimar perdas extremas.

O CVaR do spread de crédito é somado ao de mercado, como no VaR.

## VaR por classe

O `POST /portfolio/var` também mostra de onde vem o risco, separado por ações, FIIs, opções, renda fixa, debêntures, CRI e CRA:

- `classes`: valor de mercado e exposição de cada classe;
- `by_class`: VaR de cada classe, como se ela fosse a carteira inteira, em todos os métodos, confianças e prazos;
- `diversification`, em cada item de `results`: soma dos VaR das classes menos o VaR da carteira. É o quanto o risco cai porque as classes não perdem todas no mesmo dia.

Cada opção fica na classe `OPCAO`, separada da ação que ela protege: a proteção aparece na diversificação. Nos métodos histórico e Monte Carlo, a diversificação pode ser negativa, porque o VaR nem sempre diminui quando se juntam posições.

## Contribuição de cada posição

A lista `contributions` do `POST /portfolio/var` mostra quais posições pesam no risco da carteira:

- `component`: parte do VaR que vem da posição, em R$. A soma de todas é o VaR da carteira. Um valor negativo indica que a posição protege a carteira;
- `share`: `component` dividido pelo VaR total;
- `marginal`: quanto o VaR muda, em R$, para cada R$ 1 a mais comprado naquela posição. Vale para mudanças pequenas.

O cálculo existe para os métodos paramétrico e Monte Carlo. No histórico, um ano tem poucos dias muito ruins para dividir o risco por posição com confiança. No Monte Carlo, a divisão é uma estimativa: em um teste com muita proteção entre as posições, o erro típico chegou a 3% do VaR.

## Backtesting

`POST /api/portfolio/backtest` recebe o mesmo corpo do VaR e mostra se o limite calculado teria funcionado. A carteira de hoje é aplicada aos dias passados: em cada dia, o VaR de 1 dia usa só os 250 dias anteriores, e a perda do dia é comparada com ele.

- `results`: quantas vezes a perda passou do VaR (`exceptions`), quantas eram esperadas (`expected`) e o teste de Kupiec.
- `kupiec.assessment`: `compatible`, `underestimates_risk` (exceções demais) ou `overestimates_risk` (exceções de menos), com 5% de significância.
- `exceptions`: o dia, a perda e o VaR de cada exceção.
- `daily` e `results[].var`: o resultado de cada dia testado e o VaR da véspera, na mesma ordem.

Limites:

- São necessários cerca de dois anos de preços. Com menos, metade dos dias vai para o cálculo do VaR e metade para o teste, com mínimo de 200 dias.
- `compatible` não prova que o VaR está certo. A 99%, em 250 dias, qualquer quantidade de 1 a 6 exceções é aceita.
- O teste só conta as exceções. Não vê o tamanho da perda nem se elas aconteceram em dias seguidos.
- O risco de spread do crédito privado e o Monte Carlo ficam de fora.

## Stress tests

`POST /api/portfolio/stress` recebe o mesmo corpo do VaR e mostra quanto a carteira ganharia ou perderia (`pnl`, negativo é perda) em situações extremas, no total e por classe. Todos os choques de um cenário acontecem juntos, e títulos, crédito e opções são recalculados.

| Cenário | Ações | FIIs | Juros prefixados e DI | Juros reais | Spread de crédito | Volatilidade |
|---|---|---|---|---|---|---|
| `market_crisis` | -30% | -15% | +2,5 p.p. | +2 p.p. | +2 p.p. | +50% |
| `rates_up` | -10% | -10% | +3 p.p. | +2 p.p. | +0,5 p.p. | +20% |
| `credit_crisis` | -10% | -10% | +1 p.p. | +1 p.p. | +4 p.p. | +25% |
| `rally` | +20% | +10% | -2,5 p.p. | -1,5 p.p. | -0,5 p.p. | -25% |

### Stress pelo beta

Nos cenários, todas as ações se movem igual. Cada cenário traz também `with_beta`, em que o choque de ações é multiplicado pelo beta de cada uma: com beta 1,5, uma queda de 30% vira 45%. O beta compara as variações diárias da ação e do mercado no último ano, com pelo menos 101 datas em comum. A lista `betas` mostra o beta, a correlação e o período de cada ação.

- **Mercado:** a mediana diária das cotas dos fundos que copiam o Ibovespa, publicadas pela [CVM](https://dados.cvm.gov.br/dataset/fi-doc-inf_diario) (dados abertos, licença ODbL). De janeiro a setembro de 2019, período em que o Banco Central ainda publicava o índice, a correlação entre os dois foi de 0,998.
- **Tickers `DEMO`:** seguem um mercado fictício, sem usar os fundos.
- **Opções:** seguem o beta da ação base. FIIs mantêm o choque próprio.
- **Índice ainda não baixado:** `beta_problem` diz o motivo, e o resto do resultado sai normalmente.
- **Limites:** o beta olha para o passado e pode mudar em uma crise. Um dia extremo pesa muito nele: em 26/10/2026, o índice dos fundos caiu 13,9%. Com correlação perto de zero, diz pouco. Em BDRs e ETFs de fora do Brasil, é pouco confiável.

### Piores dias e cenários próprios

A lista `worst_days` aplica à carteira de hoje os cinco piores dias do último ano, sem o spread de crédito.

Para acrescentar cenários, envie `scenarios_csv` no mesmo corpo, com valores em decimal (`-0.4` é uma queda de 40%). As colunas que faltarem valem zero:

```csv
name,stocks,funds,nominal_rates,real_rates,spread,volatility
minha crise,-0.4,-0.2,0.05,0.03,0.03,1
```

Limites:

- Os cenários não têm probabilidade: mostram o tamanho da perda, não a chance de ela acontecer.
- Os choques de juros são próximos das maiores variações em 21 dias úteis dos títulos do Tesouro desde 2005. Os de ações, FIIs, spread e volatilidade são hipóteses deste projeto.
- No resultado principal, todas as ações se movem igual. A curva de juros sobe o mesmo em todos os prazos. A falta de liquidez e o calote do emissor ficam de fora.

## Carteiras salvas

A API Java guarda no PostgreSQL o CSV da carteira e, se houver, o de preços, como foram enviados. Só é salvo o que você manda salvar.

| Pedido | O que faz |
|---|---|
| `GET /api/portfolios` | lista nomes e datas |
| `GET /api/portfolios/{id}` | devolve os arquivos |
| `POST /api/portfolios` | salva; corpo com `name`, `csv` e, se quiser, `prices_csv` |
| `PUT /api/portfolios/{id}` | altera ou renomeia |
| `DELETE /api/portfolios/{id}` | apaga |

- **As posições ficam sem criptografia no banco**, no volume `pg-data` do Docker, só no seu computador.
- O arquivo de preços salvo não se atualiza sozinho: envie um novo e clique em **Salvar alterações**.
- O histórico dos limites é separado e segue o nome: renomear ou apagar a carteira não muda o que já foi gravado.
- `docker compose down` mantém as carteiras; `docker compose down -v` apaga tudo.

## Limites de VaR

A API Java guarda no PostgreSQL o VaR máximo que você aceita, para a carteira inteira ou para uma classe de ativo. Para criar, alterar e apagar, use a aba **Cadastro** da tela **Limites**, na [interface](#interface), ou a API. Por exemplo, até R$ 1.500 no VaR histórico de 99% em 1 dia:

```powershell
$limite = @{ scope = "PORTFOLIO"; method = "historical"; confidence = 0.99; horizon_days = 1; amount = 1500 } | ConvertTo-Json
Invoke-RestMethod http://localhost:8080/api/limits -Method Post -ContentType application/json -Body $limite
```

| Rota | O que faz |
|---|---|
| `GET /api/limits` e `GET /api/limits/{id}` | lista todos ou mostra um |
| `POST /api/limits` | cria |
| `PUT /api/limits/{id}` | substitui por inteiro |
| `DELETE /api/limits/{id}` | apaga |

- `scope`: `PORTFOLIO` ou uma classe (`ACAO`, `FII`, `OPCAO`, `CRI`, `CRA`, `DEBENTURE`, `RENDA_FIXA`).
- `method`, `confidence` e `horizon_days`: os mesmos valores do resultado do VaR. Só pode haver um limite para cada combinação.
- `warning_pct`: a partir de que parte do limite pedir atenção; 0.8 se não for informado.

Os limites valem para qualquer carteira enviada, salva ou não.

### Alertas de consumo

Cada resposta de `POST /api/portfolio/var` traz o campo `limits`, com um item por limite. `usage` é o VaR dividido pelo limite (0.77 = 77%):

| `status` | Significado |
|---|---|
| `OK` | consumo abaixo de `warning_pct` |
| `WARNING` | chegou a `warning_pct`, mas ainda cabe no limite |
| `BREACHED` | o VaR passou do limite |

O `status` geral, em `limits.status`, é o pior de todos. Ele também pode ser:

- `NO_LIMITS`: nenhum limite cadastrado;
- `UNAVAILABLE`: não foi possível comparar, por exemplo com o banco fora do ar. O VaR vem normalmente, mas **os limites não foram verificados**.

O limite de uma classe usa o VaR dela isolada; se a carteira não tem essa classe, o consumo é zero. O alerta só aparece na resposta da API: não há envio de e-mail, e os relatórios em PDF e Excel não o mostram.

### Painel de monitoramento

Na [interface](#interface), dê um nome à carteira e calcule. A aba **Consumo** da tela **Limites** mostra o consumo de cada limite no último cálculo e a evolução do VaR e do limite no último ano.

O histórico é gravado no PostgreSQL a cada cálculo **feito com um nome**; sem nome, o resultado aparece, mas não é gravado. O histórico guarda o VaR, o limite da época e o nome, nunca as posições. O mesmo vale para a API, com o campo opcional `portfolio`:

| Rota | O que faz |
|---|---|
| `POST /api/portfolio/var` com `portfolio` | calcula e grava; `limits.recorded` diz se gravou |
| `GET /api/limits/portfolios` | nomes das carteiras com histórico |
| `GET /api/limits/history?portfolio=NOME` | consumo no último ano |

Só entra no histórico o que você calcula: não há cálculo automático diário. Use sempre o mesmo nome para a mesma carteira.

## Relatórios em PDF e Excel

`POST /api/portfolio/report/pdf` e `POST /api/portfolio/report/excel` recebem o mesmo corpo dos stress tests e devolvem um arquivo com posições, VaR, CVaR, backtest, stress, renda fixa, crédito e opções. Com o `$corpo` do [teste rápido](#teste-rápido):

```powershell
Invoke-WebRequest http://localhost:8080/api/portfolio/report/pdf -Method Post -ContentType application/json -Body $corpo -OutFile relatorio.pdf
```

```powershell
Invoke-WebRequest http://localhost:8080/api/portfolio/report/excel -Method Post -ContentType application/json -Body $corpo -OutFile relatorio.xlsx
```

- O PDF traz um resumo para leitura; o Excel, todos os casos, com uma aba por assunto.
- Se faltar histórico só para o backtest, o relatório sai sem ele e explica o motivo.
- Um relatório com preços da EODHD é para uso pessoal: o próprio arquivo avisa para não mostrá-lo a outras pessoas.

### Relatórios guardados no S3

A API Java também gera o relatório em segundo plano e o guarda em um bucket do S3, `mre-reports`. O pedido espera em uma fila do SQS, `mre-report-requests`. No seu computador, o S3 e o SQS são simulados pelo LocalStack, sem conta na AWS e sem custo.

| Pedido | O que faz |
|---|---|
| `POST /api/reports` | pede e responde na hora (202); o corpo é o mesmo do relatório avulso, mais `format` (`pdf` ou `excel`) e, se quiser, `portfolio` (o nome) |
| `GET /api/reports` | lista, do mais novo para o mais antigo; `status` é `QUEUED` (na fila), `RUNNING` (gerando), `READY` (pronto) ou `FAILED` (falhou, com o motivo em `error`) |
| `POST /api/reports/{id}/retry` | tenta de novo um que falhou |
| `GET /api/reports/{id}/file` | baixa |
| `DELETE /api/reports/{id}` | apaga, ou cancela um que ainda não ficou pronto |

- **Os relatórios somem quando o LocalStack para ou reinicia**, porque a versão gratuita não grava o S3 em disco. Baixe os que quiser manter.
- **Falhas:** se uma fonte de dados ou o cálculo estiver fora do ar, há até três tentativas. Depois disso, a mensagem vai para a fila `mre-report-failed` e a tela mostra o motivo. Uma carteira recusada pelo cálculo falha de uma vez. Com a chave da EODHD, cada tentativa pode gastar uma consulta por ticker que falhou.
- **Um pedido não se perde se o LocalStack reiniciar:** ele fica também no PostgreSQL, com a carteira, até o relatório ficar pronto ou ser descartado. Se a mensagem sumir, é reenviada depois de cerca de 4 minutos.
- Os relatórios são gerados um de cada vez.
- Sem o LocalStack, essas rotas respondem 503 antes de calcular. O resto do sistema funciona normalmente.
- Para usar a AWS de verdade, deixe `S3_ENDPOINT` vazio, informe o bucket em `S3_BUCKET` e a fila em `SQS_QUEUE`, a região em `AWS_REGION` e as credenciais do modo padrão da AWS. Isso não foi testado, pode ter custo e deixa os relatórios fora do seu computador.

## Indicadores de mercado

`GET /api/market/indicators` devolve o último ano de cada indicador, em `indicators`; `missing` lista os que estão fora do ar.

| `name` | Indicador | Fonte |
|---|---|---|
| `selic_target` | meta da Selic, em % ao ano | [Banco Central, série 432](https://dadosabertos.bcb.gov.br/dataset/432-taxa-de-juros---meta-selic-definida-pelo-copom) |
| `selic` | Selic efetiva, em % ao ano | [Banco Central, série 1178](https://dadosabertos.bcb.gov.br/dataset/1178-taxa-de-juros---selic-anualizada-base-252) |
| `ipca_12m` | IPCA acumulado em 12 meses, em % | [IBGE, tabela 1737](https://sidra.ibge.gov.br/tabela/1737) |
| `usd` | dólar em R$, venda da PTAX | [Banco Central, série 1](https://dadosabertos.bcb.gov.br/dataset/1-taxa-de-cambio---livre---dolar-americano-venda---diario) |
| `eur` | euro em R$, venda da PTAX | [Banco Central, boletins de câmbio](https://dadosabertos.bcb.gov.br/dataset/taxas-de-cambio-todos-os-boletins-diarios) |

Os dados do Banco Central são abertos, com licença ODbL. O Ibovespa e o CDI pertencem à B3 e aparecem só como links.

## Cache de dados

Com o `docker compose`, o serviço de cálculo baixa os dados públicos ao iniciar e de novo quando vencem, sem esperar um pedido. São cinco grupos: Tesouro, índices (IBGE e BCB), debêntures da CVM, indicadores de mercado e fundos do Ibovespa (CVM). Um cálculo pedido durante o download espera ele terminar; na primeira vez, isso pode levar cerca de 1 minuto.

- **Fonte fora do ar:** o cálculo usa os dados guardados, e uma nova tentativa acontece depois de 5 minutos. As curvas guardadas valem por até 10 dias, e a data final do resultado mostra até quando vão os dados.
- **Conexão recusada pelo Tesouro:** acontece às vezes. O sistema tenta de novo sozinho, até duas vezes, antes de mostrar erro.
- **Fundos do Ibovespa:** são cerca de 150 MB na primeira vez, com 10 segundos entre os arquivos, como o site pede; leva alguns minutos. Só as cotas dos fundos escolhidos ficam guardadas. Depois, os meses recentes são baixados uma vez por dia. Nenhum cálculo espera por esse download.
- **Indicadores de mercado:** são buscados de novo depois de uma hora. Com a fonte fora do ar, a tela mostra os últimos guardados, com a data de cada um.
- **EODHD:** os preços só são baixados quando você pede um cálculo, para não gastar as suas consultas.
- **Sem o Docker:** a pré-carga vem desligada. Para ligar, defina `MRE_PRELOAD=1`.

## Roadmap

- Fase 0: Fundação
- Fase 1: Ações e FIIs
- Fase 2: Renda Fixa
- Fase 3: Crédito Privado (Debêntures, CRI, CRA)
- Fase 4: Opções
- Fase 5: Consolidação (VaR por classe, backtesting, stress)
- Fase 6: Refino
- Fase 7: Limites e Monitoramento
- Fase 8: Frontend (etapa final)

Acompanhamento no GitHub Projects e Milestones.

