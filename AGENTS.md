# private-ai-stack

Read `wiki/index.md` first: the repo's agent memory of decisions, recurring problems and doc drift.

- This repo is public. Never commit hostnames, addresses, secrets or names of private projects. Details of one machine go in the gitignored overlay (`stack/local/`); see `wiki/problem-public-hygiene.md`.
- Run and validate steps: `.agents/run.md`. Use a fresh worktree, never the checkout a live stack runs from.
- Dependency runs: `.workflow/automations/deps/units.md`.
- No new comments (`scripts/comments.sh check` runs in CI). A reason goes in a name, a test name, an ADR (`docs/adr/`) or a `wiki/decision-*.md` page. When the check reports a stale baseline, run `scripts/comments.sh baseline`; a renamed file carries its baseline entry by hand.
- Before planning or editing, run `bun scripts/adrs.ts <paths>` and read what it lists; when you change a rule an ADR records, update that ADR in the same PR. `bun scripts/adrs.ts --check` validates them.
