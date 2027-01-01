#!/usr/bin/env bash
set -euo pipefail
old=$1 new=$2
here=$(cd "$(dirname "$0")" && pwd)
net=gm-upgrade base=http://127.0.0.1:18401 master=sk-ci-master json='Content-Type: application/json'

cleanup() {
  status=$?
  [ "$status" = 0 ] || docker logs gm 2>&1 | tail -60
  docker rm -fv gm gm-pg gm-mock >/dev/null 2>&1 || true
  docker volume rm gm-data >/dev/null 2>&1 || true
  docker network rm "$net" >/dev/null 2>&1 || true
  exit "$status"
}
trap cleanup EXIT

start() {
  docker rm -f gm >/dev/null 2>&1 || true
  docker run -d --name gm --network "$net" -p 127.0.0.1:18401:8080 \
    -e GOMODEL_DATABASE_URL=postgres://postgres:ci-only@gm-pg:5432/gomodel -e LITELLM_MASTER_KEY=$master \
    -e OMLX_BASE_URL=http://gm-mock:9000/v1 -e OMLX_API_KEY=ci -e QWEN_BASE_URL=http://gm-mock:9000/v1 \
    -e ALT_BASE_URL=http://gm-mock:9000/v1 -e ALT_API_KEY=ci \
    -v "$here/../../stack/gomodel/config.yaml:/app/config/config.yaml:ro" -v gm-data:/app/data \
    "$1" >/dev/null
  curl -sf -o /dev/null --retry 60 --retry-delay 1 --retry-all-errors "$base/health"
}

admin() { curl -sf -H "Authorization: Bearer $master" -H "$json" "$base/admin/$1" "${@:2}"; }
as_client() { curl -sf -o /dev/null -H "Authorization: Bearer $key" -H "$json" "$base/v1/$1" "${@:2}"; }
requests_recorded() { admin usage/summary | python3 -c 'import json,sys; print(json.load(sys.stdin)["total_requests"])'; }
traffic() {
  as_client chat/completions -d '{"model":"local/chat","messages":[{"role":"user","content":"made up"}]}'
  as_client embeddings -d '{"model":"local/embed","input":"made up"}'
}
wait_for_requests() {
  for _ in $(seq 60); do
    [ "$(requests_recorded)" = "$1" ] && return 0
    sleep 1
  done
  echo "FAIL: expected $1 usage rows, found $(requests_recorded)"
  return 1
}

docker network create "$net" >/dev/null
docker run -d --name gm-pg --network "$net" -e POSTGRES_PASSWORD=ci-only -e POSTGRES_DB=gomodel pgvector/pgvector:pg16 >/dev/null
docker run -d --name gm-mock --network "$net" -v "$here/mock-upstream.py:/mock.py:ro" python:3.15-slim python /mock.py >/dev/null
timeout 60 sh -c 'until docker exec gm-pg pg_isready -q -h 127.0.0.1; do sleep 1; done'

start "$old"
key=$(admin auth-keys -d '{"name":"ci-upgrade","user_path":"/keys/ci-upgrade","allowed_models":["local/chat","local/embed"]}' |
  python3 -c 'import json,sys; print(json.load(sys.stdin)["value"])')
admin rate-limits -X PUT -o /dev/null -d '{"user_path":"/keys/ci-upgrade","per_child":false,"limit_key":{"period":"minute"},"max_requests":100}'
traffic
wait_for_requests 2
echo "ok   $old wrote a key, a rate limit and 2 usage rows"

start "$new"
wait_for_requests 2
admin auth-keys | grep -q '"ci-upgrade"'
admin rate-limits | grep -q '/keys/ci-upgrade'
traffic
wait_for_requests 4
[ "$(curl -s -o /dev/null -w '%{http_code}' -H 'Authorization: Bearer sk-unknown' "$base/v1/models")" = 401 ]
echo "ok   $new read them back, accepted the old key and added 2 usage rows"
