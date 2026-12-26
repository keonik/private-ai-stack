#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
dump=${1:-}
user=$(sed -n 's/^POSTGRES_USER=//p' .env 2>/dev/null | tail -1); user=${user:-litellm}
db=$(sed -n 's/^POSTGRES_DB=//p' .env 2>/dev/null | tail -1); db=${db:-litellm}
if [ -n "$dump" ]; then
  echo "restoring $dump into database $db"
  gunzip -c "$dump" | docker compose exec -T postgres psql -q -v ON_ERROR_STOP=1 -U "$user" "$db" >/dev/null
fi
tables=$(docker compose exec -T postgres psql -U "$user" -d "$db" -tAc "select count(*) from information_schema.tables where table_name='LiteLLM_VerificationToken'")
if [ "${tables//[[:space:]]/}" != "1" ]; then
  echo "LiteLLM's tables are missing from $db; pass the dump: $0 backups/<time>/litellm.sql.gz" >&2
  exit 1
fi
docker compose --profile litellm up -d --wait litellm
echo "litellm is up on its published port"
if [ -x local/gateway-switch.sh ]; then
  local/gateway-switch.sh litellm
else
  echo "no local/gateway-switch.sh: point the gateway's upstream at LiteLLM by hand"
fi
