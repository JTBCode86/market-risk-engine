# Referência

Telas, rotas da API e funcionamento de cada recurso. Para conhecer e instalar o sistema, comece pelo [README](../README.md).

- [Interface](#interface)
- [Carteiras salvas](#carteiras-salvas)
- [Limites de VaR](#limites-de-var)
- [Patrimônio com renda fixa](#patrimônio-com-renda-fixa)
- [Relatórios em PDF e Excel](#relatórios-em-pdf-e-excel)
- [Indicadores de mercado](#indicadores-de-mercado)
- [Cache de dados](#cache-de-dados)

## Interface

Abra <http://localhost:8501> e clique em **Usar carteira de exemplo**, ou envie a sua em CSV pelo painel lateral. O menu agrupa as telas por assunto, e no fim de cada uma há atalhos para a anterior e a próxima.

- **Sobre:** o que o sistema faz, o problema que resolve e cada cálculo com um exemplo simples. É a tela inicial.
- **Mercado:** Selic, IPCA, dólar e euro no último ano, e links para acompanhar bolsa, juros, economia e notícias (veja [Indicadores de mercado](#indicadores-de-mercado)).
- **Carteira:** valor por classe e a tabela de posições, com os erros do arquivo explicados linha a linha. Com um nome, a carteira pode ser salva e aberta de novo pelo painel lateral (veja [Carteiras salvas](#carteiras-salvas)). As posições também podem ser montadas do zero ou editadas na própria tela, com as taxas em %, para ver o efeito no risco; a carteira salva só muda em **Salvar alterações**. **Baixar CSV** entrega o resultado no formato do Excel em português.
- **VaR:** VaR e CVaR da carteira, comparação dos métodos, VaR por classe e contribuição de cada posição, com filtros de método, confiança e prazo.
- **Retornos:** resultado diário da carteira de hoje no último ano e a distribuição dele, com o VaR e o CVaR históricos.
- **Stress:** ganho ou perda em cada cenário e nos piores dias, no total e por classe.
- **Backtesting:** perdas de cada dia contra o VaR da véspera, exceções, teste de Kupiec e se elas se concentram (teste de Christoffersen e maior concentração em 20 pregões).
- **Patrimônio:** quanto a carteira de hoje teria rendido com um valor inicial e aportes mensais, a maior queda no caminho e o mesmo dinheiro na Selic. Usa ações, FIIs e renda fixa, e diz como cada título foi calculado (veja [Patrimônio com renda fixa](#patrimônio-com-renda-fixa)).
- **Renda:** quanto os FIIs e as ações pagaram por mês, por ano, por fundo e por ação, com a amortização separada e os meses descartados. Traz o formato do arquivo de [proventos das ações](../README.md#proventos-das-ações) e um modelo para o Excel.
- **Comparar:** valor, VaR, CVaR e VaR por classe da carteira aberta e de outra, salva ou como estava antes da edição, com a diferença e as posições que mudaram. O cálculo não entra no histórico dos limites.
- **Limites:** cadastro dos limites, consumo de cada um e a evolução dele (veja [Painel de monitoramento](#painel-de-monitoramento)).
- **Relatórios:** pede um arquivo em PDF ou Excel com as partes escolhidas (risco, patrimônio e renda), que é gerado em segundo plano, e mostra a situação de cada um; guarda, baixa e apaga (veja [Relatórios guardados no S3](#relatórios-guardados-no-s3)).

As cores seguem o tema claro ou escuro do navegador. Laranja é o que piora e azul o que melhora; verde, amarelo e vermelho indicam a situação dos limites, os avisos e as perdas além do VaR.

## Carteiras salvas

A API Java guarda no PostgreSQL o CSV da carteira e, se houver, os de preços e de proventos, como foram enviados. Só é salvo o que você manda salvar.

| Pedido | O que faz |
|---|---|
| `GET /api/portfolios` | lista nomes e datas |
| `GET /api/portfolios/{id}` | devolve os arquivos |
| `POST /api/portfolios` | salva; corpo com `name`, `csv` e, se quiser, `prices_csv` e `dividends_csv` |
| `PUT /api/portfolios/{id}` | altera ou renomeia |
| `DELETE /api/portfolios/{id}` | apaga |

- **As posições ficam sem criptografia no banco**, no volume `pg-data` do Docker, só no seu computador.
- Os arquivos de preços e de proventos salvos não se atualizam sozinhos: envie um novo e clique em **Salvar alterações**.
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

## Patrimônio com renda fixa

O patrimônio refaz o passado da carteira de hoje. Para isso, cada título precisa de um valor em cada dia, e a fonte depende do tipo:

| Título | Valor em cada dia | Pode cair? |
|---|---|---|
| Títulos públicos | preço de venda do Tesouro Direto, com os juros semestrais reinvestidos no próprio título | sim, quando os juros sobem |
| CDB, LCI e LCA prefixados | taxa contratada, por dia útil | não |
| CDB, LCI e LCA em % do CDI ou CDI + taxa | Selic do dia, no lugar do CDI, com a taxa contratada | não |
| CDB, LCI e LCA de IPCA + taxa | IPCA, com a projeção do Focus no mês ainda não publicado, mais a taxa contratada | só se a deflação superar a taxa |

Exemplo com um título público que ainda não existia no começo do período e um CDB:

```powershell
$titulos = "asset_type,ticker,quantity,price,maturity,rate,index`nRENDA_FIXA,LTN2032,10,520,2032-01-01,,`nRENDA_FIXA,CDB BANCO,5,1000,2029-06-15,1.10,CDI"
$patrimonio = @{ csv = $titulos; months = 24; monthly = 500; proxies = "LTN2032=LTN2031" } | ConvertTo-Json
Invoke-RestMethod http://localhost:8080/api/portfolio/wealth -Method Post -ContentType application/json -Body $patrimonio | Select-Object start, end, invested, final, selic_final, at_market, contracted, proxies
```

- **Substituto:** antes do primeiro preço do título, valem as variações de outro título público, indicado em `proxies`. Prefira um do mesmo tipo e de vencimento próximo: um título mais longo oscila mais. Sem o substituto, a resposta é um erro 422 que diz desde quando há preços.
- **Nome do título:** o tipo e o ano bastam, como `LTN2031` ou `NTNBP2035`. Se houver mais de um vencimento no ano, use a data inteira: `LTN 2031-01-01`.
- **Datas:** com títulos públicos, só contam os dias em que o Tesouro e as ações têm preço.
- **CDBs com o mesmo `ticker`** e contratos diferentes aparecem separados, com o vencimento e a taxa no nome.
- **Títulos vencidos** até o fim do período são recusados.

O que este cálculo não mostra:

- **O risco do banco:** CDB, LCI e LCA aparecem sem quedas porque não têm preço aberto, e não porque sejam livres de risco. No VaR, eles são marcados a mercado pelos juros.
- **A taxa da época:** a taxa contratada de hoje vale para o período todo, mesmo antes da data da aplicação.
- **A diferença entre o CDI e a Selic:** nos últimos dez anos, ela foi de cerca de 0,002 ponto ao ano, ou R$ 5 para cada R$ 10.000 aplicados no começo. A conta está em [Validação da renda fixa](VALIDACAO_FASE2.md#rendimento-de-cdb-lci-e-lca).
- **Impostos e custos**, inclusive a diferença entre o preço de compra e o de venda do Tesouro.

## Proventos das ações pela API

O exemplo usa preços e proventos fictícios. `DEMO3` paga duas vezes, e o preço de `DEMO3` já é ajustado:

```powershell
$proventos = "ticker,type,record_date,payment_date,amount`nDEMO3,DIVIDENDO,2026-04-20,2026-05-10,0.85`nDEMO3,JCP,2026-08-14,,0.32"
$renda = @{ csv = "asset_type,ticker,quantity,price`nACAO,DEMO3,500,40"; months = 12; dividends_csv = $proventos } | ConvertTo-Json
Invoke-RestMethod http://localhost:8080/api/portfolio/income -Method Post -ContentType application/json -Body $renda | Select-Object start, end, stock_income -ExpandProperty stocks
```

- **Na renda**, os 500 papéis rendem R$ 585,00: R$ 425,00 em maio, mês do pagamento, e R$ 160,00 em agosto, mês da data com.
- **No patrimônio**, o mesmo arquivo não muda nada, porque o preço já inclui os proventos: `DEMO3` aparece em `dividends_in_price`. Com preços puros em `prices_csv` e `csv_adjusted = "false"`, cada provento compra mais ações no pregão seguinte à data com.
- **Erros no arquivo** voltam como 422, com o número de cada linha: data inválida, valor zerado, tipo desconhecido ou linha repetida.
- **Provento maior que o preço da ação** no patrimônio também é recusado: costuma ser vírgula fora do lugar ou uma ação que foi agrupada.

## Relatórios em PDF e Excel

`POST /api/portfolio/report/pdf` e `POST /api/portfolio/report/excel` recebem a carteira e devolvem um arquivo. Com o `$corpo` do [exemplo pela API](../README.md#usar-pela-api):

```powershell
Invoke-WebRequest http://localhost:8080/api/portfolio/report/pdf -Method Post -ContentType application/json -Body $corpo -OutFile relatorio.pdf
```

```powershell
Invoke-WebRequest http://localhost:8080/api/portfolio/report/excel -Method Post -ContentType application/json -Body $corpo -OutFile relatorio.xlsx
```

#### Partes do relatório

Só com a carteira, o arquivo traz o risco. Para incluir o patrimônio e a renda, informe `parts`:

```powershell
$completo = @{ csv = "$(Get-Content -Raw examples/carteira_demo.csv)"; parts = "risk,wealth,income"; wealth_months = 24; monthly = 500; income_months = 24 } | ConvertTo-Json
Invoke-WebRequest http://localhost:8080/api/portfolio/report/pdf -Method Post -ContentType application/json -Body $completo -OutFile relatorio-completo.pdf
```

| Parte | O que traz | Campos opcionais |
|---|---|---|
| `risk` | posições, VaR, CVaR, custo de liquidez, backtest, stress, renda fixa, crédito e opções | `scenarios_csv` |
| `wealth` | patrimônio com aportes contra a Selic, maior queda, evolução e a regra usada na renda fixa | `wealth_months` (de 1 a 120; sem ele, 12), `monthly` (aporte), `initial` (valor inicial), `proxies` e `csv_adjusted` |
| `income` | renda dos FIIs e proventos das ações por mês, por fundo, por ação e por ano, e os meses descartados | `income_months` (de 1 a 120; sem ele, 12) |

`prices_csv` vale para o risco e o patrimônio. Quando ele traz ações ou FIIs da carteira, o patrimônio precisa de `csv_adjusted`, que diz se os preços já são ajustados por proventos. `dividends_csv` vale para o patrimônio e a renda.

- **Se uma parte não puder ser calculada**, o arquivo sai com as outras e mostra o motivo no lugar dela. Se nenhuma puder, a resposta é um erro 422.
- **Se uma fonte de dados estiver fora do ar**, o relatório inteiro falha com erro 502, em vez de sair incompleto por um problema passageiro.
- O PDF traz os gráficos e um resumo para leitura; o Excel, todos os casos e todos os dias, com uma aba por assunto e sem gráficos.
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
