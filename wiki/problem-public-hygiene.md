---
type: problem
summary: Machine-specific details creep back in; the overlay that keeps them out.
status: active
date: 2026-12-14
---
# Recurring problem: keeping the repo public-safe

This repo is public, and it is developed on the machine it documents, so machine-specific details keep creeping in.

- 2026-09-08, `50e8ba4`: machine-specific defaults and a link to a private repository were removed.
- 2026-09-10, `4ee4225`: monitoring for other projects moved behind a gitignored **local overlay** (`local-scrape.yml`, `local.alloy`, `stack/local/build_*_local.py`, `stack/local/alerts_*_local.py`, `stack/local/launchd/`); `install-daemons.sh` picks up `local/launchd/daemons/` too (`8960d46`). Probe targets are gitignored files with `*.example.json` templates (`ad7ad95`, `cc2c2ba`).
- 2026-12-06, `0a09f34`: a machine-local `compose.override.yaml` is gitignored.
- 2026-12-15: public hostnames, outside launchd labels, a tester's name and links to a private benchmark repository were removed from `stack/` and `demo/voice/`. `boot-check.sh` now reads its hostnames and key from `stack/local/boot-check.env`. Generated `rules.yml` still carries a delete entry for an overlay rule. Old values remain in git history; none was a secret.

Rule for new work: anything about one particular machine or another project goes in the local overlay or a gitignored file, and examples use placeholders (`observe.example.com`). Grep the diff for hostnames, addresses and key-shaped strings before pushing.

Related: [doc drift](problem-doc-drift.md).
