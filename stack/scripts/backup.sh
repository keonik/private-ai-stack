#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
KEEP=${KEEP:-7}
set -a; . ./.env; set +a
TS=$(date -u +%Y%m%dT%H%M%SZ); OUT=backups/$TS; mkdir -p "$OUT"
echo "pg_dump ..."; docker compose exec -T postgres pg_dump --clean --if-exists -U "${POSTGRES_USER:-litellm}" "${POSTGRES_DB:-litellm}" | gzip > "$OUT/postgres.sql.gz"
if docker compose exec -T postgres psql -U "${POSTGRES_USER:-litellm}" -d "${POSTGRES_DB:-litellm}" -tAc "SELECT 1 FROM pg_database WHERE datname='gomodel'" | grep -q 1; then
  echo "pg_dump gomodel ..."; docker compose exec -T postgres pg_dump --clean --if-exists -U "${POSTGRES_USER:-litellm}" gomodel | gzip > "$OUT/gomodel.sql.gz"
fi
for v in open_webui_data; do
  echo "volume $v ..."
  docker run --rm -v "${COMPOSE_PROJECT_NAME:-private-ai-stack}_${v}:/from:ro" -v "$PWD/$OUT:/to" alpine sh -c "cd /from && tar czf /to/${v}.tar.gz ."
done
echo "rag data ..."; tar czf "$OUT/rag-data.tar.gz" -C data .
cp .env "$OUT/env.backup"; chmod 600 "$OUT/env.backup"
tar czf "backups/$TS.tar.gz" -C backups "$TS" && rm -rf "$OUT"
echo "wrote backups/$TS.tar.gz ($(du -h "backups/$TS.tar.gz" | cut -f1))"
if [ "$KEEP" -gt 0 ]; then
  ls -1t backups/*.tar.gz 2>/dev/null | tail -n +$((KEEP + 1)) | while read -r old; do echo "prune $old"; rm -f "$old"; done
fi
