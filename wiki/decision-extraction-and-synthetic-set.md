---
type: decision
summary: "Extraction schema and the synthetic OH-1 set: why the F wrapper is fully required and how the test reports are built."
status: active
date: 2026-12-19
---
# Decision: extraction schema and the synthetic OH-1 set

Recorded from comments deleted from `extract/` at `keonik/private-ai-stack@4a9b8f6`. Reasoning flags for extraction are in [ADR 0004](../docs/adr/0004-reasoning-is-off-and-never-spoken.md).

- **Every key of the `F` wrapper is required** (`privextract/extract.py`). With `value` optional in the schema, constrained decoders let small models emit `{"confidence":..,"evidence":..}` and silently drop the value.
- **Synthetic reports** (`scripts/gen_synthetic_oh1.py`): the city, county code and the agency that would actually file the report are kept consistent, so the set does not read as obviously fake to someone who knows these forms. Each template fixes the four booleans; the last two exist to catch the mistakes a small model actually makes: a citation that is not alcohol, and an animal named only in the code legend. The code legend is drawn on every page exactly as the state form does, because that legend text is what makes a naive extractor report animals and fatalities on reports that mention neither.
- **Ground truth** (`scripts/rule_parser_dump.ts`) comes from an existing rule-based parser kept in a separate repository. It prints one JSON line per PDF: `{file, reportNumber, date (UTC ISO), county, countyCode, officerName, unitInErrorNumber, units:[{number, type, injurySeverity (1 fatal .. 5 none), inError}], narrativeLen, error}`.
