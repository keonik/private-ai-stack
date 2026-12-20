---
type: decision
summary: "Voice web UI lint and type check run on bun lint and bun check; Playwright e2e and npm install stay; there is no formatter to switch."
status: active
date: 2026-12-20
---
# Decision: bun lint and bun check for the voice web UI

Scope is `demo/voice/web`, the only JS/TS in the repo.

## What changed

- `npm run lint` runs `bun lint --no-script` against the same `.oxlintrc.json`. It checks the same 25 files with the same 116 rules and reports the same 10 warnings and 0 errors as oxlint 1.97.0.
- `npm run check` runs `bun check --no-script`; `npm run build` is now `vite build` alone, since the voice Dockerfile builds in a node image with no bun, and CI runs the check as its own step. Both check 19 files across the two referenced projects and find 0 errors.
- `oxlint` and `typescript` left `devDependencies`. Bun 1.5 or later must be on `PATH`; CI installs 1.5.0 with `oven-sh/setup-bun`.
- `--no-script` is needed because a package script named `lint` or `check` makes the bare bun command run that script.

## What stayed, and why

- Tests: Playwright e2e in real browsers. `bun test` does not run them.
- Format: the repo has no formatter and no Prettier or oxfmt config, so there is nothing to switch. Adding one would reformat the tree and is a separate choice.
- Install: `npm ci` with `package-lock.json`. Moving to `bun install` is a different change.
- Vite build: unchanged.

## Measured 2026-12-20

See the PR for the table. Lint went from about 0.31 s to 0.04 s and type check from about 0.29 s to 0.05 s, medians of 7 runs, on a machine whose 5-minute load average was about 4.
