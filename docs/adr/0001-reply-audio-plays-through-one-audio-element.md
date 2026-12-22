---
status: accepted
summary: Replies play through one reused plain audio element and never through WebAudio; their shape is read from the clip bytes.
governs:
  - demo/voice/web/src/lib/speaker.ts
  - demo/voice/web/src/lib/audio.ts
  - demo/voice/web/src/Voice.tsx
  - demo/voice/env_test.js
---

# Replies play through one reused audio element, never WebAudio

The voice demo plays each reply through a plain `<audio>` element. Routing it through WebAudio would be simpler for drawing the ring, but on iOS that path obeys the hardware silent switch and outputs nothing from a suspended context. Replies were silent on phones while transcription kept working. So the picture is derived from the file instead.

## Rules

- **One element, reused** (`createSpeaker` in `speaker.ts`). iOS only lets an element play without a tap once a tap has played it. Do not create an element per clip.
- **Unlock inside the tap.** The first click (`start` and the typed-message handler in `Voice.tsx`) plays `SILENT_WAV` through that element, then pauses it; that permits every later reply. A failure to unlock is swallowed, because a later play may still work.
- **Shape comes from the bytes.** `envelopeOf` reads amplitude per ~46 ms straight from WAV bytes; MP3 clips are decoded only to measure their shape (`shapeOf`, `envelopeOfBuffer`), so the ring can draw each clip and the speech gate can predict its echo. Nothing is played through WebAudio. `env_test.js` checks the WAV parser against a real engine reply, because the visualiser reads the waveform rather than tapping the audio graph and cannot otherwise be checked without a browser.
- **Seek only once metadata is known.** Skipping the silence in front of the voice before the metadata has loaded is ignored by the browser.
- **Duck by pausing on iOS.** iOS ignores `volume` on media elements (it always reads back 1), so turning the reply down while a sound is judged is done by pausing it and resuming where it left off.
