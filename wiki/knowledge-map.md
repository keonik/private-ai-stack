# Where knowledge lives

Checked 2026-12-14 at `keonik/private-ai-stack@a2e2ad9`. `AGENTS.md` was added 2026-12-15. ADRs (`docs/adr/`, added 2026-12-19) record the hard-to-reverse code decisions of the voice demo, the host watchdogs, the deployer and reasoning flags; `bun scripts/adrs.ts <paths>` lists those governing a file. The repo has no `.claude/skills`. Most reasoning lives in `stack/README.md` (about 580 lines) and in commit bodies; PRs start at #1 (2026-11-15), so everything before that is in commits only.

## By document

| Question | Read |
|---|---|
| What each subproject is and how far it got | `README.md` (status column), `docs/roadmap.md` |
| How the pieces connect, ports, threat model | `docs/architecture.md` (but see [doc drift](problem-doc-drift.md)) |
| Running, day-2 tasks, hardening, observability, launchd | `stack/README.md` |
| Regulated data (PHI) additions | `docs/phi-pattern.md` |
| Push-to-deploy for other apps on the machine | `stack/deployer/README.md` |
| Typed decisions service (laya) and its calibration | `stack/laya/README.md`, commit `cb344c4` |
| Voice demo: turn-taking, VAD, interruption | `demo/voice/README.md`, commits 2026-09-11 to 2026-09-18 |
| RAG eval numbers | `rag/README.md`, `rag/eval/results*.json`; retrieval on forms in `stack/README.md` "Retrieval evaluation" |
| Extraction and fine-tune results | `extract/README.md`, `finetune/README.md` |
| Why a model route exists or was retired | comments in `stack/litellm/config.yaml`, then [model retirement](problem-model-retirement.md) |
| What a dependency bump touched | PR #4 and #8 bodies (a per-package risk table each) |
| Write-ups | `docs/writeups/` (one done, two TODO as of 2026-12-14) |
| Open work (2026-12-14) | issue #7 and PR #8 (dependency sweep 2026-12-13) |

## By area

| Area | Where it is (`@a2e2ad9`) | History |
|---|---|---|
| Router, model names | `stack/litellm/config.yaml` | `24bc92f`, `c1e61ab`, `544a613`, `69aaee2`; [decision](decision-backends-and-model-names.md) |
| Compose, ports | `stack/compose.yaml` | PR #1 (loopback binds), PR #5, #10 (pinned tags) |
| rag-ingest | `stack/rag-ingest/app.py`, `test_app.py` | `c74e79a` (500-PDF scaling), `7843de0` (deletes, ACL), PR #4 (tests) |
| Observability, alerts | `stack/observability/`; edit `grafana/build_*.py`, not the generated JSON/YAML | `989b1c1`, `731c7f8`, `530e7ac`, `d865388` |
| launchd jobs | `stack/launchd/`, `stack/scripts/install-daemons.sh`, `install-launchd.sh` | `394c79b`, `8960d46`; [host outages](problem-host-outages.md) |
| colima watchdog | `stack/scripts/colima-doctor.sh` | `0aa84fe`, `9566811` |
| Deployer | `stack/deployer/deployer.py` | `0a81ddd`, PR #6 (`--pull`) |
| laya | `stack/laya/` | `cb344c4`; CI `laya-model.yml` on Apple silicon |
| Voice demo | `demo/voice/` | PR #4 (tests), PR #9 (non-root) |
| CI | `.github/workflows/` | `python-check` on every push; `stack-smoke`, `voice-web`, `laya-model` only on their paths |

Related: [doc drift](problem-doc-drift.md).
