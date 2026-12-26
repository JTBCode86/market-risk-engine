#!/usr/bin/env bash
# Da o numero da versao as imagens ja publicadas de um commit, sem construir de novo.
set -euo pipefail

version=${1:?informe a versao, como 1.0.0}
commit=${2:?informe o commit}
registry=${REGISTRY:-ghcr.io/jtbcode86/market-risk-engine}
images=(engine api ui)

cd "$(dirname "$0")/../.."
# a tag, o codigo e o changelog precisam falar da mesma versao
declared() {
  grep -qF "$2" "$1" || { echo "$1 nao esta na versao $version"; exit 1; }
}
declared engine-python/src/market_risk_engine/__init__.py "__version__ = \"$version\""
declared api-java/pom.xml "<version>$version</version>"
declared CHANGELOG.md "## [$version]"

# confere as tres antes de marcar a primeira
for image in "${images[@]}"; do
  docker buildx imagetools inspect "$registry/$image:$commit" > /dev/null || {
    echo "$image: o commit $commit nao tem imagem; espere o CI da main e rode de novo"
    exit 1
  }
done
for image in "${images[@]}"; do
  docker buildx imagetools create -t "$registry/$image:$version" "$registry/$image:$commit"
done
