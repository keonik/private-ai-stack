---
type: decision
summary: LiteLLM as the only door, oMLX primary on a Mac, Ollama routes commented out, retired names kept as aliases.
status: active
date: 2026-12-14
---
# Decision: backends and model names

The design rule (`docs/architecture.md`, as of `keonik/private-ai-stack@a2e2ad9`): every client talks to LiteLLM only, so a backend swap is an edit to `stack/litellm/config.yaml` and nothing upstream changes.

- 2026-09-02, `24bc92f`: oMLX (an OpenAI-compatible MLX server on the host) became the primary backend on a Mac; Ollama was kept as the Linux primary and Mac fallback.
- 2026-09-04, `c1e61ab`: the `ollama/*` routes were commented out, not deleted. The router is reachable from the internet on the reference machine, and a listed model that cannot answer is worse than an absent one (`stack/README.md`). On Linux, uncomment them and set `OLLAMA_BASE_URL`. This supersedes the "Mac fallback" half of the 2026-09-02 entry.
- 2026-09-04, `84a40ef`: every model oMLX serves is also registered under its own name, so a client that called the engine directly keeps working when pointed at the router.
- 2026-09-18, `544a613`: `local/chat` moved from a dense 27B to the Qwen3.6-35B-A3B MoE (5x decode, 7x prefill, no worse on 707 checked items; numbers in `stack/README.md`). MTP helps the MoE only; on the dense model it measured 26% slower.
- 2026-09-19 onward (`086fc5a`, `c753ae0`, `69aaee2`): a retired model's name stays as an alias on the default model instead of returning 404. See [model retirement](problem-model-retirement.md).
- 2026-09-30, `5602925`: absolute tok/s from a swap are not recorded, because the same build measured 23.7 and 16.3 tok/s minutes apart on a loaded box. Record ratios between builds instead.

Thinking must be turned off per route: `think: false` works through LiteLLM to Ollama, `chat_template_kwargs.enable_thinking: false` through LiteLLM to oMLX. Send both; forgetting returns an empty answer with no error (`stack/README.md`, `d49decd`).

Related: [model retirement](problem-model-retirement.md), [doc drift](problem-doc-drift.md).
