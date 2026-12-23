---
type: problem
summary: Padded embedding batches return wrong vectors on the quantised model, so rag-ingest sends one input per request.
status: active
date: 2026-12-22
---
# Batched embeddings are wrong on the quantised model

The embedding server's padded batches of the 8-bit EmbeddingGemma attend to their padding: a text embedded next to a longer
one gets a different vector from the same text alone (cosine down to 0.7). Single-input requests are correct.

Cause, upstream and open: [Blaizzy/mlx-embeddings#72](https://github.com/Blaizzy/mlx-embeddings/issues/72).

Rule: `stack/rag-ingest` sends one input per request, and an index built from batches has to be re-embedded
(`POST /ingest?force=true`). Batching can come back once the upstream fix is in the engine and a padded batch matches
single inputs.
