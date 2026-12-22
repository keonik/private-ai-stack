---
type: decision
summary: "Observability signals: which alerts count what, how memory is measured on macOS, and how overlays stay out of the repo."
status: active
date: 2026-12-19
---
# Decision: what the alerts and exporters measure

Recorded from comments deleted from `stack/observability/` at `keonik/private-ai-stack@68e8770`.

## Alerts (`grafana/build_alerts.py`)

- **Model request failures count server-side failures only** (5xx: the engine errored, timed out or was unreachable). 4xx is the caller's problem (a model name that no longer exists, a bad request, a bad key) and paged every 4 minutes for days after models were deleted on 2026-12-05 while the voice demo kept warming one of them. See [model retirement](problem-model-retirement.md).
- **Swap *in use* is the wrong signal.** macOS leaves pages in the swapfile long after the pressure is gone (measured draining at 0.4 GB every two hours), so a one-off squeeze would page someone for days about a machine that is fine. What matters is swapping happening now, and what macOS itself says about memory pressure.
- **Retired rule `pas-voice-warm`** alerted on the demo's own keep-warm loop, a health check rather than real traffic.
- **Local rules** live outside this repo (see [public hygiene](problem-public-hygiene.md)): an `alerts_*_local.py` in `stack/local/` (gitignored) writes its own `rules-*.yml` next to the generated one. Grafana provisions every file in the alerting directory, so nothing private is committed to be paged about.

## Host metrics (`host-metrics/exporter.py`)

- **Memory used follows Activity Monitor**: app + wired + compressed, with cache counted separately. macOS keeps almost all RAM occupied by file cache, so "total minus free" is useless for alerting.
- **Pressure level**: 1 normal, 2 warning, 4 critical (the macOS memory-pressure sysctl values).
- **The exporter binds to loopback by default.** Colima containers still reach it via `host.docker.internal`.
