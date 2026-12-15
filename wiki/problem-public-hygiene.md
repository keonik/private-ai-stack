---
type: problem
summary: Machine-specific details creep back in; the overlay that keeps them out.
status: active
date: 2026-12-14
---
# Recurring problem: keeping the repo public-safe

This repo is public, and it is developed on the machine it documents, so machine-specific details keep creeping in.

- 2026-09-08, `7da29ab`: machine-specific defaults and a link to a private repository were removed.
- 2026-09-10, `7ff2b95`: monitoring for other projects moved behind a gitignored **local overlay** (`local-scrape.yml`, `local.alloy`, `stack/local/build_*_local.py`, `stack/local/alerts_*_local.py`, `stack/local/launchd/`); `install-daemons.sh` picks up `local/launchd/daemons/` too (`3a4b6dc`). Probe targets are gitignored files with `*.example.json` templates (`e36d3a5`, `250a1e7`).
- 2026-12-06, `627ac8c`: a machine-local `compose.override.yaml` is gitignored.
- 2026-12-14 at `d6d8a5b`: some files still name specific public hostnames, launchd labels from outside this repo and an external benchmark repository: `stack/README.md`, `stack/scripts/boot-check.sh`, `stack/scripts/install-daemons.sh`, `stack/litellm/config.yaml`, `demo/voice/new-code.sh`. Generated `rules.yml` also carries a delete entry for an overlay rule. None is a secret; all are the kind of detail `7da29ab` removed.

Rule for new work: anything about one particular machine or another project goes in the local overlay or a gitignored file, and examples use placeholders (`observe.example.com`). Grep the diff for hostnames, addresses and key-shaped strings before pushing.

Related: [doc drift](problem-doc-drift.md).
