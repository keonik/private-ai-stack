# Wiki index

Agent memory for this repo: interlinked pages that future sessions read before working here. Seeded 2026-12-14 at `keonik/private-ai-stack@a2e2ad9`.

Pages follow the [`wiki` skill](https://github.com/keonik/skills/blob/main/skills/wiki/SKILL.md). This wiki is public like the rest of the repo, so it holds no hostnames, addresses, personal details or secrets.

## Start here

- [Where knowledge lives](knowledge-map.md): which doc, commit or PR answers which question, by area.

## Decisions

- [Backends and model names](decision-backends-and-model-names.md): LiteLLM as the only door, oMLX primary on a Mac, Ollama routes commented out, retired names kept as aliases.
- [GoModel as the gateway](decision-gomodel-gateway.md): Replacing LiteLLM: GoModel at 53 MiB against 1.2 GiB, keys imported by hash, parity proven on a side-by-side instance.
- [Gateway rebuilds](decision-gateway-rebuild.md): Rust and Blood versions kept as a comparison, not deployed; GoModel stays.
- [bun lint and bun check](decision-bun-tools.md): voice web UI lint and type check on bun 1.5's own tools; Playwright and npm stay.
- [Voice demo engines](decision-voice-demo-engines.md): measured speech and transcription engines, the checked-in voice list, engine quirks, Smart Turn preprocessing.
- [Voice demo turn pipeline](decision-voice-demo-turn-pipeline.md): streaming against whole replies, fillers, reopen windows, clip trimming.
- [Voice demo access](decision-voice-demo-access.md): rate limits, tester passes and codes, what metrics may carry.
- [Voice demo browser tests](decision-voice-demo-tests.md): one worker, WebKit scope, masked regions and tolerances.
- [Voice warm-up off](decision-voice-warmup-off.md): the demo's keep-warm loop is opt-in so oMLX can unload idle speech models.
- [Observability signals](decision-observability-signals.md): 5xx-only failure alert, swap and memory measures, local overlays.
- [Extraction and the synthetic OH-1 set](decision-extraction-and-synthetic-set.md): the required F wrapper and how the test reports are built.

Code-level decisions that are hard to reverse are ADRs in `docs/adr/`; find the ones for a file with `bun scripts/adrs.ts <paths>`.

## Recurring problems

- [Batched embeddings](problem-batched-embeddings.md): padded batches give wrong vectors on the quantised model; one input per request.
- [Model retirement](problem-model-retirement.md): deleting a model from the engine breaks callers, warm-ups and alerts unless every list follows.
- [Cold loads](problem-cold-loads.md): a model that is not pinned unloads after 15 idle minutes and the next call waits 3-5 s, 13 s from a cold disk (M4 Max figures).
- [Dependency and image drift](problem-dependency-drift.md): floating tags, cached base images and the sweeps that pin them.
- [Dependency holds](problem-dependency-holds.md): fixes waiting on upstream, checked on every security run.
- [Host outages on macOS](problem-host-outages.md): login agents, colima, bind mounts; the incidents and where each is written up.
- [Keeping the repo public-safe](problem-public-hygiene.md): machine-specific details creep back in; the overlay that keeps them out.
- [Doc drift](problem-doc-drift.md): where the docs disagree with the code, found 2026-12-14.
