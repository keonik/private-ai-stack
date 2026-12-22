---
type: problem
summary: "Dependency fixes waiting on upstream, and the workarounds to remove when they land."
status: active
date: 2026-12-21
---
# Recurring problem: dependency holds

Checked on every security run by the `dependencies` skill. Add a row in the same PR that adds a workaround or
accepts an unfixed finding. When a hold clears, the PR that removes the workaround moves its row to Cleared with
the date and PR.

## Open
| Hold | Since | Why | Check | When it clears |
| --- | --- | --- | --- | --- |
| `prom/blackbox-exporter:v0.29.1`: Go `stdlib` and `golang.org/x/net` HIGH findings | 2026-12-21 | The build with fewer findings is a 0.x minor (v0.30.0), which a safe-path run escalates; v0.30.0 still has 6 | `trivy image --image-src remote --platform linux/amd64 --severity HIGH,CRITICAL --ignore-unfixed prom/blackbox-exporter:v0.30.0` | Nothing to remove; a person bumps the tag in `stack/compose.yaml` once a release scans clean |
| `grafana/loki:3.7.11`, `prom/prometheus:v3.17.0`, `grafana/alloy:v1.22.1`, `grafana/grafana:12.4.17`: Go `stdlib` and `golang.org/x/net` HIGH findings in the upstream binaries | 2026-12-21 | Newest tags of each line still ship the old Go toolchain | `trivy image --image-src remote --platform linux/amd64 --severity HIGH,CRITICAL --ignore-unfixed <image>` | Nothing to remove; rescan, then bump the tag |
| `pgvector/pgvector:pg16`: Debian glibc and zstd HIGH findings, plus `gosu` | 2026-12-21 | A floating tag; the fix arrives when upstream rebuilds | `trivy image --image-src remote --platform linux/amd64 --severity HIGH,CRITICAL --ignore-unfixed pgvector/pgvector:pg16` | Nothing to remove; rescan |
| `open-webui:v0.14.3`: Python `torch`, `transformers`, `cryptography`, `pyarrow`, `filelock`, `fsspec` | 2026-12-21 | Pinned inside the upstream image | `trivy image --image-src remote --platform linux/amd64 --severity HIGH,CRITICAL --ignore-unfixed ghcr.io/open-webui/open-webui:v0.14.3` | Nothing to remove; rescan on each Open WebUI release |

## Cleared
| Hold | Cleared | By |
| --- | --- | --- |
