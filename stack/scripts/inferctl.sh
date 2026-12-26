#!/bin/bash
set -euo pipefail

GW_LABEL="dev.private-ai-stack.infer-gateway"
UID_="$(id -u)"
ENGINE_LABEL="dev.private-ai-stack.omlx"
GW="http://127.0.0.1:11435"
OMLX="http://127.0.0.1:8002"
GOMODEL="${GOMODEL_URL:-http://127.0.0.1:4001}"
STACK_ENV="${INFER_STACK_ENV:-$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)/.env}"

omlx_key() {
  python3 -c "import json;print(json.load(open('$HOME/.omlx/settings.json'))['auth']['api_key'] or '')" 2>/dev/null || echo ""
}
oc() { curl -s -H "Authorization: Bearer $(omlx_key)" "$@"; }

gomodel_key() { sed -n 's/^LITELLM_MASTER_KEY=//p' "$STACK_ENV" 2>/dev/null | head -1 | tr -d "\"' " || true; }

count_ids() { python3 -c "import sys,json
try: print(len(json.load(sys.stdin).get('data',[])))
except Exception: print('?')"; }

listening_pids() { { lsof -nP -iTCP:"$1" -sTCP:LISTEN -t 2>/dev/null || true; } | sort -u; }
engine_pid() { listening_pids 8002 | head -1; }
models() { { oc --max-time 5 "$OMLX/v1/models" 2>/dev/null || true; } | count_ids; }

http_code() { curl -s -o /dev/null -w '%{http_code}' --max-time 5 "$@" 2>/dev/null || true; }

gomodel_status() {
  local health key code body n="?"
  health=$(http_code "$GOMODEL/health")
  key=$(gomodel_key)
  if [ -n "$key" ]; then
    body=$(mktemp)
    code=$(curl -s -o "$body" -w '%{http_code}' --max-time 5 -K - "$GOMODEL/v1/models" 2>/dev/null <<<"header = \"Authorization: Bearer $key\"" || true)
    [ "$code" = 200 ] && n=$(count_ids <"$body")
    rm -f "$body"
    echo "gomodel : health=HTTP ${health:-000}  models=$n (HTTP ${code:-000}, master key from $STACK_ENV)"
  else
    echo "gomodel : health=HTTP ${health:-000}  models=? (no LITELLM_MASTER_KEY in $STACK_ENV)"
  fi
}

wait_up() {
  for _ in $(seq 1 40); do
    [ "$(http_code --max-time 3 "$OMLX/health")" = "200" ] && return 0
    sleep 3
  done
  echo "  ! oMLX did not come up" >&2; return 1
}

engine_restart() {
  local old new
  launchctl print "system/$ENGINE_LABEL" >/dev/null 2>&1 || { echo "! $ENGINE_LABEL is not loaded" >&2; return 1; }
  old=$(engine_pid)
  [ -z "$old" ] || kill "$old"
  for _ in $(seq 1 60); do
    sleep 1
    new=$(engine_pid)
    [ -n "$new" ] && [ "$new" != "$old" ] && return 0
  done
  echo "! engine did not restart; check: launchctl print system/$ENGINE_LABEL" >&2
  return 1
}

restart() {
  echo "==> restarting engine + gateway"
  engine_restart
  wait_up
  reload
  echo "  models=$(models)"
}

gw_pid() { { pgrep -f "caddy-rl run --config $HOME/.config/infer-gateway/Caddyfile" || true; } | head -1; }
reload() {
  local old new
  old=$(gw_pid)
  [ -n "$old" ] || { echo "! gateway not running; check: sudo launchctl print system/$GW_LABEL" >&2; return 1; }
  kill "$old"
  for _ in $(seq 1 40); do
    sleep 0.5
    new=$(gw_pid)
    if [ -n "$new" ] && [ "$new" != "$old" ] && curl -s -o /dev/null --max-time 1 "$GW/"; then
      echo "  gateway reloaded (pid $new)"; return 0
    fi
  done
  echo "! gateway did not come back in 20s; check: sudo launchctl print system/$GW_LABEL" >&2
  return 1
}

status() {
  local gwcode omhealth omopen epid edesc host
  gwcode=$(http_code "$GW/v1/models")
  omhealth=$(http_code "$OMLX/health")
  omopen=$(http_code "$OMLX/v1/models")
  epid=$(engine_pid)
  if [ -n "$epid" ]; then edesc="pid=$epid"; else edesc="not running"; fi
  echo "engine  : $edesc  models=$(models)  health=HTTP ${omhealth:-000}  ($ENGINE_LABEL)"
  echo "          direct /v1 without key=HTTP ${omopen:-000} $([ "$omopen" = 401 ] && echo '(engine enforces its own key)' || echo '(!! CHECK - engine should refuse)')"
  echo "gateway : pid=$(gw_pid) ($GW_LABEL)  unauth-probe=HTTP ${gwcode:-000} $([ "$gwcode" = 401 ] && echo '(auth enforced)' || echo '(!! CHECK)')"
  gomodel_status
  host=$(python3 -c "import json;print(json.load(open('$HOME/.omlx/settings.json'))['server']['host'])" 2>/dev/null || echo '?')
  if [ "$host" = "127.0.0.1" ]; then
    echo "bind    : $host (loopback only)"
  else
    echo "bind    : $host  !! NOT LOOPBACK-ONLY - engine may be reachable off-box."
    echo "          fix: set server.host to 127.0.0.1 in ~/.omlx/settings.json, then inferctl restart"
  fi
  if [ -f "$HOME/.omlx/watchdog-disabled" ]; then
    echo "watchdog: DISABLED by sentinel ~/.omlx/watchdog-disabled"
  elif launchctl print "gui/$UID_/local.infer-watchdog" >/dev/null 2>&1; then
    echo "watchdog: loaded, every 60s  $(tail -1 "$HOME/Library/Logs/infer/watchdog.log" 2>/dev/null | sed 's/^/last: /')"
  else
    echo "watchdog: !! not loaded - a hung engine will stay down"
  fi
  if pgrep -f "oMLX.app/Contents/MacOS/oMLX" >/dev/null 2>&1; then echo "app     : !! oMLX.app is open and may fight the daemon for :8002"; fi
  echo
  echo "listeners:"
  { lsof -nP -iTCP:11435 -iTCP:8002 -iTCP:4001 -sTCP:LISTEN 2>/dev/null || true; } | awk 'NR>1 {printf "  %-10s %s\n", $1, $9}'
  echo
  echo "keys:"
  { infer-key list 2>/dev/null || true; } | tail -n +2 | sed 's/^/  /'
}

case "${1:-status}" in
  restart) restart ;;
  reload)  reload ;;
  status)  status ;;

  models)
    oc --max-time 10 "$OMLX/v1/models" | python3 -c "
import sys,json
for m in json.load(sys.stdin).get('data',[]):
    print('  %-24s max_len=%s' % (m['id'], m.get('max_model_len','?')))"
    ;;

  logs)
    tail -n "${2:-40}" "$HOME/.omlx/logs/server.log" 2>/dev/null \
      || tail -n "${2:-40}" "$HOME/Library/Logs/omlx/omlx.log" 2>/dev/null \
      || echo "no engine log yet"
    ;;

  *) echo "usage: inferctl {status|restart|reload|models|logs [n]}" >&2; exit 1 ;;
esac
