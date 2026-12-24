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

## Roadmap

- Fase 0: Fundação
- Fase 1: Ações e FIIs
- Fase 2: Renda Fixa
- Fase 3: Crédito Privado (Debêntures, CRI, CRA)
- Fase 4: Opções
- Fase 5: Consolidação (VaR por classe, backtesting, stress)
- Fase 6: Refino
- Fase 7: Limites e Monitoramento`n- Fase 8: Frontend (etapa final)

Acompanhamento no GitHub Projects e Milestones.

