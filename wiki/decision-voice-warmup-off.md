---
type: decision
summary: "The voice demo no longer keeps Kokoro and Parakeet warm; VOICE_WARM_INTERVAL_S opts back in."
status: active
date: 2026-12-21
---
# Decision: voice demo warm-up off by default

The demo's loop called speech, transcription and a 1-token chat every 240 s, so oMLX's 15-minute idle unload never freed Kokoro (TTS) and Parakeet (STT).

- `VOICE_WARM_INTERVAL_S` defaults to `0` (off); a positive value restores the loop at that interval.
- The first request after idle pays a cold load of about 3-4 s (cold 3.65 s synth, 4.09 s transcribe, against 1.19 s and 0.49 s warm). The owner accepted this.
- While off, no `voice_warm_*` series are exported. No Grafana rule reads them: `pas-voice-warm` was already retired (see [model retirement](problem-model-retirement.md)).
- The catalogue is still refreshed at startup and every 240 s; that lists models and loads none.

Code and details: `demo/voice/app.py` (`warm_forever`), `demo/voice/README.md`.
