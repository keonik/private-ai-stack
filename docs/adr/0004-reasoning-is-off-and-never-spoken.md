---
status: accepted
summary: Every model call turns reasoning off with both backend flags, and the voice demo never reads reasoning_content aloud.
governs:
  - demo/voice/app.py
  - extract/src/privextract/extract.py
  - rag/src/privrag/rerank.py
---

# Reasoning is switched off, and never spoken

Every Qwen generation ships thinking on and writes it into `content`, not `reasoning_content`, so without a flag the assistant reads "Thinking Process: 1. Analyze the Request" aloud. Nemotron does the same, and GPT-OSS spends its whole budget thinking unless the effort is capped.

## Rules

- **Both flags are sent on every route.** `think` is what Ollama honors; `chat_template_kwargs` is what OpenAI-compatible MLX and vLLM servers honor. Each backend ignores the other's flag, so sending both is how one code path serves every engine (`extract.py`, `rerank.py`, the flags table in `demo/voice/app.py`).
- **Extraction defaults to off.** Schema-constrained extraction does not benefit from reasoning and it is 5-10x slower. `EXTRACT_THINK=1` lets the model reason first, which helps on messy scans.
- **Match by family, not by name** in the voice demo's flags table, so a model that arrives tomorrow is handled.
- **Never read `reasoning_content` aloud.** On a thinking model that is the scratchpad, and when the budget runs out mid-thought it is all there is. Better to say nothing than to narrate deliberation. The streaming loop takes `content` only.
