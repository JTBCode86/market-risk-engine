# Contribuindo

## Fluxo de trabalho
A branch `main` é protegida. Nenhuma alteração vai direto para ela.

1. Todo trabalho parte de uma issue (milestone = fase).
2. Crie uma branch a partir da `main` atualizada: `feat/<fase>-<descricao>`, `fix/<descricao>`, `docs/<descricao>` ou `chore/<descricao>`.
3. Commits pequenos e descritivos.
4. Abra um Pull Request usando o template, com `Closes #<issue>`.
5. O PR só pode ser mergeado com os checks `python` e `java` verdes, branch atualizada com a `main` e conversas resolvidas.
6. Merge por **squash** (histórico linear). A branch é apagada automaticamente.
7. Atualize `docs/ROADMAP.md` no próprio PR.

## Regras ativas na `main`
- PR obrigatório, sem push direto (vale também para administradores).
- Checks obrigatórios: `python`, `java`.
- Sem force push e sem exclusão da branch.
- Histórico linear e conversas resolvidas.

## Publicar uma versão
1. Em um PR, troque o número em `engine-python/src/market_risk_engine/__init__.py` e `api-java/pom.xml`, no selo `docs/img/selos/versao.svg` e no `MRE_VERSION` do `README.md`, e descreva a versão no `CHANGELOG.md`. Um teste confere se os números são iguais.
2. Depois do merge, espere o CI da `main` publicar as imagens.
3. Crie o release no GitHub com a tag `v` mais o número, como `v1.0.0`. O workflow `Release` dá esse número às imagens já testadas; se algo não bater, ele falha e diz o motivo.

## Ambiente local
- `docker compose up -d --build` sobe todos os serviços.
- `docker-compose.release.yml` roda as imagens publicadas pelo CI. O check `docker` constrói as imagens e confere se os três serviços funcionam juntos.
- Python: `cd engine-python && pip install -e ".[dev]" && ruff check . && pytest --cov`
- Interface: `cd ui && pip install -r requirements.txt pytest pytest-cov && pytest --cov`. Usa uma API falsa e não precisa do sistema no ar.
- Tudo junto: `MRE_VERSION=local bash .github/scripts/build-and-check-images.sh` constrói as imagens e usa todas as telas com a API de verdade. Precisa das portas 8080 e 8501 livres.
- Java: build e testes rodam no `api-java/Dockerfile` ou com JDK 21 (`mvn verify`).
- Mercado congelado: `engine-python/tests/market` tem um recorte de dados públicos até 23/12/2026, para testar com curvas reais e sem internet. A [nota da pasta](engine-python/tests/market/README.md) traz as fontes, a licença e como refazer.
- Teste de referência: se `tests/test_reference.py` falhar, um número calculado mudou. Se a mudança não era esperada, é um erro a corrigir. Se era, rode `python scripts/update_reference.py` em `engine-python`, confira o resumo que ele mostra e explique o motivo no PR, junto com os arquivos de `tests/expected`. Ao criar um cálculo, veja se alguma das carteiras da referência passa por ele e inclua um erro em `tests/mistakes.py`. Os detalhes estão em [Teste de referência](docs/TESTE_DE_REFERENCIA.md).
- Cobertura: o CI exige 95% em cada parte. O `--cov` e o `mvn verify` fazem a mesma verificação e mostram as linhas sem teste (no Java, em `api-java/target/site/jacoco/index.html`).
