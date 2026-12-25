#!/usr/bin/env bash
# Envia as tres imagens ja construidas e conferidas com a tag MRE_VERSION.
set -euo pipefail

: "${MRE_VERSION:?informe a tag das imagens}"
registry=ghcr.io/jtbcode86/market-risk-engine
images=(engine api ui)

push() {
  # o registro as vezes recusa o primeiro envio de um pacote novo
  for wait in 10 30 60; do
    docker push "$1" && return
    echo "envio de $1 falhou; nova tentativa em ${wait}s"
    sleep "$wait"
  done
  docker push "$1"
}

for image in "${images[@]}"; do
  push "$registry/$image:$MRE_VERSION"
done
# latest so muda com as tres enviadas, para nunca misturar versoes
for image in "${images[@]}"; do
  docker tag "$registry/$image:$MRE_VERSION" "$registry/$image:latest"
  push "$registry/$image:latest"
done
