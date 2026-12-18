#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
set -a; . ./.env; set +a
NET=$(docker compose ps -q postgres | xargs docker inspect --format '{{range $k,$v := .NetworkSettings.Networks}}{{$k}}{{end}}')
DB="postgresql://${POSTGRES_USER:-litellm}:${POSTGRES_PASSWORD}@postgres:5432/${POSTGRES_DB:-litellm}"
docker run --rm --network "$NET" --add-host host.docker.internal:host-gateway \
  -e OMLX_BASE_URL -e QWEN_BASE_URL -e LITELLM_MASTER_KEY -e GOMODEL_MASTER_KEY="$LITELLM_MASTER_KEY" \
  -v "$PWD/litellm/config.yaml:/litellm.yaml:ro" enterpilot/gomodel:0.2.14 \
  migrate litellm --gomodel-url "http://host.docker.internal:${GOMODEL_PORT:-4001}" --allow-http --database-url "$DB" /litellm.yaml \
  | tail -1
