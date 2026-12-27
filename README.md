# <img src="ui/images/logo.svg" alt="" width="36" align="absbottom"> Market Risk Engine

[![CI](https://github.com/JTBCode86/market-risk-engine/actions/workflows/ci.yml/badge.svg)](https://github.com/JTBCode86/market-risk-engine/actions/workflows/ci.yml)
[![CodeQL](https://github.com/JTBCode86/market-risk-engine/actions/workflows/codeql.yml/badge.svg)](https://github.com/JTBCode86/market-risk-engine/actions/workflows/codeql.yml)
[![Cobertura mínima: 95%](docs/img/selos/cobertura.svg)](#testes)
[![Versão](docs/img/selos/versao.svg)](https://github.com/JTBCode86/market-risk-engine/releases)
[![Licença: MIT](docs/img/selos/licenca.svg)](LICENSE)
![Python 3.12](docs/img/selos/python.svg)
![Java 21](docs/img/selos/java.svg)
![Spring Boot 3.3](docs/img/selos/spring-boot.svg)

Motor de risco de mercado para carteiras brasileiras. Envie as suas posições em ações, FIIs, renda fixa, crédito privado e opções, e veja quanto a carteira pode perder, de onde vem o risco e se ele cabe nos seus limites.

O sistema roda inteiro no seu computador, com fontes de dados gratuitas.

> **Projeto educacional.** Os resultados são estimativas e não são recomendação de investimento.

## O problema que ele resolve

Quem tem ações, títulos públicos, CDBs e opções na mesma carteira costuma acompanhar quanto ganhou, mas não quanto pode perder. Cada classe reage a coisas diferentes, como bolsa, juros, inflação e crédito, e somar os riscos de cabeça não funciona.

| Pergunta | Como o sistema responde |
|---|---|
| Quanto posso perder em um dia ruim? | VaR histórico, paramétrico e Monte Carlo, a 95% e 99%, em 1 e 10 dias |
| E se for pior que isso? | CVaR, a perda média nos piores casos |
| De onde vem o risco? | VaR por classe e contribuição de cada posição |
| Quanto custa sair das posições? | Custo de liquidez, pelo bid e ask, somado ao VaR |
| E em uma crise? | Stress tests, inclusive pelo beta de cada ação |
| Dá para confiar no número? | Backtesting com os testes de Kupiec e Christoffersen |
| Quanto teria rendido? | Patrimônio com aportes mensais, maior queda e comparação com a Selic |
| Quanto os FIIs pagaram? | Renda por mês e por fundo, com a amortização separada |
| Estou dentro do que aceito perder? | Limites de VaR, com alerta e histórico |

## Sumário

- [Demonstração](#demonstração)
- [Como executar](#como-executar)
- [Arquitetura](#arquitetura)
- [Tecnologias](#tecnologias)
- [Estrutura do repositório](#estrutura-do-repositório)
- [Testes](#testes)
- [Como os cálculos funcionam](#como-os-cálculos-funcionam)
  - [O que é o VaR](#o-que-é-o-var)
  - [CVaR (Expected Shortfall)](#cvar-expected-shortfall)
  - [VaR Monte Carlo](#var-monte-carlo)
  - [VaR por classe](#var-por-classe)
  - [Contribuição de cada posição](#contribuição-de-cada-posição)
  - [Custo de liquidez](#custo-de-liquidez)
  - [Renda fixa](#renda-fixa)
  - [Crédito privado](#crédito-privado)
  - [Opções](#opções)
  - [Backtesting](#backtesting)
  - [Patrimônio com aportes](#patrimônio-com-aportes)
  - [Renda dos FIIs e das ações](#renda-dos-fiis-e-das-ações)
  - [Stress tests](#stress-tests)
- [Uso de inteligência artificial](#uso-de-inteligência-artificial)
- [Documentação e contribuição](#documentação-e-contribuição)
- [Licença](#licença)

## Demonstração

As carteiras e os preços abaixo são fictícios.

### Importar a carteira e os preços

Envie a carteira em CSV, dê um nome a ela, envie os preços das ações e FIIs e calcule.

![Envio da carteira e dos preços em CSV, seguido do cálculo do VaR](docs/img/importar-carteira.gif)

### Analisar o risco

VaR, custo de liquidez, stress, backtesting, patrimônio com aportes, renda dos FIIs e das ações e consumo dos limites da mesma carteira.

![Telas de VaR, com o custo de liquidez, Stress, Backtesting, Patrimônio, Renda e Limites](docs/img/analisar-risco.gif)

### Ver o patrimônio

Quanto a carteira teria rendido em dois anos, com aportes mensais, contra o mesmo dinheiro na Selic. Entram ações, FIIs e renda fixa.

![Tela Patrimônio: escolha do período e do aporte, como a renda fixa foi calculada, evolução contra a Selic e maior queda](docs/img/patrimonio.gif)

### Ver a renda dos FIIs e das ações

Quanto a carteira pagou por mês e por ano. A renda dos FIIs vem da CVM, e os proventos das ações, de um arquivo seu.

![Tela Renda: envio do arquivo de proventos, renda por mês, com FIIs, amortização e ações separados, e totais por fundo e por ação](docs/img/renda.gif)

### Gerar o relatório

Risco, patrimônio e renda em um arquivo só, em PDF ou Excel. Você escolhe as partes, e a tela avisa quando ele fica pronto.

![Tela Relatórios: escolha das partes, pedido do PDF, aviso de pronto e páginas do arquivo](docs/img/gerar-relatorio.gif)

O que cada tela faz está na [referência](docs/REFERENCIA.md#interface).

## Como executar

### 1. Prepare o computador

Você precisa do [Docker](https://docs.docker.com/get-started/get-docker/) com o Compose e do [Git](https://git-scm.com/downloads). Não é preciso instalar Python nem Java.

```powershell
git clone https://github.com/JTBCode86/market-risk-engine.git
```

```powershell
cd market-risk-engine
```

### 2. Suba o sistema

As imagens prontas são publicadas a cada merge na `main`:

```powershell
docker compose -f docker-compose.release.yml --profile s3 up -d
```

O `--profile s3` inclui o LocalStack, que simula a AWS e é usado só na tela **Relatórios**. Ele ocupa cerca de 2 GB em disco; sem essa opção, o resto do sistema funciona normalmente.

Para compilar a partir do código, use `docker compose up -d --build` no lugar do comando acima.

### 3. Abra a interface

Acesse <http://localhost:8501> e clique em **Usar carteira de exemplo**. Ela não precisa de conta, chave nem arquivo de preços. A API fica em `http://localhost:8080`.

Na primeira vez, o sistema baixa os dados públicos, e um cálculo pode levar mais de um minuto. Depois, eles [ficam guardados](docs/REFERENCIA.md#cache-de-dados).

### 4. Use os seus dados

São dois arquivos CSV. O da carteira tem uma linha por posição; `quantity` é negativa nas posições vendidas:

```csv
asset_type,ticker,quantity,price,maturity,rate,index
ACAO,ABCD3,500,40,,,
FII,IJKL11,150,100,,,
RENDA_FIXA,CDB BANCO,10,1000,2029-06-15,1.10,CDI
```

O de preços tem uma coluna `date` e uma por ação ou FII, com pelo menos 101 dias do último ano:

```csv
date,ABCD3,IJKL11
2026-12-22,39.80,99.90
2026-12-23,40.00,100.00
```

As colunas de renda fixa, crédito e opções estão nas explicações de cada classe, mais abaixo. Um exemplo com todas as classes está em [`examples/carteira_demo.csv`](examples/carteira_demo.csv).

#### Formato dos arquivos

O CSV da carteira e o de preços podem vir em dois formatos, reconhecidos sozinhos:

| | Entre as colunas | Decimais | Datas |
|---|---|---|---|
| Excel em português | `;` | `1234,56` ou `1.234,56` | `DD/MM/AAAA` ou `AAAA-MM-DD` |
| Comum | `,` | `1234.56` | `AAAA-MM-DD` |

No formato do Excel, **`1.234` é recusado**, porque pode ser 1234 ou 1,234: escreva `1234` ou `1.234,00`. Células com `R$` ou `%` também não são aceitas; use números simples (9,5% ao ano é `0,095`). A tela **Carteira** tem um exemplo pronto em cada formato. O CSV de cenários de stress, que só a API recebe, aceita apenas o formato comum.

#### De onde vêm os preços

Cada ticker usa a primeira fonte disponível, todas gratuitas:

1. **Seu arquivo CSV**, enviado no campo `prices_csv` junto com a carteira: coluna `date` e uma coluna por ticker, com pelo menos 101 dias do último ano.
2. **Preços fictícios**, para os tickers `DEMO3`, `DEMO4`, `DEMO11` e outros com `DEMO` e até dois números. Servem para aulas e demonstrações.
3. **[EODHD](https://eodhd.com/pricing)**, com a sua própria chave: copie `.env.example` para `.env`, preencha `EODHD_API_KEY` e recrie os containers. O plano gratuito dá 20 consultas por dia, e cada ticker gasta uma por dia (duas, se o VaR for calculado antes do backtest, que pede um período maior).

**Limite de uso da EODHD:** a chave é pessoal, e os dados e resultados obtidos com ela [não podem ser mostrados a outras pessoas](https://eodhd.com/help/personal-use). Não publique o serviço com uma chave configurada. Para mostrar o projeto, use os tickers `DEMO`.

#### Proventos das ações

Não há fonte aberta e gratuita com o valor pago por ação. Para incluir dividendos e JCP, envie um CSV no painel lateral ou no campo `dividends_csv`, com uma linha por pagamento:

```csv
ticker,type,record_date,payment_date,amount
ABCD3,DIVIDENDO,2026-04-20,2026-05-10,0.85
ABCD3,JCP,2026-08-14,,0.32
```

| Coluna | O que informar |
|---|---|
| `ticker` | o mesmo código usado na carteira |
| `type` | `DIVIDENDO` ou `JCP` |
| `record_date` | a data com, último dia para ter direito |
| `payment_date` | quando o dinheiro entra; pode ficar vazia, e aí vale o mês da data com |
| `amount` | o valor por ação, antes do imposto |

O formato do Excel em português também é aceito, e a tela **Renda** tem um modelo pronto. Os valores estão nas páginas de relações com investidores das empresas. O arquivo é só das ações: a renda dos FIIs já vem da CVM.

### Usar pela API

Com o sistema no ar, calcule o VaR da carteira de exemplo no PowerShell, a partir da pasta do projeto:

```powershell
$corpo = @{ csv = "$(Get-Content -Raw examples/carteira_demo.csv)" } | ConvertTo-Json
Invoke-RestMethod http://localhost:8080/api/portfolio/var -Method Post -ContentType application/json -Body $corpo
```

Todas as rotas estão na [referência](docs/REFERENCIA.md).

### Atualizar e parar

Para atualizar, baixe as imagens novas e repita o passo 2:

```powershell
docker compose -f docker-compose.release.yml --profile s3 pull
```

Para parar, mantendo as carteiras e os limites salvos:

```powershell
docker compose -f docker-compose.release.yml --profile s3 down
```

Com `-v` no fim, o último comando apaga também os dados salvos.

Os comandos usam a versão mais recente da `main`. Para ficar em uma [versão publicada](https://github.com/JTBCode86/market-risk-engine/releases), informe o número antes do passo 2, na mesma janela:

```powershell
$env:MRE_VERSION = "1.4.0"
```

O que cada uma traz está no [CHANGELOG](CHANGELOG.md).

> **Não há login.** O sistema é para uso no próprio computador, e todas as portas só abrem nele (`127.0.0.1`). Não o exponha à rede ou à internet: quem tiver acesso pode ver as carteiras, mudar os limites e gastar a sua cota da EODHD.

## Arquitetura

```mermaid
flowchart LR
    U([Navegador]) --> UI[Interface<br/>Streamlit]
    UI --> API[API<br/>Java e Spring Boot]
    API --> ENG[Motor de cálculo<br/>Python e FastAPI]
    API --> DB[(PostgreSQL)]
    API <--> SQS[[Fila SQS<br/>LocalStack]]
    API --> S3[(Bucket S3<br/>LocalStack)]
    ENG --> CACHE[(Cache em disco)]
    ENG --> SRC[Tesouro, Banco Central,<br/>IBGE, CVM e EODHD]
```

- **Interface:** só mostra e envia dados. Toda conta passa pela API.
- **API Java:** é a porta de entrada. Guarda carteiras, limites e histórico, compara o VaR com os limites e cuida da fila de relatórios.
- **Motor em Python:** calcula o risco e busca os dados de mercado. Não guarda carteiras.
- **Relatórios:** o pedido vai para uma fila e é atendido em segundo plano. Se uma fonte falhar, há novas tentativas; depois delas, ele segue para uma fila de falhas, com o motivo na tela.

**Decisões principais**

| Decisão | Motivo |
|---|---|
| Cálculo em Python, separado da API em Java | cada linguagem no que faz melhor: bibliotecas numéricas de um lado, regras e persistência do outro |
| Só fontes abertas ou com a chave do próprio usuário | os termos da B3, da ANBIMA e do Yahoo não permitem a coleta automatizada |
| AWS simulada com LocalStack | usar S3 e SQS sem conta e sem custo |
| Dados públicos em cache, baixados em segundo plano | o cálculo continua funcionando quando uma fonte sai do ar |

## Tecnologias

| Área | Tecnologias |
|---|---|
| Cálculo | Python 3.12, NumPy, pandas, SciPy, FastAPI |
| Relatórios | ReportLab (PDF), openpyxl (Excel) |
| API | Java 21, Spring Boot 3.3, Flyway, AWS SDK |
| Interface | Streamlit, Altair |
| Dados | PostgreSQL 16 |
| Nuvem simulada | LocalStack (S3 e SQS), Terraform |
| Qualidade e entrega | pytest, Ruff, JUnit, Maven, GitHub Actions, CodeQL, Dependabot, Docker |

## Estrutura do repositório

```text
market-risk-engine/
├── engine-python/        Motor de cálculo
│   ├── src/              VaR, renda fixa, crédito, opções, stress e fontes de dados
│   ├── scripts/          Validação da renda fixa contra os preços oficiais
│   └── tests/
├── api-java/             API: carteiras, limites, histórico e fila de relatórios
│   └── src/
│       ├── main/         Código e migrações do banco (Flyway)
│       └── test/
├── ui/                   Interface Streamlit
│   ├── views/            Uma tela por arquivo
│   └── tests/
├── infra/                Terraform para a AWS simulada
├── docs/                 Referência, roadmap, validação e imagens
├── examples/             Carteira de exemplo
├── .github/              CI, publicação das imagens e modelo de PR
├── docker-compose.yml            Sobe compilando o código
└── docker-compose.release.yml    Sobe com as imagens prontas
```

## Testes

São mais de 800 testes automatizados, que rodam em cada pull request.

| Parte | O que é testado | Como rodar, a partir da pasta |
|---|---|---|
| `engine-python/` | fórmulas, fontes de dados e API de cálculo | `pip install -e ".[dev]"`, `ruff check .` e `pytest --cov` |
| `api-java/` | rotas, limites, banco, S3 e fila | `mvn verify`, com o JDK 21 |
| `ui/` | todas as telas, com uma API falsa | `pip install -r requirements.txt pytest pytest-cov` e `pytest --cov` |

**Cobertura mínima de 95%:** o CI recusa o pull request se o motor, a API ou a interface ficar abaixo disso. Contam as linhas e os desvios, que são os caminhos de cada decisão. A cobertura mostra que o código foi executado nos testes, e não que o resultado está certo; por isso existe a validação abaixo.

Além deles, o CI:

- constrói as imagens e **percorre todas as telas com o sistema de verdade no ar**;
- analisa a segurança do código com o CodeQL;
- só publica as imagens depois que os testes e essa verificação passam.

**Teste de referência:** o resultado completo de três carteiras, com cerca de 19 mil valores, fica guardado no repositório. Se uma mudança alterar qualquer um deles, o teste falha e mostra o valor antigo e o novo. Para provar que ele funciona, 66 erros foram colocados de propósito no cálculo. O resultado está em [Teste de referência](docs/TESTE_DE_REFERENCIA.md).

**Validação dos cálculos:** 7.699 preços de títulos públicos foram comparados com os oficiais do Tesouro Direto. A diferença mediana foi de no máximo 0,022%. O rendimento de CDB, LCI e LCA foi comparado com a Calculadora do Cidadão, do Banco Central, e o valor de mercado deles, com títulos do Tesouro que pagam o mesmo. O método e os limites estão em [Validação da renda fixa](docs/VALIDACAO_FASE2.md).

## Como os cálculos funcionam

### O que é o VaR

O VaR (*Value at Risk*) responde: **quanto a carteira pode perder em um dia ruim?** Um VaR de 99% em 1 dia de R$ 1.000 significa que, em 99 de cada 100 dias, a perda deve ficar abaixo de R$ 1.000. No dia que sobra, ela pode ser maior.

| Método | Como calcula | Ponto fraco |
|---|---|---|
| Histórico | aplica à carteira de hoje as variações de cada dia do último ano | só conhece o que aconteceu nesse ano |
| Paramétrico | usa as volatilidades e correlações, supondo retornos normais | subestima quedas extremas |
| Monte Carlo | simula 50 mil dias com essas volatilidades e correlações | também supõe retornos normais |

Todos saem a 95% e 99%, em 1 e 10 dias.

### CVaR (Expected Shortfall)

O VaR diz qual perda só é superada em 5% ou 1% dos casos, mas não diz de quanto é a perda quando isso acontece. O CVaR responde: é a **perda média nesses piores casos**. Ele aparece em `cvar` e `cvar_pct` em cada item de `results`, e em `cvar` em cada item de `by_class`. A lista `daily` traz o resultado de cada dia usado no VaR histórico, sem o spread de crédito; `market_cvar` é o CVaR também sem ele.

- **Histórico:** média dos piores dias do último ano. A 99% são só 2 ou 3 dias, então o número muda bastante quando um deles sai do período.
- **Paramétrico e Monte Carlo:** supõem retornos normais e tendem a subestimar perdas extremas.

O CVaR do spread de crédito é somado ao de mercado, como no VaR.

### VaR Monte Carlo

O método `monte_carlo` do `POST /portfolio/var` simula 50 mil variações diárias de ações, FIIs, títulos e juros, com as volatilidades e correlações do último ano. A semente é fixa: a mesma carteira com os mesmos dados dá sempre o mesmo resultado.

- **Sem opções**, ele repete o paramétrico, a menos de um erro de amostragem de cerca de 1%.
- **Com opções**, mostra perdas que o paramétrico não vê, porque recalcula o preço delas em cada cenário.

Limite: **os retornos simulados seguem a distribuição normal**, que subestima quedas extremas. O histórico não tem esse limite, mas só conhece os dias do último ano.

### VaR por classe

O `POST /portfolio/var` também mostra de onde vem o risco, separado por ações, FIIs, opções, renda fixa, debêntures, CRI e CRA:

- `classes`: valor de mercado e exposição de cada classe;
- `by_class`: VaR de cada classe, como se ela fosse a carteira inteira, em todos os métodos, confianças e prazos;
- `diversification`, em cada item de `results`: soma dos VaR das classes menos o VaR da carteira. É o quanto o risco cai porque as classes não perdem todas no mesmo dia.

Cada opção fica na classe `OPCAO`, separada da ação que ela protege: a proteção aparece na diversificação. Nos métodos histórico e Monte Carlo, a diversificação pode ser negativa, porque o VaR nem sempre diminui quando se juntam posições.

### Contribuição de cada posição

A lista `contributions` do `POST /portfolio/var` mostra quais posições pesam no risco da carteira:

- `component`: parte do VaR que vem da posição, em R$. A soma de todas é o VaR da carteira. Um valor negativo indica que a posição protege a carteira;
- `share`: `component` dividido pelo VaR total;
- `marginal`: quanto o VaR muda, em R$, para cada R$ 1 a mais comprado naquela posição. Vale para mudanças pequenas.

O cálculo existe para os métodos paramétrico e Monte Carlo. No histórico, um ano tem poucos dias muito ruins para dividir o risco por posição com confiança. No Monte Carlo, a divisão é uma estimativa: em um teste com muita proteção entre as posições, o erro típico chegou a 3% do VaR.

### Custo de liquidez

O VaR mede quanto o preço pode cair, mas não quanto custa sair. Na bolsa há dois preços ao mesmo tempo: o **bid**, a melhor oferta de quem quer comprar, e o **ask**, a de quem quer vender. Quem precisa vender recebe o bid.

> Você tem 1.000 ações a R$ 10,00, com bid de R$ 9,90 e ask de R$ 10,10. Vender agora rende R$ 0,10 a menos por ação: um custo de R$ 100. Se o VaR for de R$ 300, o VaR com liquidez é de R$ 400.

Informe os dois preços nas colunas opcionais `bid` e `ask` da carteira, do mesmo momento de `price`. No `POST /portfolio/var`:

- `liquidity.items`: o spread de cada posição, `(ask - bid)` dividido pelo preço do meio, e o custo de sair em R$. Uma posição vendida é recomprada no ask;
- `liquidity.cost`: a soma dos custos conhecidos;
- `liquidity.coverage`: a parte da carteira que tem cotação, de 0 a 1;
- `with_liquidity`, em cada item de `results`: o VaR mais o custo de sair. O VaR em si não muda, e os limites continuam a usá-lo.

**Títulos públicos:** o spread vem dos preços de compra e de venda do Tesouro Direto, mas o custo é zero. O preço de referência deles já é o de venda, o que você receberia, e somar o spread contaria duas vezes. Se o seu `price` não for o de venda, informe `bid` e `ask`.

Limites:

- **Sem cotação, o custo é desconhecido, e não zero.** Com `coverage` abaixo de 1, o VaR com liquidez está incompleto.
- O spread é o do momento informado. Em uma crise, ele costuma aumentar.
- O tamanho da posição não entra: vender muito de uma vez pode custar mais que o spread.

### Renda fixa

O cálculo usa um ano de curvas prefixada e IPCA, montadas com as [taxas do Tesouro Direto](https://www.tesourotransparente.gov.br/ckan/dataset/taxas-dos-titulos-ofertados-pelo-tesouro-direto) (dados abertos, licença ODbL). O download é automático (veja [Cache de dados](docs/REFERENCIA.md#cache-de-dados)).

Não há curva DI aberta. Os papéis em CDI e os prefixados privados usam a curva prefixada do Tesouro como aproximação.

Na carteira, use `asset_type` = `RENDA_FIXA`:

| Título | Início do `ticker` | `price` | `rate` e `index` |
|---|---|---|---|
| Títulos públicos | `LTN`, `NTNF`, `NTNB`, `NTNBP` (principal), `LFT` | preço de mercado | não usados |
| CDB, LCI e LCA | `CDB`, `LCI`, `LCA` | valor atualizado (na curva) | `0.13` e `PRE`; `1.10` e `CDI` (110% do CDI); `0.02` e `CDI+`; `0.06` e `IPCA` |

### Crédito privado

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

### Opções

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

### Backtesting

`POST /api/portfolio/backtest` recebe o mesmo corpo do VaR e mostra se o limite calculado teria funcionado. A carteira de hoje é aplicada aos dias passados: em cada dia, o VaR de 1 dia usa só os 250 dias anteriores, e a perda do dia é comparada com ele.

- `results`: quantas vezes a perda passou do VaR (`exceptions`), quantas eram esperadas (`expected`) e o teste de Kupiec.
- `kupiec.assessment`: `compatible`, `underestimates_risk` (exceções demais) ou `overestimates_risk` (exceções de menos), com 5% de significância.
- `independence.assessment`: `clustered` se uma exceção aumenta a chance de outra no dia seguinte, `not_clustered` se não há sinal disso, ou `insufficient` com menos de duas exceções. É o teste de Christoffersen, com 5% de significância.
- `peak`: o trecho de até 20 pregões com mais exceções, ou vazio se nenhum tem ao menos duas. Só descreve, não é um teste.
- `exceptions`: o dia, a perda e o VaR de cada exceção.
- `daily` e `results[].var`: o resultado de cada dia testado e o VaR da véspera, na mesma ordem.

Limites:

- São necessários cerca de dois anos de preços. Com menos, metade dos dias vai para o cálculo do VaR e metade para o teste, com mínimo de 200 dias.
- `compatible` não prova que o VaR está certo. A 99%, em 250 dias, qualquer quantidade de 1 a 6 exceções é aceita.
- O teste de Christoffersen compara só um dia com o seguinte. Exceções próximas, mas não seguidas, aparecem em `peak`. Com poucas exceções, o valor-p é uma aproximação.
- Nenhum dos testes vê o tamanho da perda.
- O risco de spread do crédito privado e o Monte Carlo ficam de fora.

### Patrimônio com aportes

`POST /api/portfolio/wealth` recebe o mesmo corpo do VaR e mostra quanto a carteira de hoje teria rendido no passado, contra o mesmo dinheiro na Selic. Todos os campos abaixo são opcionais:

- `months`: tamanho do período, de 1 a 120 meses. O padrão é 12.
- `initial`: valor aplicado no primeiro dia. O padrão é o valor atual das ações, dos FIIs e da renda fixa.
- `monthly`: aporte no primeiro pregão de cada mês. O padrão é zero.
- `proxies`: substitutos de ativos novos demais, como `NOVO3=ANTIGO3, OUTRO11=FUNDO11`. Antes do primeiro preço do ativo, valem as variações do substituto. O substituto de um título público é outro título público, como `LTN2032=LTN2031`.
- `csv_adjusted`: se os preços de `prices_csv` já são ajustados por proventos (`true` ou `false`). É obrigatório quando esses preços são usados.
- `dividends_csv`: os [proventos das ações](#proventos-das-ações). Só são somados quando os preços são puros.

No primeiro pregão de cada mês, depois do aporte, a carteira volta aos pesos de hoje. A resposta traz:

- `final`, `selic_final` e `invested`: o patrimônio, o mesmo dinheiro na Selic e o total aplicado.
- `total_return` e `selic_return`: o rendimento do período, sem o efeito dos aportes.
- `max_drawdown`: a maior queda desde um pico, com as datas do pico, do fundo e da volta. Os aportes também não entram, para não esconder a perda.
- `proxies`, `without_income` e `excluded`: os substitutos usados, os ativos sem proventos no resultado e as posições que ficaram de fora.
- `income_added`: os FIIs com preços puros que tiveram a [renda informada à CVM](#renda-dos-fiis-e-das-ações) somada e reinvestida, com os meses sem valor confiável.
- `dividends_added`: as ações com preços puros que tiveram os proventos informados somados e reinvestidos, com a quantidade de pagamentos.
- `dividends_in_price`: as ações com proventos informados que não foram somados, porque o preço ajustado já os inclui.
- `at_market` e `contracted`: a renda fixa calculada pelo preço de mercado e a calculada pela taxa contratada.
- `daily`: os valores de cada dia.

Na renda fixa, os títulos públicos usam o preço de venda do Tesouro Direto em cada dia, com os juros semestrais reinvestidos no próprio título. CDB, LCI e LCA não têm preço de mercado aberto e rendem a taxa contratada. Há um exemplo na [referência](docs/REFERENCIA.md#patrimônio-com-renda-fixa).

Limites:

- Só entram ações, FIIs e renda fixa, e só posições compradas. Opções e crédito privado não têm histórico de preços.
- A taxa de hoje do CDB, da LCI e da LCA vale para o período todo, mesmo antes da data da aplicação, e a Selic faz o papel do CDI, com diferença de cerca de 0,002 ponto ao ano nos últimos dez anos. Esses títulos aparecem sem quedas, o que não quer dizer que não tenham risco.
- Custos, impostos e o preço de compra e venda não são descontados.
- Os preços da EODHD já são ajustados por proventos. Com preços puros no CSV, a renda e a amortização dos FIIs são somadas no último pregão de cada mês, porque o informe não traz a data do pagamento. Os proventos das ações são somados no pregão seguinte à data com, quando o preço cai; sem o arquivo de proventos, ficam de fora, e o resultado avisa. Se o fundo ou a empresa dividiu ou agrupou cotas ou ações no período, os preços e os proventos do CSV precisam já estar corrigidos por isso.
- A carteira foi escolhida já sabendo o que aconteceu, e por isso o resultado tende a parecer melhor do que seria. Ele não diz quanto ela vai render.
- O plano gratuito da EODHD só tem um ano de preços. Para períodos maiores, envie um CSV.

### Renda dos FIIs e das ações

`POST /api/portfolio/income` recebe o mesmo corpo do VaR e mostra quanto os FIIs e as ações pagaram: a quantidade de hoje vezes o que cada cota ou ação pagou em cada mês. Os campos abaixo são opcionais:

- `months`: tamanho do período, de 1 a 120 meses. O padrão é 12.
- `dividends_csv`: os [proventos das ações](#proventos-das-ações), que contam no mês do pagamento. Há um exemplo na [referência](docs/REFERENCIA.md#proventos-das-ações-pela-api).

Os dados dos FIIs são do [informe mensal dos FIIs](https://dados.cvm.gov.br/dataset/fii-doc-inf_mensal) da CVM (dados abertos, licença ODbL). O fundo informa um percentual sobre o valor patrimonial da cota no fim do mês anterior, e o sistema converte para reais por cota. Um fundo com cota de R$ 160,00 que informa 0,6875% pagou R$ 1,10.

A resposta traz:

- `income` e `amortization`: a renda e a amortização dos FIIs, sempre separadas. A amortização é a devolução de parte do dinheiro investido.
- `income_yield`: a renda do período sobre o valor atual dos FIIs.
- `stock_income`: os proventos das ações, antes do imposto. Não estão somados em `income`.
- `by_month`, `by_year`, `funds` e `stocks`: os valores por mês, por ano, por fundo e por ação. Em `stocks`, `jcp` é a parte paga como JCP.
- `without_dividends` e `unused_dividends`: as ações sem nenhum provento informado e os tickers do arquivo que não são ações da carteira.
- `discarded`: os meses dos FIIs fora da soma e o motivo: informe vazio, valor negativo, renda acima de 10% no mês, o mesmo valor como renda e amortização, cotas divididas ou agrupadas naquele mês, ou valor da cota sem sentido.
- `not_found`: os FIIs que não estão nos informes com o código da bolsa.

Limites:

- O período termina no último mês que todos os fundos da carteira já informaram, até dois meses atrás do mês passado.
- A quantidade é a de hoje. Quem comprou no meio do período recebeu menos.
- Cada fundo preenche o próprio informe. Um mês com zero pode ser um pagamento que ele não informou, e um pagamento extraordinário acima de 10% fica de fora.
- Os proventos das ações são os que você informar. O sistema confere o formato, e não se o pagamento existiu nem se falta algum.
- Impostos não são descontados, nem o retido na fonte no JCP.
- FIIs e ações `DEMO` têm renda fictícia, menos as ações que estiverem no arquivo de proventos.

### Stress tests

`POST /api/portfolio/stress` recebe o mesmo corpo do VaR e mostra quanto a carteira ganharia ou perderia (`pnl`, negativo é perda) em situações extremas, no total e por classe. Todos os choques de um cenário acontecem juntos, e títulos, crédito e opções são recalculados.

| Cenário | Ações | FIIs | Juros prefixados e DI | Juros reais | Spread de crédito | Volatilidade |
|---|---|---|---|---|---|---|
| `market_crisis` | -30% | -15% | +2,5 p.p. | +2 p.p. | +2 p.p. | +50% |
| `rates_up` | -10% | -10% | +3 p.p. | +2 p.p. | +0,5 p.p. | +20% |
| `credit_crisis` | -10% | -10% | +1 p.p. | +1 p.p. | +4 p.p. | +25% |
| `rally` | +20% | +10% | -2,5 p.p. | -1,5 p.p. | -0,5 p.p. | -25% |

#### Stress pelo beta

Nos cenários, todas as ações se movem igual. Cada cenário traz também `with_beta`, em que o choque de ações é multiplicado pelo beta de cada uma: com beta 1,5, uma queda de 30% vira 45%. O beta compara as variações diárias da ação e do mercado no último ano, com pelo menos 101 datas em comum. A lista `betas` mostra o beta, a correlação e o período de cada ação.

- **Mercado:** a mediana diária das cotas dos fundos que copiam o Ibovespa, publicadas pela [CVM](https://dados.cvm.gov.br/dataset/fi-doc-inf_diario) (dados abertos, licença ODbL). De janeiro a setembro de 2019, período em que o Banco Central ainda publicava o índice, a correlação entre os dois foi de 0,998.
- **Tickers `DEMO`:** seguem um mercado fictício, sem usar os fundos.
- **Opções:** seguem o beta da ação base. FIIs mantêm o choque próprio.
- **Índice ainda não baixado:** `beta_problem` diz o motivo, e o resto do resultado sai normalmente.
- **Limites:** o beta olha para o passado e pode mudar em uma crise. Um dia extremo pesa muito nele: em 26/10/2026, o índice dos fundos caiu 13,9%. Com correlação perto de zero, diz pouco. Em BDRs e ETFs de fora do Brasil, é pouco confiável.

#### Piores dias e cenários próprios

A lista `worst_days` aplica à carteira de hoje os cinco piores dias do último ano, sem o spread de crédito.

Para acrescentar cenários, envie `scenarios_csv` no mesmo corpo, com valores em decimal (`-0.4` é uma queda de 40%). As colunas que faltarem valem zero:

```csv
name,stocks,funds,nominal_rates,real_rates,spread,volatility
minha crise,-0.4,-0.2,0.05,0.03,0.03,1
```

Limites:

- Os cenários não têm probabilidade: mostram o tamanho da perda, não a chance de ela acontecer.
- Os choques de juros são próximos das maiores variações em 21 dias úteis dos títulos do Tesouro desde 2005. Os de ações, FIIs, spread e volatilidade são hipóteses deste projeto.
- No resultado principal, todas as ações se movem igual. A curva de juros sobe o mesmo em todos os prazos. O custo de liquidez e o calote do emissor ficam de fora.

## Uso de inteligência artificial

Este projeto foi desenvolvido com apoio intenso de IA, e isso fica registrado aqui por transparência.

**Ferramentas**

- **[Claude Code](https://claude.com/claude-code)**, da Anthropic: escreveu a maior parte do código, dos testes e da documentação, a partir de conversas com o autor.
- **GitHub Copilot:** aparece como coautor em alguns commits.

**Divisão do trabalho**

| Autor | IA |
|---|---|
| definiu o problema, o escopo e as prioridades | propôs planos e alternativas |
| decidiu as fontes de dados, o custo zero e as funções | pesquisou fontes, termos de uso e fórmulas |
| aprovou cada etapa; só ele faz os merges | escreveu código, testes e documentação |
| avaliou as telas e pediu ajustes | executou os testes e corrigiu os defeitos encontrados |

**Cuidados**

- **A `main` é protegida:** as mudanças passam por um pull request, com testes, lint e análise de segurança.
- **Parte dos números foi conferida com fontes externas**, como os preços oficiais do Tesouro e o Ibovespa publicado pelo Banco Central, e não só com testes escritos pela própria IA.
- **As limitações de cada cálculo estão escritas** junto da explicação dele.
- **A participação da IA é rastreável:** a maioria dos commits feitos com ela traz a linha `Co-authored-by`.

Mesmo com esses cuidados, o código não passou por auditoria independente. Revise-o antes de usar em algo além de estudo.

## Documentação e contribuição

- [Referência](docs/REFERENCIA.md): telas, rotas da API, limites, relatórios e cache
- [Roadmap](docs/ROADMAP.md): o que foi entregue em cada fase
- [Validação da renda fixa](docs/VALIDACAO_FASE2.md)
- [Teste de referência](docs/TESTE_DE_REFERENCIA.md): como funciona, quando atualizar e a prova com erros propositais
- [Mudanças de cada versão](CHANGELOG.md)
- [Como contribuir](CONTRIBUTING.md)

## Licença

[MIT](LICENSE). Os dados públicos têm licenças próprias, citadas junto de cada fonte. O recorte guardado para os testes, em [engine-python/tests/market](engine-python/tests/market/README.md), segue a ODbL.
