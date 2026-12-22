# Architecture decision records

One file per decision, `NNNN-slug.md`, with this frontmatter (`bun scripts/adrs.ts --check` enforces it):

```markdown
---
status: accepted # accepted | retired | superseded by NNNN
summary: One sentence stating the decision.
governs:
  - path/to/files/** # repo-relative globs, each matching at least one file
---

# Title states the decision
```

Before editing code, run `bun scripts/adrs.ts <paths>` and read what it lists. Keep an ADR under 450 words: the rules a reader must not undo, not how the code works. Decisions below the ADR bar go in `wiki/decision-*.md`.
