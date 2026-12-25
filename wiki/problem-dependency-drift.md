---
type: problem
summary: Floating tags, cached base images and the sweeps that pin them.
status: active
date: 2026-12-14
---
# Recurring problem: dependency and image drift

What has drifted, and the fix that landed, as of `keonik/private-ai-stack@a2e2ad9`.

- **Floating image tags.** `litellm:main-stable` moved 1.99.1 to 1.112.0 on a plain pull; PR #5 (2026-12-13) pinned `v1.112.0`. Open WebUI (`:main`) and Ollama (`:latest`) were pinned in PR #10 (2026-12-14). Pin every image; upgrade on purpose.
- **Cached base images.** The deployer's `docker build` reused stale local bases, so patches never arrived; PR #6 (2026-12-13) builds with `--pull`. A build now fails, and the old version keeps serving, if the registry is down.
- **Security audits find old images.** PR #2 (2026-11-28, trivy) cut HIGH/CRITICAL from 51-156 per image to 0-2. Grafana 11 to 12 migrates its volume in place: snapshot first. pgvector was left alone (collation risk).
- **Sweeps.** Dependency updates arrive as one issue plus one sweep PR with a per-package risk table: #3/#4 (2026-12-01, merged), #7/#8 (2026-12-13, open on 2026-12-14). PR #4 added the tests each bump needed, and `voice-web.yml` compares screenshots with `main` on dependency branches.

Traps recorded in those PRs:

- FastAPI 0.132+ rejects JSON without a Content-Type; the three apps set `strict_content_type=False` and test it (PR #4, `00e0ad7`).
- onnxruntime has no cp315 wheels, so the voice image stays on `python:3.14-slim` while rag-ingest is on 3.15 (PR #4, PR #8).
- laya-mlx bumps must keep `stack/laya/calibration.json` valid; PR #4 and #8 checked probabilities are identical.
- Grafana 13 is a stateful major and gets its own PR with a backup step (PR #8, 2026-12-13).

Related: [knowledge map](knowledge-map.md).
