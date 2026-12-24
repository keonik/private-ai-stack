# Install, build, test, run

How to prove a change, dependency bumps included. Every command runs from the repo root of a **fresh worktree**,
never the checkout a live stack runs from. Don't use `make up`, `make down` or `make check` for this: they act on the
default project name and ports. Setup for real use is in [`stack/README.md`](../stack/README.md).

Run one copy at a time: container names and ports are fixed. Paste each block whole.

Needs `uv`, Docker with Compose, and Node 26 (what CI uses).

## Python (`rag`, `extract`, `stack/rag-ingest`, `stack/laya`)

```sh
python3 -m compileall -q rag/src extract/src finetune/scripts stack/rag-ingest
(cd rag && uv venv && uv pip install -e . && .venv/bin/privrag --help >/dev/null)
(cd extract && uv venv && uv pip install -e . && .venv/bin/python -c "import privextract.app")
(cd stack/rag-ingest && uv venv -p 3.15 && uv pip install -r requirements.txt && .venv/bin/python test_app.py)
# Apple silicon only; downloads the real checkpoint. Elsewhere use the laya line in python-check.yml.
(cd stack/laya && uv venv && uv pip install -r requirements.txt httpx && LAYA_REQUIRE_MODEL=1 .venv/bin/python test_app.py)
for f in $(git ls-files '*.sh'); do bash -n "$f" || echo "FAIL $f"; done
```

Works when both test files print `all checks passed`, the rest exit 0 and no `FAIL` line shows. `finetune/` has
no automated test.

## Voice demo (`demo/voice`)

```sh
(
set -e
(cd demo/voice/web && npm ci --ignore-scripts && npm run test:browsers && npm run lint && npm run check && npm run build)  # lint and check need bun 1.5+ on PATH
main=$(mktemp -d) && git archive origin/main demo/voice | tar x -C "$main"
docker build --pull -t deps-voice demo/voice
docker build --pull -t deps-voice-main "$main/demo/voice"
for img in "18085 deps-voice" "18086 deps-voice-main"; do
  docker run -d --name "${img#* }" -p "127.0.0.1:${img% *}:8080" \
    -e INFER_BASE_URL=http://127.0.0.1:9 -e DEMO_PASSES=ci:CI-TEST-CODE "${img#* }"
  curl -sf --retry 30 --retry-delay 2 --retry-all-errors "localhost:${img% *}/api/health"
done
docker run --rm -v "$PWD/demo/voice/api_test.py:/app/api_test.py:ro" \
  -v "$PWD/demo/voice/web/tests/fixtures:/fixtures:ro" --entrypoint python deps-voice api_test.py
(cd demo/voice/web && APP_CODE=CI-TEST-CODE APP_URL=http://localhost:18085 BASE_URL=http://localhost:18086 \
  npm test -- tests/ui.spec.ts tests/turn.spec.ts tests/focus.spec.ts tests/visual.spec.ts \
  --grep-invert "typed message is answered")
docker rm -f deps-voice deps-voice-main && docker rmi deps-voice deps-voice-main
)
```

Works when `api_test.py` prints `all checks passed` and no browser test fails or is skipped; the visual tests compare
pixels with main. Lint prints warnings but must exit 0. On a PR from a `chore/deps-*` branch, `voice-web.yml`
makes the same comparison when `demo/voice/` changes. After a failure, run the last command by hand.

Not run: `conversation.spec.ts` and "a typed message is answered". They need live speech and chat models.

## Gateway rebuild (`gateway-rs`, `gateway-blood`, `gateway-bench`)

```sh
(cd gateway-rs && cargo test --locked && cargo build --release --locked)
(cd gateway-bench/tool && cargo build --release --locked)
(cd gateway-blood && blood build gateway.main --lto=full -o target-gateway)  # Blood 0.0.19
python3 -I gateway-bench/parity.py gateway-rs/target/release/gateway
python3 -I gateway-bench/parity.py gateway-blood/target-gateway && rm gateway-blood/target-gateway
```

Works when both print `all checks passed`. The benchmark is in [`gateway-bench/README.md`](../gateway-bench/README.md).

## Compose stack (`stack`)

A throwaway project with its own name, ports, secrets and volumes, on CPU with tiny models. Prefer a machine with no
live stack: `alloy` reads every container's logs (into this project's own Loki), and a live `docker-stats` would count
these containers.

```sh
(
set -e
cd stack
test ! -e .env   # an existing .env means this is not a fresh worktree
cp -n .env.example .env
for k in POSTGRES_PASSWORD LITELLM_MASTER_KEY WEBUI_SECRET_KEY GRAFANA_PASSWORD; do
  echo "$k=sk-$(openssl rand -hex 16)"
done >> .env
printf '%s\n' OLLAMA_BASE_URL=http://ollama:11434 WEBUI_PORT=13000 LITELLM_PORT=14000 RAG_PORT=18088 \
  GRAFANA_PORT=13001 PROMETHEUS_PORT=19090 DOCKER_STATS_PROJECT=deps-smoke >> .env
mkdir -p data/inbox && cp ../rag/corpus/*.txt data/inbox/
echo 'services: { ollama: { ports: !reset [] } }' > data/no-port.yaml
# Linux only: sudo chown -R 10001 data
export COMPOSE_PROJECT_NAME=deps-smoke COMPOSE_PROFILES=linux,obs
export COMPOSE_FILE=compose.yaml:../.github/stack-smoke/compose.ci.yaml:data/no-port.yaml
docker compose config -q
docker compose up -d --wait ollama
for i in $(seq 30); do docker compose exec -T ollama ollama list >/dev/null 2>&1 && break; sleep 2; done
docker compose exec -T ollama ollama pull nomic-embed-text
docker compose exec -T ollama ollama pull qwen3:0.6b
docker compose up -d --build --wait --wait-timeout 600
./scripts/smoke.sh || echo "smoke failed, see below"

# Observability profile, which CI never starts
. ./.env
curl -s "localhost:$PROMETHEUS_PORT/api/v1/targets" | python3 -c 'import json, sys
for t in json.load(sys.stdin)["data"]["activeTargets"]: print(t["labels"]["job"], t["health"])'
for d in prom loki spend; do
  curl -s -u "$GRAFANA_USER:$GRAFANA_PASSWORD" "localhost:$GRAFANA_PORT/api/datasources/uid/$d/health"; echo
done
)
```

Works when `up --wait` exits 0, smoke prints `SMOKE: PASS`, the three data sources report `OK`, and the targets
`docker`, `grafana`, `loki`, `prometheus` and `rag-ingest` are `up`. `litellm` is `down` because the CI
config has no metrics callback. Ignore `host` and `voice-demo`: they run outside the stack.

Smoke's "grounded answer" step asks a 0.6B model on CPU. It is flaky in CI, and has only been seen to time out in
Docker on a Mac (2026-12-15). If only that step fails, let `stack-smoke.yml` on the PR decide, and re-run it once.

Clean up, also after a failure:

```sh
(cd stack && COMPOSE_FILE=compose.yaml:../.github/stack-smoke/compose.ci.yaml COMPOSE_PROFILES=linux,obs \
  docker compose -p deps-smoke down -v --rmi local)
```

Then remove the worktree, which holds the throwaway `.env` and `data/`. The pulled third-party images stay.

No check covers upgrading existing data (the volumes start empty), the host-side jobs in `stack/launchd/` and
`stack/deployer/`, or the real engines in `stack/litellm/config.yaml`.
