---
status: accepted
summary: "Talking over the reply is rebuilt from parts: duck, let the sound end, transcribe it, discard echo, and stop only for real words or a long sound."
governs:
  - demo/voice/web/src/Voice.tsx
  - demo/voice/web/src/lib/audio.ts
  - demo/voice/app.py
  - demo/voice/verdict_test.py
---

# Interrupting the reply is decided from what was heard

The cloud models this demo copies decide inside the model whether overlapping speech is "mm-hmm" or "stop". Nothing open does that, so the demo rebuilds it: turn the reply down at once, let the sound finish, transcribe it, and only stop for real words or for any sound that goes on long enough to be one. `backchannel_verdict` in `app.py` is the judge and `verdict_test.py` pins its cases.

## Rules

- **Echo first.** On laptop speakers the reply leaks into the microphone and the browser's echo cancelling does not always catch it; transcribing the leak gives real words, which looked exactly like someone talking over the answer. The answer's own words are known, so a "sound" made of them is the Mac, not you.
- **Short sounds are not stops.** Measured against Parakeet on synthetic clips, it writes "Yeah." for most very short sounds, and anything cut to under half a second (including "What about the moon?") came back as "Yeah." or "Okay." So the page waits for the sound to end before asking, and treats more than 0.9 s of voice as an interruption without asking at all (`LONG_VOICED_MS`, counted from when the gate opened, which already took ~260 ms). If no verdict arrives in `BARGE_DECIDE_MS`, assume you meant it.
- **Overlap with the reply below 0.6 is a request**, not echo ("tell me about the storm" during a story about a storm), and nothing spoken yet is still a backchannel, not an interruption. Both are cases in `verdict_test.py`.
- **Never drop an open utterance.** In barge mode the open utterance is you talking over the reply; it is not thrown away. A speculative turn keeps the gate's utterance open so you can carry on; barge mode there only adds the echo allowance.
- **Carry the pause.** If nothing of the answer was heard, the interruption was a pause mid-thought: what you said is carried into the next turn and answered together with it ("what is the tallest… (pause) …mountain in Ohio" is one question, not two).
