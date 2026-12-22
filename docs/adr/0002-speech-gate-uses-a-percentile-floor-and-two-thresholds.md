---
status: accepted
summary: The browser speech gate measures the room as a low percentile of recent levels, opens and holds on different thresholds, and decays rather than resets.
governs:
  - demo/voice/web/src/lib/audio.ts
  - demo/voice/vad_sim.js
  - demo/voice/web/src/Voice.tsx
---

# The speech gate uses a percentile noise floor and two thresholds

The gate in `audio.ts` was written twice before it worked; `vad_sim.js` replays it offline because it cannot be tested from a terminal otherwise. The first version only opened for continuous loud speech. These rules are what fixed that.

## Rules

- **Noise floor is the 20th percentile of recent history** (about 1.8 s), which is what the room sounds like when nobody talks. A running average was tried first and is wrong: too slow in the first second, and dragged upward by the very speech trying to clear it. The percentile converges in about a second.
- **Two thresholds, not one.** Opening a turn takes a clear signal; continuing it must not, or the gaps between words end the turn early. Carrying on after a pause needs a clear signal, not a breath.
- **Decay, do not reset, the level tracker.** Speech is not continuous; zeroing it on the first quiet block meant only an uninterrupted shout could open the gate.
- **Echo allowance while the reply plays.** The page measures how much of the reply comes back into the microphone (mic loudness divided by the reply's loudness, sampled while the reply plays and you are quiet, after the browser's echo cancelling) and measures it before the first reply while the chime plays, when the gate only listens to levels. Until the room has been heard, assume a fair amount of echo: it is better to be a little hard to interrupt at first than to have the Mac cut itself off with its own voice. A room that sends a lot back (laptop speakers rather than headphones) needs a wider gap before a sound counts as you.
