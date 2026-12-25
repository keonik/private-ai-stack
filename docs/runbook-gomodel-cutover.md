# Runbook: moving the live path from LiteLLM to GoModel

Tracked in [issue #16](https://github.com/keonik/private-ai-stack/issues/16). Why: [GoModel as the gateway](../wiki/decision-gomodel-gateway.md). Read it with the [parity evidence](../wiki/decision-gomodel-gateway.md#parity-evidence-2026-12-21).

The live path is `public reverse proxy -> LiteLLM -> oMLX`. The cutover changes one thing: the proxy's upstream, from LiteLLM to GoModel. Nothing else moves, and LiteLLM keeps running until the soak ends, so rollback is one step.

Run the blocks from the stack directory of the checkout the stack runs from, on a quiet hour (outside :55 to :10 when a batch client runs, and not while someone is using the models).

## Preconditions

All must hold. Each has a command that proves it.

1. GoModel runs this repo's config on Postgres, healthy.
   ```sh
   docker compose --profile gomodel up -d gomodel
   docker compose ps gomodel
   docker compose exec -T postgres psql -U "${POSTGRES_USER:-litellm}" -d gomodel -tAc 'select count(*) from auth_keys'
   ```
   `Up (healthy)`, and a key count of at least the live LiteLLM keys.
2. The keys match LiteLLM's live keys: `scripts/import-litellm-keys.sh` imports by hash and reports `0 new keys, N keys updated` when nothing is missing. Then every client token answers 200 on GoModel: take each token from the place its client keeps it and send `POST /v1/chat/completions` with `local/chat` and `max_tokens` 4 to `:4001`. An unknown token must answer 401.
3. `scripts/gateway-replay.py` against LiteLLM and GoModel shows status 200 on both for every route, the same captcha answers, a usage chunk and `[DONE]` on both streams, and an overhead at p50 under 100 ms.
4. A fresh backup restores: `scripts/backup.sh` writes `gomodel.sql.gz`, and a restore into a throwaway project brings back keys and usage.
5. The alerts and the gateway dashboard show GoModel's series: `up{job="gomodel"}` is 1.

## Cutover

1. Take a backup: `scripts/backup.sh`.
2. Add a second upstream snippet beside the LiteLLM one, identical except for the port and one extra header, and keep the LiteLLM snippet untouched:
   ```
   reverse_proxy 127.0.0.1:4001 {
       header_up X-Gateway-Client {client}
       header_up Host {upstream_hostport}
       import <the same upstream auth snippet LiteLLM uses>
   }
   ```
   The auth snippet injects the `infer-gateway` virtual key. GoModel holds that key by hash, so the same snippet works. `X-Gateway-Client` is recorded as a label on every usage row, so `Who used what` splits by real client, which LiteLLM never did.
3. GoModel serves `/metrics` and `/health` without a token, so the proxy's blocked-path list must include `/metrics*` (its `/admin*` entry already covers GoModel's admin API and dashboard). Check `curl -i :11435/metrics` answers 403 with a client token.
4. Point the proxy's upstream at the new snippet and reload the proxy. If the proxy reads its upstream from a symlink, that is one `ln -sf` and one reload.
5. Check within one minute:
   ```sh
   curl -s -o /dev/null -w '%{http_code}\n' localhost:11435/v1/models -H "Authorization: Bearer $CLIENT_TOKEN"
   docker compose logs --since 2m gomodel | grep -c '"status":200'
   ```
   `200`, and a rising count. Watch the 5xx alert and `gomodel_requests_total` for ten minutes.

## Rollback (one step)

Point the proxy's upstream back at the LiteLLM snippet and reload the proxy. LiteLLM never stopped, so it answers at once with the same tokens.

What a rollback leaves behind:

- Usage recorded while on GoModel stays in the `gomodel` database. LiteLLM's spend log has a gap for that period.
- A key issued on GoModel during the soak does not exist in LiteLLM. Issue every new key in both until retirement (`scripts/new-key.sh` and `scripts/new-gomodel-key.sh`), or roll back before issuing any.
- Budgets: GoModel has no lifetime budget. The `pi` key's $50 is a $50 monthly budget on `/keys/pi` in `gomodel/config.yaml`, enforced with a 429 `budget_exceeded`. Local models cost almost nothing, so neither limit is reached in practice.

## Automatic rollback

`scripts/gateway-watchdog.py` checks the public gateway every minute while armed and runs the rollback command when any of these holds:

- the gateway's health probe fails twice in a row while the same probe through LiteLLM succeeds (when both fail, the engine is the problem and a rollback would not help);
- more than 1% of the requests in the last five minutes answered 5xx (at least 20 requests);
- the same one-token chat, sent through the gateway and through LiteLLM on every check, takes more than twice as long through the gateway plus half a second, or fails through the gateway while LiteLLM answers, at three checks in a row (`WD_LATENCY_FACTOR`, `WD_LATENCY_SLACK_SECONDS`, `WD_SLOW_CHECKS`). Both probes reach the same engine, so this measures what the gateway adds and nothing else; the order alternates each check so a long prefill landing on one side does not bias every check. Client request durations are not judged: three earlier rules built on them rolled back a healthy gateway for an engine stall, a heavy chat workload and two long-prompt agent requests, each as slow through LiteLLM.
- the captcha client's error rate (status 400 and up) in the last five minutes is over twice its previous 24 hours, and at least three points above (at least 30 requests).

It reads the proxy's access log, so it needs no extra metric. Every check and every rollback is one JSON line in its state directory's `watchdog.log`. Configure it from an env file in the gitignored overlay (gateway URL, the file holding a probe token, the standby URL and token file, the access log, the state directory and `WD_ROLLBACK_CMD`, the one-step rollback above); see the top of the script for the variables.

```sh
scripts/gateway-watchdog.py --env-file local/gateway-watchdog.env --baseline
scripts/gateway-watchdog.py --env-file local/gateway-watchdog.env --arm
scripts/gateway-watchdog.py --env-file local/gateway-watchdog.env
```

The first records the pre-cutover baseline from the last 24 hours of the log, the second arms it just after the cutover, the third is the loop a login agent runs. A rollback disarms it, so it cannot flap; `--arm` re-arms it after a new cutover. Prove it once before relying on it: arm it, point its gateway probe at a dead port, and watch it roll back within two minutes.

## Soak

Seven days on GoModel with LiteLLM idle beside it. Each day:

- `gomodel_requests_total{status_code=~"5.."}` stays at zero or explained, and the 5xx alert has not fired.
- Requests per hour by client in the gateway dashboard match the usual shape (the batch client at about 340 an hour in the first minutes of each hour).
- `gomodel_usage_entries_dropped_total` stays at zero.
- GoModel's memory stays well under LiteLLM's 1.2 GiB.

Any failure that is not an oMLX failure is a rollback and a note in [the decision page](../wiki/decision-gomodel-gateway.md).

## Retire LiteLLM

After a clean soak, in one PR plus the host steps below.

On the host:

1. `scripts/backup.sh`, then export the spend log you want to keep: `pg_dump -t '"LiteLLM_SpendLogs"'` from the `litellm` database into the backup directory.
2. Move the internal callers to GoModel (below), then `docker compose stop litellm`. Keep the container and its volume for another week.
3. After that week, `docker compose rm -f litellm`. The Postgres container stays: GoModel's usage, the RAG index and Open WebUI use it.

In the PR:

- `stack/compose.yaml`: remove the `litellm` service, move the `gomodel` service off the `gomodel` profile into the default set, and point `open-webui` and `rag-ingest` at `http://gomodel:8080/v1`. Their `depends_on` follow.
- `stack/litellm/config.yaml`: delete it. A route change is then one edit in `stack/gomodel/config.yaml`, and `docker compose restart gomodel` applies it.
- `stack/observability`: remove the `litellm` Prometheus job, the `litellm_*` alert rules and dashboard panels (`overview.json` rows that read `LiteLLM_SpendLogs`), and the `LiteLLM spend (Postgres)` datasource.
- `stack/scripts`: `smoke.sh` calls `LiteLLM_SpendLogs` and `/health/liveliness`; `import-litellm-keys.sh` is deleted once no LiteLLM database is left to read; `rag_eval.py` and the `rag/` and `extract/` default URLs move to `:4001`.
- `.github/stack-smoke/` and `.agents/run.md`: the CI and validation stacks run GoModel instead.
- Docs: `stack/README.md` (the "See who called what" row, the LiteLLM passages), `wiki/decision-backends-and-model-names.md` ("LiteLLM is the only door" becomes GoModel), `wiki/decision-gomodel-gateway.md` (record the date of cutover and retirement), `wiki/problem-model-retirement.md`, and `wiki/index.md`. Update the `LITELLM_*` variable names in a separate later change: renaming them breaks every existing `.env`.

## Consumers of LiteLLM's spend log and metrics

| Consumer | Reads | After the move |
|---|---|---|
| Grafana overview, "History and spend" row | `LiteLLM_SpendLogs` | The gateway dashboard's "History and usage" row reads GoModel's `usage` table in the `gomodel` database. The old row is deleted at retirement. |
| Grafana overview and alerts | `litellm_*` metrics | The gateway dashboard and the `gomodel_*` alerts already exist (#17). |
| `scripts/smoke.sh` | `LiteLLM_SpendLogs` row count | Changed at retirement to read `/admin/usage/summary`. |
| The voice demo | `/model/info`, through the public proxy | Already falls back to `/v1/models`, because the proxy blocks `/model/*`. No change. |
| The meter that feeds GoModel's per-model pricing (meterd) | GoModel already | Nothing to move. Its prices live in GoModel's own store, now the `gomodel` database, so the backup covers them. |

Time to first token and seconds per output token have no GoModel metric. If either is needed after the move, it is a GoModel feature request or a proxy-side measurement, not a reason to keep LiteLLM.
