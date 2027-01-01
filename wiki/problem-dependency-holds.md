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
| `grafana/loki:3.7.11`, `prom/prometheus:v3.17.0`, `grafana/alloy:v1.23.0`: Go `golang.org/x/net` HIGH findings, plus `stdlib` in Loki and Prometheus | 2026-12-21 | Newest tags of each line still ship the old module | `trivy image --image-src remote --platform linux/amd64 --severity HIGH,CRITICAL --ignore-unfixed <image>` | Nothing to remove; rescan, then bump the tag |
| `grafana/grafana:12.4.18`: Alpine `busybox` and `openssl`, Go `grafana/tempo` HIGH findings | 2026-12-28 | Newest 12.4 tag; the fix arrives when upstream rebuilds | `trivy image --image-src remote --platform linux/amd64 --severity HIGH,CRITICAL --ignore-unfixed <image>` | Nothing to remove; rescan, then bump the tag |
| `grafana/alloy:v1.23.0`, `ollama/ollama:0.40.26`: Ubuntu `login` and `passwd` HIGH findings | 2026-12-28 | The newest tag of each still carries them (0.40.26 has the same findings as 0.40.25) | `trivy image --image-src remote --platform linux/amd64 --severity HIGH,CRITICAL --ignore-unfixed <image>` | Nothing to remove; rescan, then bump the tag |
| `pgvector/pgvector:pg16`: Debian glibc, zstd and shadow HIGH findings, plus `gosu` | 2026-12-21 | A floating tag; the fix arrives when upstream rebuilds | `trivy image --image-src remote --platform linux/amd64 --severity HIGH,CRITICAL --ignore-unfixed pgvector/pgvector:pg16` | Nothing to remove; rescan |
| `open-webui:v0.14.3`: Python `torch`, `transformers`, `cryptography`, `pyarrow`, `filelock`, `fsspec`, `pypdf`, and Debian `shadow` | 2026-12-21 | Pinned inside the upstream image | `trivy image --image-src remote --platform linux/amd64 --severity HIGH,CRITICAL --ignore-unfixed ghcr.io/open-webui/open-webui:v0.14.3` | Nothing to remove; rescan on each Open WebUI release |
| `python:3.14-slim`, `python:3.15-slim` and the images built on them: `setuptools` 70.3.0 (CVE-2025-47273) | 2026-12-28 | Reported by the scan, but `import setuptools` fails in the built voice image and in `python:3.15-slim`, so there is no package to upgrade | `trivy image --image-src remote --platform linux/amd64 --severity HIGH,CRITICAL --ignore-unfixed <image>` | Nothing to remove; rescan |
| `node:26-slim`: `tar` 7.5.22 inside the bundled npm | 2026-12-28 | Only in the voice image's build stage, which does not ship | `trivy image --image-src remote --platform linux/amd64 --severity HIGH,CRITICAL --ignore-unfixed <image>` | Nothing to remove; rescan |
| `ghcr.io/berriai/litellm:v1.112.9` in `gateway-bench/bench.py`: the findings the stack's pin no longer has | 2026-12-28 | The published results were measured on this version; the benchmark runs by hand against a mock upstream | `grep litellm: gateway-bench/bench.py` | A person bumps the pin when the benchmark is next re-run |
| `enterpilot/gomodel:0.2.14` in `gateway-bench/bench.py`: behind the stack's pin | 2027-01-01 | The published results were measured on this version | `grep gomodel: gateway-bench/bench.py` | A person bumps the pin when the benchmark is next re-run |
| `pillow` 13.0.0 (CVE-2026-137940), installed by `rag`'s `eval` extra | 2026-12-28 | No fixed release; this repo does not call `ImageMath` | `gh api '/advisories?cve_id=CVE-2026-137940' --jq '.[].vulnerabilities[].first_patched_version'` | Nothing to remove; a fresh install takes the fixed release |

## Cleared
| Hold | Cleared | By |
| --- | --- | --- |
