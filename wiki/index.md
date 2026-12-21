# Wiki index

Agent memory for this repo: interlinked pages that future sessions read before working here. Seeded 2026-12-14 at `keonik/private-ai-stack@d6d8a5b`.

Pages follow the [`wiki` skill](https://github.com/keonik/skills/blob/main/skills/wiki/SKILL.md). This wiki is public like the rest of the repo, so it holds no hostnames, addresses, personal details or secrets.

## Start here

- [Where knowledge lives](knowledge-map.md): which doc, commit or PR answers which question, by area.

## Decisions

- [Backends and model names](decision-backends-and-model-names.md): LiteLLM as the only door, oMLX primary on a Mac, Ollama routes commented out, retired names kept as aliases.
- [GoModel as the gateway](decision-gomodel-gateway.md): Replacing LiteLLM: GoModel at 53 MiB against 1.2 GiB, keys imported by hash, parity proven on a side-by-side instance.
- [bun lint and bun check](decision-bun-tools.md): voice web UI lint and type check on bun 1.5's own tools; Playwright and npm stay.
- [Voice warm-up off](decision-voice-warmup-off.md): the demo's keep-warm loop is opt-in so oMLX can unload idle speech models.

## Recurring problems

- [Model retirement](problem-model-retirement.md): deleting a model from the engine breaks callers, warm-ups and alerts unless every list follows.
- [Dependency and image drift](problem-dependency-drift.md): floating tags, cached base images and the sweeps that pin them.
- [Dependency holds](problem-dependency-holds.md): fixes waiting on upstream, checked on every security run.
- [Host outages on macOS](problem-host-outages.md): login agents, colima, bind mounts; the incidents and where each is written up.
- [Keeping the repo public-safe](problem-public-hygiene.md): machine-specific details creep back in; the overlay that keeps them out.
- [Doc drift](problem-doc-drift.md): where the docs disagree with the code, found 2026-12-14.
