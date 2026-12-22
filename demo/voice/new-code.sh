#!/usr/bin/env bash
set -euo pipefail
ENV_FILE=${DEMO_ENV_FILE:-$HOME/.config/deployer/env/voice-demo.env}
DEPLOYER=${DEPLOYER:-$HOME/private-ai-stack/stack/deployer/deployer.py}
SITE=${DEMO_URL:-<set DEMO_URL>}

current() { (grep -E '^DEMO_PASSES=' "$ENV_FILE" 2>/dev/null || true) | head -1 | cut -d= -f2-; }
without() { (current | tr ',' '\n' | grep -v -E "^$1:" || true) | grep -v '^$' | paste -sd, -; }
write() {
  local tmp; tmp=$(mktemp)
  grep -v -E '^DEMO_PASSES=' "$ENV_FILE" > "$tmp" || true
  echo "DEMO_PASSES=$1" >> "$tmp"
  install -m 600 "$tmp" "$ENV_FILE"; rm -f "$tmp"
}
deploy() { /usr/bin/python3 "$DEPLOYER" deploy voice-demo >/dev/null && echo "  live on $SITE"; }

case "${1:-}" in
  --list|-l)
    echo "codes in $ENV_FILE:"
    current | tr ',' '\n' | awk -F: 'NF==2 {printf "  %-12s %s…\n", $1, substr($2,1,4)}'
    exit 0 ;;
  --revoke|-r)
    name=${2:?which code?}
    left=$(without "$name")
    write "$left"; echo "revoked $name"; deploy; exit 0 ;;
  "" ) sed -n '3,9p' "$0" | sed 's/^# \{0,1\}//'; exit 2 ;;
esac

name=$(echo "$1" | tr -cd 'A-Za-z0-9_-')
[ -n "$name" ] || { echo "a name is needed, e.g. ./new-code.sh alex"; exit 2; }
code=${2:-$(LC_ALL=C tr -dc 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789' < /dev/urandom 2>/dev/null | head -c 8 || true)}
existing=$(without "$name")
write "$(echo "$existing,$name:$code" | sed 's/^,//')"
echo "code for $name:"
echo
echo "    ${code:0:4}-${code:4:4}"
echo
echo "  they can type it into \"have a code?\" on $SITE"
echo "  or open $SITE/?pass=$code"
deploy
