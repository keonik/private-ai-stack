# Deps units

Mode: safe-path
Validation: see .agents/run.md

## Risk tiers
- Tier 0: ai (`demo/voice/web` imports only its types, so there is no model behaviour to evaluate)
- Tier 3: laya-mlx (its probabilities must match the old version's, or `stack/laya/calibration.json` is stale)

## Exceptions
- `demo/voice/web/package-lock.json`: npm, which the skill has no reference for. In that folder, survey with
  `npm outdated`, audit with `npm audit`, update a direct package with `npm install <pkg>@^<version>` (add `-D` for a
  dev dependency) and a transitive one with `npm update <pkg>`. Then `npm ci --ignore-scripts` must pass. Never
  `npm audit fix --force`: it crosses majors.
- `stack/rag-ingest/requirements.txt`, `stack/laya/requirements.txt` and the `pip install` line in
  `demo/voice/Dockerfile`: exact pip pins with no lockfile, which the skill has no reference for. Update by editing
  the pin; `fastapi`, `uvicorn` and `httpx` move together in every file that pins them.
  - Survey: `uv pip list --outdated -p <folder>/.venv` after the install in .agents/run.md. For the voice image,
    build it as .agents/run.md does, then `docker run --rm --entrypoint pip deps-voice list --outdated`. Only the
    pinned names are ours to move.
  - Audit: `uv pip compile -q --python-version <version the app runs on> <file> -o <scratch>/req.txt`, then
    `uvx pip-audit --disable-pip --no-deps -r <scratch>/req.txt`. For the Dockerfile, first write its pins to a file:
    `grep -oE '"[A-Za-z0-9._-]+(\[[a-z]+\])?==[0-9.]+"' demo/voice/Dockerfile | tr -d '"'`.
- `rag/pyproject.toml`, `extract/pyproject.toml`: version floors with no `uv.lock`, so a fresh install already takes
  the newest. Audit as above with the `pyproject.toml` as `<file>` plus `--all-extras`; raise a floor only for an
  advisory.
- `python:3.14-slim` in `demo/voice/Dockerfile`: stays on 3.14 until onnxruntime publishes cp315 wheels. Check:
  `echo onnxruntime | uv pip compile --python-version 3.15 --python-platform linux --only-binary :all: -`.
- `pgvector/pgvector` major (pg16) and `grafana/grafana` major (12): report only. Both keep state in a volume that the
  new major migrates, so a person does it with a backup.
- Floating tags: report any `image:` on a moving tag (`latest`, `main`, `main-stable`), and never move a pinned one
  back. LiteLLM jumped 13 minors on a plain pull while it was on `main-stable` (wiki/problem-dependency-drift.md).
  `pgvector:pg16` still floats within its major.
