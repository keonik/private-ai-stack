---
type: problem
summary: Where the docs disagree with the code, found 2026-12-14.
status: active
date: 2026-12-14
---
# Recurring problem: doc drift

Found 2026-12-14 at `keonik/private-ai-stack@d6d8a5b`. Fix one when you touch it, then strike it here with a dated note.

| Found | Doc | Says | The code or history says |
|---|---|---|---|
| 2026-12-14 | `docs/architecture.md` | `ollama/*` "stays wired as the Linux primary and Mac fallback" | the routes are commented out in `stack/litellm/config.yaml` since `7deb774` (2026-09-04); uncomment them on Linux |
| 2026-12-14 | `stack/litellm/config.yaml` header (line 8) | Ollama is the "fallback on Mac" | the same file's Ollama block (line 111) says it is commented out and retired on the reference Mac |
| 2026-12-14 | `stack/README.md` "Run it" | Mac setup is host Ollama plus `pull-models.sh`, then `docker compose up -d` | the router has no live Ollama route, so that path gives a router with nothing to call; the top `README.md` says to point `OMLX_BASE_URL` at your engine instead |
| 2026-12-14 | `stack/README.md` "Why these pieces" | "`mlx/chat` is wired as an optional route" | no `mlx/chat` route exists; oMLX serves the `local/*` names |
| 2026-12-14 | `stack/README.md` "Observability" | "seven small containers" and later "the six containers idle at ~1% CPU"; "All six go to one contact point" | the `obs` profile has seven services, and the alert table lists ten rules; `provisioning/alerting/rules.yml` has eleven (the README table omits "macOS reports memory pressure") |
| 2026-12-14 | `stack/README.md` "Keeping it up", `docs/roadmap.md` | `install-launchd.sh` installs user agents for backup and keepalive | since `571d1df` (2026-09-28) the jobs that serve the public run as daemons via `install-daemons.sh`; the README says so two sections later |
| 2026-12-14 | `docs/architecture.md` threat model | expose 3000 "and optionally 4000" | `stack/README.md` says don't expose :4000 or :8088 publicly; PR #1 (2026-11-15) binds every published port to loopback |
| 2026-12-14 | `stack/litellm/config.yaml` comment | cites `SLOTS.md` for what a deletion gave up | no `SLOTS.md` in this repo |

Related: [knowledge map](knowledge-map.md), [public hygiene](problem-public-hygiene.md).
