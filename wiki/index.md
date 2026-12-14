# Wiki index

Agent memory for this repo: interlinked pages that future sessions read before working here. Seeded 2026-12-14 at `keonik/private-ai-stack@d6d8a5b`.

How pages are kept: one page per decision or recurring problem; every claim is dated; claims about code cite a commit; sources (PRs, commits, docs) are linked, not copied. When something changes, add a new dated line and mark the old one *superseded* rather than rewriting it. This wiki is public like the rest of the repo, so it holds no hostnames, addresses, personal details or secrets.

## Start here

- [Where knowledge lives](knowledge-map.md): which doc, commit or PR answers which question, by area.

## Decisions

- [Backends and model names](decision-backends-and-model-names.md): LiteLLM as the only door, oMLX primary on a Mac, Ollama routes commented out, retired names kept as aliases.

## Recurring problems

- [Model retirement](problem-model-retirement.md): deleting a model from the engine breaks callers, warm-ups and alerts unless every list follows.
- [Dependency and image drift](problem-dependency-drift.md): floating tags, cached base images and the sweeps that pin them.
- [Host outages on macOS](problem-host-outages.md): login agents, colima, bind mounts; the incidents and where each is written up.
- [Keeping the repo public-safe](problem-public-hygiene.md): machine-specific details creep back in; the overlay that keeps them out.
- [Doc drift](problem-doc-drift.md): where the docs disagree with the code, found 2026-12-14.
