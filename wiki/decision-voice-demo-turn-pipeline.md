---
type: decision
summary: "Voice demo turn pipeline: streaming against whole replies, fillers, reopen windows and the other measured timings."
status: active
date: 2026-12-19
---
# Decision: voice demo turn pipeline

Recorded from comments deleted from `demo/voice/` at `keonik/private-ai-stack@4a9b8f6`. The rules that must not be undone are in [ADR 0003](../docs/adr/0003-interrupting-the-reply-is-decided-from-what-was-heard.md) and [ADR 0005](../docs/adr/0005-reply-sentences-are-synthesised-one-at-a-time.md); this page holds the measurements and the smaller choices.

## One request per turn

`/api/talk` transcribes, answers and speaks in one request, streamed back as server-sent events. In "stream" mode the answer is cut into sentences as the model writes it and each goes to speech the moment it is complete, so the first sentence plays while the third is still being written. "Whole" mode (written in full, spoken in one go) is the original behaviour, kept so the two can be compared on the same code path. Measured through the public endpoint on a warm model: the first sentence of a three-sentence answer is written after ~0.6 s and spoken in ~0.4 s, against 1.9 s for the whole answer plus 0.7 s to speak it. The sentence cutter's limits are pinned by `demo/voice/sentences_test.py`.

## Timing choices

- **Transcription starts alongside the end-of-turn decision**, not after it: it is ~0.1 s of GPU, and a turn that turns out to continue just throws the result away. On an "unfinished" verdict the text is ready by the time the 600 ms wait ends.
- **Not finished by the sound of it:** the server waits before spending GPU on it; if you carry on, the page cancels the request and sends the longer clip instead.
- **Reopen windows:** after Smart Turn (from Hugging Face speech-to-speech), a turn that sounds finished starts at once and can still be reopened for 800 ms; one that does not waits on the server and stays reopenable for 2000 ms (`REOPEN_COMPLETE_MS`, `REOPEN_INCOMPLETE_MS`).
- **Watchdog 12 s** (`WATCHDOG_MS`) is the Qwen runtime's figure for "the model never started answering". It only counts while nothing is being said: on a heavy engine one sentence can take 8 s to synthesise, and the gap between audio events is not silence to the person listening.
- **Smart Turn is on the app's CPU**, see [engines](decision-voice-demo-engines.md).

## Fillers

Canned spoken fillers turned out to be the goofiest thing in the demo: five phrases drawn at random, mismatched to the question ("Good question." after "what time is it") and repeating across a conversation. They were worth it when a reply took 2.8 s; Kokoro now starts at ~2.1 s, so one fired on nearly every turn. The default is off. A quiet low tone (`thinkingTone`) covers a wait without pretending to be speech, and words are only for the slow engines. The page plays a filler only when the real answer is slow to start; they are synthesised once per voice and served from memory like the previews.

## Clip trimming

Kokoro pads every clip with ~0.4 s of silence before the first word and 0.5-0.7 s after the last. Played as-is that put 0.4 s of nothing in front of every reply, made a one-word filler last 1.3-1.7 s and doubled the gap between sentences. `speechBounds` in `speaker.ts` keeps ~50 ms before the voice and ~140 ms after.

## System prompt

The prompt carries a paragraph saying speaking is the only thing the assistant can do. Without it the model offers to play soothing sounds and short stories, then plays nothing.

Related: [engines](decision-voice-demo-engines.md), [access and limits](decision-voice-demo-access.md).
