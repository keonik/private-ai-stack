---
status: accepted
summary: Reply sentences and fillers are synthesised sequentially as MP3 and played in order, because parallel synthesis competes with the model for one GPU.
governs:
  - demo/voice/app.py
  - demo/voice/web/src/Voice.tsx
---

# Reply sentences are synthesised one at a time, as MP3

Sending every sentence to speech at once looked parallel and was not: the requests queue on the same GPU as the model still writing the answer, and on the heavier engines the first sentence took 5.5 s instead of 1 s because it was competing with the second and third.

## Rules

- **One sentence at a time** in the `/api/talk` stream (`app.py`).
- **MP3, not WAV.** A sentence is 21 KB instead of 154 KB and it crosses two networks to reach the page.
- **Fillers are fetched one at a time and never while a turn is in flight** (`Voice.tsx`). Fetching all five at once was measured pushing the first answer on Qwen3-TTS from 2.6 s to 9 s: five syntheses and the reply were competing for one GPU. They are fetched once per voice, before they are needed, because one that has to be downloaded arrives late.
- **Play in order.** Decoding is asynchronous; the promise chain in the sentence handler keeps sentence 3 from overtaking sentence 2.
