#!/usr/bin/env bash
# Constroi as tres imagens com a tag MRE_VERSION e confere se funcionam juntas.
set -euo pipefail

: "${MRE_VERSION:?informe a tag das imagens}"
export MRE_VERSION
# a verificacao nao depende de Tesouro, IBGE, BCB e CVM estarem no ar
export MRE_PRELOAD=0
registry=ghcr.io/jtbcode86/market-risk-engine
compose=(docker compose -p mre-check -f docker-compose.release.yml)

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
# nunca baixa: testa exatamente o que foi construido acima
"${compose[@]}" up -d --pull never

retry=(curl -fsS --retry 30 --retry-delay 2 --retry-all-errors --max-time 10)
"${retry[@]}" http://127.0.0.1:8080/actuator/health; echo
"${retry[@]}" http://127.0.0.1:8501/_stcore/health; echo

# da API Java ate o calculo em Python
answer=$("${retry[@]}" http://127.0.0.1:8080/api/portfolio/validate \
  -H "Content-Type: application/json" \
  -d '{"csv":"asset_type,ticker,quantity,price\nACAO,DEMO3,10,40\n"}')
echo "$answer"
[ "$answer" = '{"positions":1,"market_value":400.0}' ]
