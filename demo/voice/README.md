# Voice demo — speak to a Mac, hear it answer

A public page whose inference is private. The browser records audio and talks only to this app; this
app holds the key for the inference endpoint and forwards to it. Nothing is written to disk, and the
demo has no path to any document corpus — it exists to show the speech loop, not retrieval.

```
browser ──► this app (VPS) ──► private endpoint (a Mac) ──► transcribe → answer → speak
```

The page is React, built with Vite and Tailwind, using components from the AI SDK's Elements library —
**mic-selector**, **voice-selector** (with per-voice preview), **transcription** (click a phrase to hear
that moment of your own recording) and **audio-player**. `npm run dev` inside `web/` proxies the API to
a backend on :8085; the Dockerfile builds the page in a node stage and serves it from the python one, so
the runtime image carries no node.

Persona, the library's animated AI visual, was installed and then removed. It is a canned Rive
animation with five states and no amplitude input; the ring here uses the same five-state vocabulary but
drives four of them from real audio, which is the more honest picture and one less WebGL dependency.

You press start once and talk. The page listens continuously, notices when you stop, sends that turn,
speaks the answer and listens again — no push-to-talk.

**How the turn ends.** Voice activity detection runs in the browser on raw PCM.

The noise floor is the **20th percentile of the last 1.8 seconds** — what the room sounds like when
nobody is talking. Two earlier attempts were wrong in ways worth recording. Measuring the floor once at
start-up meant a throat-clear during that second poisoned it for the whole session. Replacing that with
a running average was worse: it converges too slowly to be right in the first second, and speech drags
it upward, raising the bar exactly when someone is trying to clear it. A percentile ignores the loud
tail entirely and settles in about a second.

Two thresholds, not one: opening a turn takes a clear signal, continuing it takes much less, because
the gaps between words are quieter than the words. **Speech time accumulates and decays rather than
resetting** — the first version zeroed it on any quiet block, so only a continuous shout could ever
open the gate, which is exactly how it failed in use.

A turn ends after **700 ms** of quiet, anything under **200 ms** is a cough, a turn is cut at **30 s**,
and the **400 ms** before speech was detected is kept so the first word survives. While the reply plays
the gate either ignores the microphone or listens for you talking over it — see *The lab* below. The visualiser draws the opening threshold
as a pair of faint lines, so it is visible when a voice simply is not clearing it.

**Sensitivity** is a control on the page, because only the person in the room knows whether there is a
fan running. `vad_sim.js` replays the gate offline against synthetic speech at several volumes — the
gate cannot be tested from a terminal, and every bug above was found by replaying it rather than by
reading the code.

The browser sends 16 kHz mono WAV it encodes itself, so the server never has to decode a container
format. That removes the whole class of "every .webm upload 500s" failures, and 16 kHz is what every
backend resamples to anyway.

**Who has the floor** is one circular object with five states, borrowed from the AI SDK's Persona
component: `asleep`, `listening`, `hearing`, `thinking`, `speaking`. Seventy-two bars radiate from a
still centre, newest sound at the top, sweeping clockwise — so speech reads as a wave travelling around
the ring rather than a meter jumping up and down. Green while you talk, teal while the Mac answers.

The difference from Persona is that **four of the five states are driven by real amplitude**, not a
canned animation. Only `thinking` has nothing to listen to, so only that one is synthesised: two lobes
travelling around the same ring. That is deliberate — the loading state is the same object being busy,
rather than a spinner appearing next to it. The gate's opening threshold is drawn as a faint dashed
circle while listening, so it is visible when a quiet voice is not clearing it.

Your side comes from the RMS the voice detection already computes. The reply's side is **computed from
the WAV bytes**, not from the audio graph.

That last choice is load-bearing on phones. The first version routed the reply through a
`MediaElementSource` so an `AnalyserNode` could watch it, and on mobile that made the reply **silent
while transcription kept working** — because on iOS the WebAudio path obeys the hardware silent switch
and outputs nothing from a suspended or interrupted context, while a plain media element does neither.
Playback is now ordinary `<audio>`, the envelope is parsed from the PCM, and the bars are indexed by
`currentTime`. Same picture, no audio graph.

Two more mobile rules are handled: the element is marked `playsinline`, and a fraction of a second of
silence is played inside the tap that starts the conversation, which is what marks the element as
user-permitted so later replies can play themselves. If a browser still refuses, the page says so
instead of appearing to work.

`npm test` inside `web/` drives a real browser (Playwright) over the controls. Those tests exist because
three bugs shipped that no terminal could see: a voice dialog that never opened, replies that were silent
on phones, and a speech gate that only fired for a shout. The dialog one is worth keeping in mind —
`VoiceSelector` **is** the dialog root, so nesting `VoiceSelectorDialog` inside it creates a second
dialog whose open state stays false and the palette silently never appears. The test was confirmed to
fail on that exact composition before being kept.

`env_test.js` checks the parser against a real reply from the engine, and `viz_test.js` renders
every state against a stub canvas to catch non-finite geometry and states that draw nothing — neither
is visible from a terminal otherwise.

**Conversation memory** is the last six turns, sent with each request. The server coerces every role to
user or assistant and truncates each turn, because the client is untrusted and an unbounded history is
a way to make someone else's GPU do free work.

## The lab: latency, interrupting, fillers, engines

Every idea for making the conversation feel faster is a switch on the page, so they can be tried by ear
rather than argued about, and each turn adds a row to a latency table. A turn is **one request**,
`/api/talk`, which transcribes, answers and speaks, streamed back as server-sent events.

**How the reply is spoken.** *Whole* is the original: write the full answer, synthesise it, play it.
*Sentence by sentence* cuts the answer as the model writes it. *Eager* (the default) lets the very first
chunk end at a comma, so the voice starts on a clause while the rest is still being written. Kokoro,
twelve turns each, seconds from the upload to the first sound:

| | whole | sentence | eager |
|---|---|---|---|
| first sound, median | 2.61 | 2.26 | **1.75** |

Two infrastructure fixes were worth more than any of that. **A kept-alive connection to the endpoint:**
a fresh one per call paid a TLS handshake through the tunnel every time, and one sentence of speech went
from 0.52 s to 0.20 s. **MP3 instead of WAV** for the reply: 21 KB a sentence instead of 154 KB, over two
networks. With both, Kokoro in eager mode reaches first sound in **1.32 s** (whole: 2.10 s).

**Synthesis is serial within a turn.** Sending every sentence to the engine at once looked parallel and
was not: they queue on the same GPU as the model still writing. On Qwen3-TTS the first sentence took
**5.5 s** instead of 1 s. One at a time, the first is never waiting behind the rest.

**Talking over the reply** stops it within a block of audio (~46 ms), aborts the request so the server
stops writing and speaking, and records only what was actually heard into the history, ending with a
dash. The hard part is the Mac's own voice coming back into the microphone. The reply's loudness is
known at every instant (it is decoded to draw the ring), so the gate is told how much echo to expect
right now and only opens for sound clearly above it — **2.2×** the expected echo, held for **260 ms**. How
much echo this room returns is learned while the reply plays and you are quiet, and shown on the page.
If you pause mid-thought and carry on before any of the answer has played, that is not an interruption:
what you said is carried into the next turn and answered as one question.

**Fillers** — "Hmm, let me think.", "Okay, so.", "Right.", "Good question.", "Let's see." — are synthesised
once per voice when the conversation starts and played only if no reply audio has arrived **600 ms** after
your turn ended (or 250 ms for a quick acknowledgement). Humans leave about 200 ms between turns;
published guidance puts the point where a filler is needed at 500-800 ms. On a fast turn you never hear
one.

**Speech engines.** All served by the same oMLX process. Three sentences per voice, each transcribed
back with Parakeet to catch a voice that mumbles; first sound is eager mode through the whole pipeline:

| engine | a sentence alone | first sound in a turn | word errors | licence |
|---|---|---|---|---|
| Kokoro 82M | 0.12-0.20 s | 1.32 s | 0% | Apache-2.0 |
| Pocket TTS (Kyutai) | 0.20-0.32 s | 1.59 s | 0-8% | CC-BY-4.0 |
| Chatterbox Turbo (Resemble) | 0.55 s | 1.92 s | 0% | MIT, inaudible watermark |
| VibeVoice Realtime (Microsoft) | 0.46-0.66 s | 1.97 s | 0-7% | MIT |
| Qwen3-TTS 0.6B | 0.8-1.2 s | 2.15 s | 0-10% | Apache-2.0 |
| Qwen3-TTS 1.7B | 0.9-1.1 s | 2.52 s | 0-7% | Apache-2.0 |

Left out: Qwen3-TTS *ryan* (97-114 words a minute, 13-15% errors) and *dylan* on the 1.7B (31%). Voxtral
TTS is non-commercial, oMLX does not serve Orpheus, and CSM needs gated access. The gateway rejects a
speech request with no `voice` at all, so Chatterbox, which has one built-in voice, is still sent a name.

### What was taken from Qwen Audio Agent

[Qwen Audio Agent](https://github.com/QwenAudio/qwen-audio-agent) (Apache-2.0) is a realtime voice runtime,
not a model. Reading its source settled where the clever parts live: **semantic end-of-turn and ignoring
"uh-huh" happen inside Alibaba's cloud models** (`smart_turn` on Qwen-Audio-3.0-Realtime, `semantic_vad` on
Qwen3.5-Omni), which have no open weights. The runtime itself contributes plumbing — turn generations that
drop late events, transcripts released only when audio starts playing, playback receipts, a hard stop and
a 12-second "never answered" watchdog. Its local mode delegates to Hugging Face speech-to-speech, which uses
Pipecat's open Smart Turn model and has no backchannel filter at all. So the closed parts are rebuilt here
from open ones, each a switch:

**How it knows you are done — Smart Turn.** At every 300 ms pause the page sends the utterance so far;
the server runs [Smart Turn v3.2](https://huggingface.co/pipecat-ai/smart-turn-v3) (BSD-2, 8.7 MB, ~40 ms on
CPU, in this app's container) over the last eight seconds, which hears intonation and words together. If
it sounds finished the answer starts at once and the turn can still be **reopened for 800 ms**; if not,
the server waits 600 ms before transcribing and the turn stays reopenable for **2 s** — the timings Hugging
Face speech-to-speech uses. Carrying on inside that window cancels the request quietly and the next pause
sends the whole sentence, so *"I was wondering if you could tell me about the… tallest mountain in Ohio"*
is one question. The model wants Whisper log-mel features; `smart_turn.py` computes them in numpy rather
than pulling in `transformers`, and matches it to within 1.2e-7. On synthetic speech it scored 18 of 20
complete/unfinished phrases correctly; both misses were unfinished sentences Kokoro read with a final,
falling intonation.

**The Mac hearing itself.** On laptop speakers the reply leaks back into the microphone, the browser's echo
cancelling does not always catch it, and transcribing that leak returns real words — so the demo kept
interrupting itself, with a transcript of something nobody said. The answer's own words are known, so the
check now compares what it heard against what the Mac is saying: **60% or more of the words already in the
reply means echo**, not you. It stays sensitive to a real interruption that happens to share words
("tell me about the storm" during a story about a storm), and `verdict_test.py` pins the rules down. A room
that returns a lot of the reply also widens the gap a sound has to clear before it counts as speech at all.

**Talking over the reply — smart.** The reply is turned down to 30% the moment you make a sound (iOS
ignores `volume` on media elements, so there it pauses instead). More than ~0.9 s of voice is an
interruption without asking. Anything shorter is transcribed once it ends and only stops the reply if it
has real words: "yeah", "mm-hmm", "okay", "right" and friends restore the volume and are logged as
*ignored*. It waits for the sound to end because **Parakeet writes "Yeah." for almost any clip under half a
second** — including one cut from *"What about the moon?"* — so deciding early would ignore real
interruptions. The word list and durations are this project's heuristics, not a published standard.

**The Mac's words appear as they are spoken**, not as they are written, so an interrupted answer never shows
text you did not hear. **Late events from a cancelled turn are dropped**, and **a 12 s watchdog** says
"say that again" instead of hanging — but it only counts time when nothing is being said. Counting any gap
between events killed healthy turns on a loaded machine, where one Qwen3-TTS sentence can take 8 s to
synthesise while the previous one is still playing.

**Engine silence is skipped at playback.** Kokoro pads every clip with ~0.4 s of silence before the first
word and 0.5-0.7 s after the last. The page already decodes each clip to draw it, so it now starts at the
first word and stops at the last: every reply begins ~0.4 s sooner, gaps between sentences halve, and a
filler shrank from 1.3-1.7 s to its words. The latency table measures when the first *word* is heard.

From the moment you stop talking to the first word heard, Kokoro, three runs each:

| end of turn | fillers | filler heard | answer heard |
|---|---|---|---|
| 0.7 s pause | off | — | 2.42 s |
| Smart Turn | off | — | **2.13 s** |
| Smart Turn | when slow | **0.96 s** | 2.12 s |

The same pause-mode turn measured ~2.8 s before the silence was skipped.

**Transcription runs alongside the end-of-turn decision**, not after it: it is ~0.1 s of GPU, and a turn
that continues just throws the result away. The transcript now arrives 0.14 s after the pause instead of
~0.7 s. **A start chime** plays through the same element as the replies, and the microphone level during
it gives this room's echo before the first reply rather than during it. **The screen is held awake** during
a conversation (Screen Wake Lock), because phones dim and then cut the microphone.

**Metrics.** Each finished turn reports numbers and enums — never text — to `/api/lab-metrics`; `/metrics`
serves them to Prometheus, answering only direct requests or a `METRICS_TOKEN` bearer. The *voice demo*
dashboard in Grafana shows first sound and answer heard (p50/p95), latency by speech engine and by
end-of-turn mode, how turns ended, Smart Turn's verdicts and confidence, and what sounds over the reply
were judged to be — so the heuristics above can be tuned on real sessions.

`tests/conversation.spec.ts` runs whole conversations in Chromium with a **fake microphone playing a
recorded voice**: a plain turn, talking over a story until it stops and answers the new question, the
slowest engine with fillers on, stopping mid-thought and carrying on (one question, not two), and a
"yeah" said over a story that must not stop it. `localStorage.debug = "1"` logs every gate decision. There is no room echo in a headless browser, so those prove the logic
of interrupting, not how it behaves on a laptop speaker — that part needs a person.

## Run it

**Where it runs.** The page and API now run on the same Mac as the models, deployed by
[`stack/deployer`](../../stack/deployer/README.md) on every push that touches `demo/voice/`. The app talks to
the inference gateway over the loopback instead of through Cloudflare, and Prometheus scrapes it locally.
It ran on a Coolify VPS before that; the Dockerfile is the same either way, so moving it back is a DNS change.

```bash
docker build -t voice-demo . && docker run -p 8080:8080 \
  -e INFER_BASE_URL=https://your-endpoint/v1 \
  -e INFER_API_KEY=sk-... \
  voice-demo
```

| variable | default | what it does |
|---|---|---|
| `INFER_BASE_URL` | — | OpenAI-compatible endpoint, required |
| `INFER_API_KEY` | — | its key, required; never reaches the browser |
| `STT_MODEL` | `parakeet-tdt-0.6b-v2` | transcription |
| `CHAT_MODEL` | `qwen3.6-35b-a3b` | the answer |
| `TTS_MODEL` | `kokoro-tts` | speech |
| `DAILY_BUDGET` | `2000` | requests per UTC day before the demo closes itself |
| `DEMO_ENABLED` | `1` | set to `0` to take it down without redeploying |
| `VOICE_WARM_INTERVAL_S` | `0` | seconds between keep-warm round trips; `0` is off, see [why](#why-it-does-not-keep-itself-warm) |

## Models: discovered, not listed

The demo used to carry its own list of models. It went stale twice in two days — models were retired,
others arrived, and the picker offered names that 400 while missing ones that worked. **The engine decides
what exists now.** On startup and every four minutes the app asks the endpoint what it serves and rebuilds
the picker, the speech engines and the transcription model from the answer.

What stays in the code is only what a model list cannot tell you:

| kept here | why |
|---|---|
| **Flags, by family** — `enable_thinking: false` for `qwen`/`nemotron`, `reasoning_effort: low` for `gpt-oss` | every Qwen generation ships thinking on and writes it into `content`, so without the flag the assistant reads *"Thinking Process: 1. Analyze the Request"* aloud. Matched by pattern, so a new model in a known family is handled on arrival |
| **Labels and measured speed** for models that went through the harness | `qwen3.6-35b-a3b` is "Qwen3.6 35B MoE, best answers, ~0.5 s". Anything unlisted still appears, under a tidied id and with no claim about its speed |
| **Voices per speech engine** | no model list carries them, and an unknown voice comes back as a 500 quoting a filesystem path |
| **Transcription preference** | Parakeet at ~0.1 s over Whisper-turbo at ~0.5 s, whichever is served |

**Aliases are dropped.** The gateway answers retired names by routing them to their replacement, so
`Qwen3.8-27B-4bit` and `qwen3.6-35b-a3b` are one model; offering both would be a lie. LiteLLM's
`/model/info` gives each name's `mode` and the model behind it, which is how aliases, embeddings and the
image model are told apart from things you can talk to. Pointed at a plain OpenAI endpoint that has no such
route, it falls back to `/v1/models` and classifies the ids with what it knows.

`DEMO_HIDE_MODELS` drops a model from the picker while the engine still serves it. `/api/health` reports
what was discovered, where from, and how long ago. The picker only appears when there is more than one
model to choose between.

The budget is **220 tokens**, not 120, because three spoken sentences were being cut mid-word, and
`reasoning_content` is never spoken — if a model thinks but returns no content the request fails cleanly
rather than narrating deliberation.

**Measured and rejected.** Phi-4-mini is quick (0.55 s) and was the only model to get a plain recall
question wrong, answering what it was rather than what it had just been told. Qwen3.5 4B/9B, Qwen3 VL
4B, GPT-OSS 20B and the dense Qwen3.8 27B were in the picker until 2026-09-18 and are gone from the engine; a stale
choice from an open tab falls back to the default rather than failing.

### One model instead of three, measured

The pipeline here is three models — transcribe, answer, speak. The alternative is one model that hears and
speaks directly, and **LFM2.5-Audio-1.5B** is the first that runs on this Mac (mlx-audio 0.5.5, 21 Sep 2026,
`mlx-community/LFM2.5-Audio-1.5B-4bit`). Tried on 2026-09-28, same machine, same spoken question:

| | this pipeline | LFM2.5-Audio 1.5B |
|---|---|---|
| first token of the answer | ~1.1 s | **0.08 s** |
| first audio | ~2.1 s after you stop | **0.22 s** |
| whole turn | ~2-3 s | ~14 s (400-token budget) |
| the answer | *"The sky appears blue because molecules in the atmosphere scatter shorter blue wavelengths more than longer red ones."* | *"The sky appears blue because the ones you see are actually scattered by tiny molecules in the Earth、 "Rayleigh scattering" – them scatter shorter wavelengths…"* |

It starts speaking in a fifth of a second, which is the whole appeal, and then says something a bit wrong in
a way a 1.5B model says things. Two practical snags as of mlx-audio 0.5.7: the CLI does not dispatch this
model type at all (`Cannot detect model type`), and assembling the generator's audio frames into a clip is
left to the caller — the obvious stacking produced a 28.6 s file for a two-sentence answer, intelligible for
about five seconds and then not.

Worth revisiting when a bigger one lands or the wiring is finished; not a replacement for a pipeline whose
LLM can be swapped for whatever the engine is serving that week.

## Voices

Kokoro ships 54 voice files. **41 synthesise on this engine; all 13 Japanese and Chinese ones return
500**, because they need misaki's `ja` / `zh` phonemizers, which the engine's environment does not
carry. The page offers only the working 41, grouped by language:

| language | voices |
|---|---|
| American English | 20 |
| British English | 8 |
| Hindi | 4 |
| Spanish, Brazilian Portuguese | 3 each |
| Italian | 2 |
| French | 1 |

The list is checked into `app.py` rather than discovered at runtime, because this app runs on a
different machine from the model directory. An unknown voice is refused here with a 400 rather than
forwarded, since the engine answers one with a 500 quoting a filesystem path. Re-run `check_voices.sh`
on the machine holding the models if the engine's packages change.

## Guards, because this points at someone's GPU

| who | limit |
|---|---|
| anyone | **45 requests per 5 minutes** per address, 2,000 per UTC day across everyone |
| tester pass | **300 per 5 minutes**, counted per pass rather than per address, and exempt from the daily budget |

A conversation turn is three requests: transcribe, answer, speak. The original per-address limit was 20,
about six turns — and one tester's session showed why it was wrong: **44 speech requests against 17
answers**, because clicking through the voice picker spent a request per preview.

**Voice previews are cached.** Every voice says the same sentence, so it is synthesised once and then
served from memory — 6 s cold, 1.7 ms after. A cached preview is not rate-limited at all.

**Codes.** `./new-code.sh alex` mints one, puts it in the deployment's env file and redeploys, which takes
about half a minute; `--list` shows who has one and `--revoke` takes it away. A code can be typed into
*"have a code?"* on the page or opened as a link, and it is read forgivingly — case, spaces and hyphens are
ignored, and the alphabet has no O/0 or I/1 — because a code that cannot be read down a phone is not much
use. Wrong guesses are counted per address and cut off after twelve in ten minutes, since a code short
enough to read out loud is short enough to try.

**Tester passes** are for people you want to hand the demo to without them running into the limit.
`DEMO_PASSES="alice:<token>,bob:<token>"` in the deployment's environment; give someone
`https://…/?pass=<token>`. The page keeps the pass in that browser, **strips it from the address bar**
immediately so it does not end up in a screenshot, and sends it as `X-Demo-Pass`. Tokens are compared in
constant time, a pass holder is bucketed by name so switching from wifi to a phone does not reset them,
and a pass is deliberately not unlimited: a leaked link can use the demo heavily, but it cannot run the
GPU flat out. Revoke one by removing it from the variable and redeploying. `/api/whoami` reports which
tier a request is on.

Beyond those: a four megabyte upload ceiling (about two minutes of audio), four hundred characters of
text into the chat and speech steps, and a kill switch (`DEMO_ENABLED=0`). Give the demo its own API key
on the endpoint so it can be rate-limited and revoked without touching anything else.

## Why it does not keep itself warm

Models are pooled and evicted, so the first request after a quiet spell pays the load. Measured on the
reference machine, five seconds of audio:

| | cold | warm |
|---|---|---|
| synthesise | 3.65 s | **1.19 s** |
| transcribe | 4.09 s | **0.49 s** (10× realtime) |
| answer | — | **0.45 s** |

The demo used to send a round trip every four minutes to keep all three resident. That defeated oMLX's
15-minute idle unload, so Kokoro and Parakeet stayed in memory around the clock for a demo that is mostly idle.
The owner accepted the cost instead: the first request after idle pays a cold load of about 3-4 s. The
warm-up is now **off by default**, and while it is off the app exports no `voice_warm_*` series (no alert
reads them). The catalogue is still refreshed on startup and every four minutes; that lists models and loads none.

To bring it back, set `VOICE_WARM_INTERVAL_S` to a positive number of seconds (for example `240`). Each
round trip synthesises one word and feeds that audio straight into transcription, so it warms two models for
the price of one and needs no fixture file.
