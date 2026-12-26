#!/usr/bin/env bash
# Constroi as tres imagens com a tag MRE_VERSION e confere se funcionam juntas.
set -euo pipefail

: "${MRE_VERSION:?informe a tag das imagens}"
export MRE_VERSION
# a verificacao nao depende de Tesouro, IBGE, BCB e CVM estarem no ar
export MRE_PRELOAD=0
registry=ghcr.io/jtbcode86/market-risk-engine
compose=(docker compose -p mre-check -f docker-compose.release.yml --profile s3)

for image in engine:engine-python api:api-java ui:ui; do
  docker build -t "$registry/${image%%:*}:$MRE_VERSION" \
    --label "org.opencontainers.image.source=https://github.com/JTBCode86/market-risk-engine" \
    --label "org.opencontainers.image.revision=${GITHUB_SHA:-local}" \
    "${image#*:}"
done

finish() {
  status=$?
  if [ "$status" -ne 0 ]; then
    "${compose[@]}" logs || true
  fi
  "${compose[@]}" down -v
  exit "$status"
}
trap finish EXIT
# as nossas imagens nunca sao baixadas: testa exatamente o que foi construido acima
pull() {
  # o Docker Hub as vezes falha no meio do download; o que ja veio e aproveitado
  for wait in 10 30 60; do
    "${compose[@]}" pull -q "$@" && return
    echo "download de $* falhou; nova tentativa em ${wait}s"
    sleep "$wait"
  done
  "${compose[@]}" pull -q "$@"
}
pull postgres localstack
"${compose[@]}" up -d --pull never

retry=(curl -fsS --retry 30 --retry-delay 2 --retry-all-errors --max-time 10)
"${retry[@]}" http://127.0.0.1:8080/actuator/health; echo
"${retry[@]}" http://127.0.0.1:8501/_stcore/health; echo

# da API Java ate o calculo em Python
answer=$("${retry[@]}" http://127.0.0.1:8080/api/portfolio/validate \
  -H "Content-Type: application/json" \
  -d '{"csv":"asset_type,ticker,quantity,price\nACAO,DEMO3,10,40\n"}')
echo "$answer"
grep -q '^{"positions":1,"market_value":400.0,"items":\[{' <<<"$answer"

# limites no PostgreSQL: cria, recusa repetido e continua la depois de reiniciar
status() {
  curl -sS -o "$body" -w '%{http_code}' --max-time 10 "$@"
}
body=$(mktemp)
limit='{"scope":"PORTFOLIO","method":"historical","confidence":0.99,"horizon_days":1,"amount":1500}'
create=(http://127.0.0.1:8080/api/limits -H "Content-Type: application/json" -d "$limit")
[ "$(status "${create[@]}")" = 201 ]
[ "$(status "${create[@]}")" = 409 ]
"${compose[@]}" restart postgres api
answer=$("${retry[@]}" http://127.0.0.1:8080/api/limits)
echo "$answer"
grep -q '"amount":1500.00' <<<"$answer"

# alerta: um limite de R$ 1 estoura com precos ficticios, que nao dependem da internet
prices='{"csv":"asset_type,ticker,quantity,price\nACAO,DEMO3,10,40\n","portfolio":"Teste"}'
[ "$(status -X PUT http://127.0.0.1:8080/api/limits/1 -H "Content-Type: application/json" \
  -d "${limit/1500/1}")" = 200 ]
answer=$(curl -fsS --max-time 60 http://127.0.0.1:8080/api/portfolio/var \
  -H "Content-Type: application/json" -d "$prices")
echo "${answer##*\"limits\":}"
grep -q '"limits":{"status":"BREACHED"' <<<"$answer"
# o calculo entra no historico, e a interface alcanca a API para mostrar
history='import os, requests as r; print(r.get(os.environ["API_URL"] + "/limits/history?portfolio=Teste").text)'
answer=$("${compose[@]}" exec -T ui python -c "$history")
echo "$answer"
grep -q '"status":"BREACHED"' <<<"$answer"
[ "$(status -X DELETE http://127.0.0.1:8080/api/limits/1)" = 204 ]

# o bucket e as filas sao criados quando o LocalStack fica pronto
"${retry[@]}" http://127.0.0.1:8080/api/reports; echo

# todas as telas, com a API de verdade
"${compose[@]}" exec -T ui python - < .github/scripts/check-ui.py
