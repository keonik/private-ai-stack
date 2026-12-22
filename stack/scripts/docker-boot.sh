#!/usr/bin/env bash
set -uo pipefail
cd "$(dirname "$0")/.."
say() { echo "$(date -u +%FT%TZ) docker-boot: $*"; }

if ! docker info >/dev/null 2>&1; then
  if command -v colima >/dev/null 2>&1; then
    say "engine down, starting colima"
    colima start 2>&1 | tail -n 3
  else
    say "engine down and no colima on PATH (Docker Desktop? start it manually)"
  fi
  for i in $(seq 1 60); do
    docker info >/dev/null 2>&1 && break
    sleep 5
  done
fi

if ! docker info >/dev/null 2>&1; then
  say "engine still unreachable, giving up"
  exit 1
fi
say "engine up, starting the stack"
docker compose up -d --remove-orphans 2>&1 | tail -n 5
