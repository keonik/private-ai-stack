---
type: decision
summary: "Voice demo access: rate limits, tester passes and codes, and what the metrics may carry."
status: active
date: 2026-12-19
---
# Decision: voice demo access, limits and privacy

Recorded from comments deleted from `demo/voice/` at `keonik/private-ai-stack@68e8770`.

## Limits

- **Per address 45 requests per 5 minutes** (`PER_IP`). A conversation turn costs three requests, so the earlier limit of 20 allowed about six turns per five minutes, and a tester clicking through voice previews hit it long before that.
- **A turn is charged one request up front and two more once it is really answered.** A turn cancelled because you carried on talking should not cost three requests' worth of limit.
- **Per pass holder 300 per 5 minutes** (`PASS_LIMIT`): generous, but a leaked link still cannot run the GPU flat out.
- **A pass holder is counted by name, not address**, so moving from wifi to a phone does not reset them and two testers behind the same office NAT do not share a bucket.
- **History is capped hard.** A spoken conversation needs the last few turns or every answer restarts from nothing, but the client is untrusted and an unbounded history is a way to make someone else's GPU do free work.
- **Audio is capped at ~2 minutes** of 16 kHz mono WAV (`MAX_AUDIO_BYTES`).

## Passes and codes

- `DEMO_PASSES="alex:<token>,friend:<token>"` gives a pass: it lifts the per-address limit and the daily budget for whoever holds the link. Tokens live only in the deployment's environment, never in the repo.
- `new-code.sh` makes a code: 300 requests per 5 minutes instead of 45 and no share of the daily budget. It is written to the deployment's env file and the demo is redeployed, so it works within about half a minute.
- Codes are compared with case, spaces and hyphens ignored, so `k7qf-3m2x` and `K7QF 3M2X` are the same code. A code is four and four characters from an alphabet without look-alikes (no O/0, I/1), so it survives being read out loud.
- Someone typing a code into the page can be someone guessing at codes. It is short enough to read out loud and so short enough to try, so wrong guesses are counted and an address that keeps guessing is told to stop.
- A tester pass arrives once as `?pass=…` in a link, is kept in the browser, and is removed from the address bar straight away so it does not end up in a screenshot or a shared URL.

## Metrics privacy

The page promises nothing is kept. Metrics (`/metrics`, and the beacon each finished turn sends) carry only numbers and enums: no transcripts, no voices, no addresses. A latency histogram does not need to know what anyone said, and real sessions show up in Grafana rather than only the synthetic ones in the tests.

Related: [turn pipeline](decision-voice-demo-turn-pipeline.md), [public hygiene](problem-public-hygiene.md).
