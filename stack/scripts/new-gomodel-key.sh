#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
set -a; . ./.env; set +a
ALIAS=${1:?alias}; RPM=${2:-60}
BASE="http://localhost:${GOMODEL_PORT:-4001}"
AUTH="Authorization: Bearer ${LITELLM_MASTER_KEY}"
key=$(curl -sf "$BASE/admin/auth-keys" -H "$AUTH" -H "Content-Type: application/json" \
  -d "{\"name\":\"${ALIAS}\",\"user_path\":\"/keys/${ALIAS}\",\"allowed_models\":[\"local/chat\",\"local/chat-small\",\"local/embed\"]}" \
  | python3 -c 'import sys,json; print(json.load(sys.stdin)["value"])')
curl -sf -X PUT "$BASE/admin/rate-limits" -H "$AUTH" -H "Content-Type: application/json" \
  -d "{\"user_path\":\"/keys/${ALIAS}\",\"per_child\":false,\"limit_key\":{\"period\":\"minute\"},\"max_requests\":${RPM}}" >/dev/null
echo "$key"
