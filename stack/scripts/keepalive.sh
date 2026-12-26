#!/usr/bin/env bash
set -uo pipefail
cd "$(dirname "$0")/.."
./scripts/colima-doctor.sh || true
docker info >/dev/null 2>&1 || exit 0
want=$(docker compose config --services 2>/dev/null | sort)
have=$(docker compose ps -a --format '{{.Service}} {{.State}} {{.ExitCode}}' 2>/dev/null | awk '$2 == "running" || ($2 == "exited" && $3 == 0) {print $1}' | sort)
missing=$(comm -23 <(echo "$want") <(echo "$have"))
[ -z "$missing" ] && exit 0
echo "$(date -u +%FT%TZ) keepalive: starting $(echo $missing)"
docker compose up -d --remove-orphans 2>&1 | tail -n 5
