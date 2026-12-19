#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
STACK=$PWD; DEST=$HOME/Library/LaunchAgents; UID_=$(id -u)
for f in launchd/*.plist local/launchd/*.plist; do
  [ -e "$f" ] || continue
  label=$(basename "$f" .plist)
  launchctl bootout "gui/$UID_/$label" 2>/dev/null || true
  if [ "${1:-}" = remove ]; then rm -f "$DEST/$label.plist"; echo "removed $label"; continue; fi
  sed -e "s|__STACK__|$STACK|g" -e "s|__HOME__|$HOME|g" "$f" > "$DEST/$label.plist"
  launchctl bootstrap "gui/$UID_" "$DEST/$label.plist"
  echo "installed $label"
done
[ "${1:-}" = remove ] || launchctl list | grep private-ai-stack
