---
type: decision
summary: "Voice demo engines: what was measured, which voices and models are offered, and the engine quirks the code works around."
status: active
date: 2026-12-19
---
# Decision: voice demo engines, voices and models

Recorded from comments deleted from `demo/voice/` at `keonik/private-ai-stack@68e8770`. The measurements are the evidence behind the constants in `demo/voice/app.py`; re-measure before changing them.

## Chat models

- **Flags** are matched by model family; see [ADR 0004](../docs/adr/0004-reasoning-is-off-and-never-spoken.md).
- **What the picker offers** is whatever the engine serves (`refresh_catalogue()`). The table in `app.py` holds only what `/v1/models` cannot say: flags, a label and a measured speed. An unlisted model still appears, under a tidied id and with no claim about speed.
- **Measured speed** is the median of four voice-shaped questions through the gateway on 2026-09-28. The first call to a model that is not pinned pays a cold load: both newer models showed an ~11 s first answer and then settled.

## Transcription

The first of `STT_PREFERENCE` that the engine serves. Parakeet takes ~0.1 s against Whisper-turbo's 0.5 s and wins short-form outright (1.74% word errors against 3.19%). The other two are listed because they beat it on anything long. The head-to-head is in the benchmarks repo (`stt/BLOG-NOTES.md`).

## Speech engines

Offered in the lab, all served by the same oMLX process. Measured on the reference machine 2026-09-14, three sentences per voice, each transcribed back with Parakeet to catch a voice that mumbles:

| Engine | Speed per sentence | Word errors | Licence |
|---|---|---|---|
| kokoro-tts | 0.12-0.20 s | 0% | Apache-2.0 |
| pocket-tts | 0.20-0.32 s | 0-8% | CC-BY-4.0, credit Kyutai |
| vibevoice-realtime | 0.46-0.66 s | 0-7% | MIT |
| chatterbox-turbo | 0.55 s | 0% | MIT, adds an inaudible watermark |
| qwen3-tts-1.7b | 0.9-1.1 s | 0-7% | Apache-2.0 |

Left out:

- Qwen3-TTS "ryan" (97-114 words a minute and 13-15% word errors) and "dylan" (31%).
- The 0.6B Qwen3-TTS, dropped 2026-09-29: the same second a sentence as the 1.7B for more word errors, so it only padded the picker.
- Voxtral TTS is non-commercial; Orpheus is not served by this engine; CSM needs gated access.

## Voices

- Kokoro ships 54 voice files and 41 of them synthesise on this engine. Every Japanese (`jf_`/`jm_`) and Chinese (`zf_`/`zm_`) voice returns 500: they need misaki's ja/zh phonemizers, which the engine's environment does not carry.
- The list is checked in rather than discovered ("the voices are knowledge, not discovery") because the app runs on a different machine from the model directory, and offering a voice that 500s is worse than not offering it. Re-test with `demo/voice/check_voices.sh` if the engine's packages change; it prints `<voice> <http-code>` per voice (200 is usable) and must run on the machine holding the Kokoro model directory.
- Chatterbox has one built-in voice and ignores the name, but the gateway rejects a speech request with no voice at all ("Router.aspeech() missing 1 required positional argument"), so the app always sends one.
- The engine answers an unknown voice with a 500 that quotes a filesystem path, so the app catches that before it reaches a visitor.

## Smart Turn

`demo/voice/smart_turn.py` reproduces Whisper's log-mel preprocessing: Slaney mel scale (linear below 1 kHz, logarithmic above), a periodic Hann window (as Whisper uses), `do_normalize=True` and `center=True`, with the last frame dropped. The model runs on the app's own CPU: 8.7 MB and ~40 ms, with the audio already in that process. If the model or onnxruntime is missing the page falls back to fixed pauses.

Related: [turn pipeline](decision-voice-demo-turn-pipeline.md), [model retirement](problem-model-retirement.md).
