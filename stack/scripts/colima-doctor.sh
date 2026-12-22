#!/usr/bin/env bash
set -uo pipefail
cd "$(dirname "$0")/.."

STATE=${COLIMA_DOCTOR_STATE:-$HOME/.local/state/private-ai-stack}
COOLDOWN=${COLIMA_DOCTOR_COOLDOWN:-1800}
MIN_PORTS=${COLIMA_DOCTOR_MIN_PORTS:-2}
mkdir -p "$STATE"
LAST=$STATE/colima-doctor.last
DRY=${COLIMA_DOCTOR_DRY:-0}
CHECK_ONLY=0
[ "${1:-}" = "--check" ] && CHECK_ONLY=1

NTFY=${NTFY_URL-$(sed -n 's/^NTFY_URL=//p' .env 2>/dev/null | head -1 | sed 's/#.*//' | tr -d " \"'")}
say() { echo "$(date -u +%FT%TZ) colima-doctor: $1"; }
notify() {
  say "$2"
  [ -n "$NTFY" ] && curl -s -m 10 -A colima-doctor/1.0 -H "Title: $1" -H "Priority: ${3:-default}" -H "Tags: whale" -d "$2" "$NTFY" >/dev/null
}

diagnose() {
  [ -n "${COLIMA_DOCTOR_FORCE:-}" ] && { echo "$COLIMA_DOCTOR_FORCE"; return; }
  docker info >/dev/null 2>&1 || { echo "the host cannot reach docker.sock"; return; }
  local ports dead=0 total=0 p
  ports=$(docker ps --format '{{.Ports}}' 2>/dev/null | grep -oE '(127\.0\.0\.1|0\.0\.0\.0):[0-9]+' | cut -d: -f2 | sort -un)
  for p in $ports; do
    total=$((total + 1))
    nc -z -G 2 127.0.0.1 "$p" >/dev/null 2>&1 || dead=$((dead + 1))
  done
  [ "$total" -ge "$MIN_PORTS" ] && [ "$dead" = "$total" ] && echo "all $total published ports refuse connections from the host"
}

STATUS=$(colima status 2>&1)
case "$STATUS" in
  *"colima is running"*) ;;
  *) [ "$CHECK_ONLY" = 1 ] && say "colima is not running; nothing to do"; exit 0 ;;
esac

BROKEN=$(diagnose)
if [ -n "$BROKEN" ] && [ "$CHECK_ONLY" = 0 ]; then
  sleep 5
  BROKEN=$(diagnose)
fi
if [ -z "$BROKEN" ]; then
  [ "$CHECK_ONLY" = 1 ] && say "healthy: docker.sock answers and published ports accept connections"
  exit 0
fi
if [ "$CHECK_ONLY" = 1 ]; then
  say "BROKEN: $BROKEN"
  exit 1
fi

now=$(date +%s); last=$(cat "$LAST" 2>/dev/null || echo 0)
if [ $((now - last)) -lt "$COOLDOWN" ]; then
  notify "colima still broken" "$BROKEN — last restart $(( (now - last) / 60 )) min ago, inside the ${COOLDOWN}s cooldown. Needs a person." high
  exit 1
fi

WERE=$(colima ssh -- docker ps --format '{{.Names}}' 2>/dev/null | tr '\n' ' ')
notify "colima restarting" "$BROKEN. Restarting colima; services will be down for about a minute." high
[ "$DRY" = 1 ] && { say "dry run: would restart colima, then restore: $WERE"; exit 0; }

echo "$now" > "$LAST"
unset COLIMA_DOCTOR_FORCE
colima restart 2>&1 | tail -3
for _ in $(seq 1 60); do docker info >/dev/null 2>&1 && break; sleep 2; done

docker compose up -d --remove-orphans 2>&1 | tail -3
for c in $WERE; do
  [ "$(docker inspect -f '{{.State.Running}}' "$c" 2>/dev/null)" = true ] || { say "starting $c"; docker start "$c" >/dev/null 2>&1; }
done
[ -x /usr/bin/python3 ] && /usr/bin/python3 deployer/deployer.py tick 2>&1 | tail -2

sleep 5
AFTER=$(diagnose)
if [ -z "$AFTER" ]; then
  notify "colima recovered" "Restarted and the host can reach containers again. Restored: ${WERE:-nothing}"
else
  notify "colima restart did not fix it" "$AFTER — needs a person." urgent
  exit 1
fi
