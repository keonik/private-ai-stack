---
type: problem
summary: A model that is not pinned unloads after 15 idle minutes, and the next call waits a cold load of about 3-5 s, 13 s from a cold disk; measured on an M4 Max.
status: active
date: 2026-12-24
---
# Recurring problem: cold loads of models that are not pinned

oMLX unloads a model after `idle_timeout_seconds` (900 s on the reference machine) unless that model is pinned (`is_pinned` in `~/.omlx/model_settings.json`) or has its own `ttl_seconds`. The next request waits while the weights load. Any caller that comes back less often than every 15 minutes pays that wait every time.

## What it costs

These figures are only true of the reference machine: **Apple M4 Max, 128 GB unified memory, internal SSD**, oMLX with an 88 GB memory ceiling. A machine with less memory, a slower disk or more resident models will load more slowly and may evict another model to make room. Measure your own before relying on these.

`Qwen4-35B-A3B-oQ4e-mtp` (about 20.5-21 GB resident), every load in `~/.omlx/logs/server.log` on 2026-12-23 and 2026-12-24, from `Loading model` to `Loaded model`:

| When | Seconds | Weights in the OS file cache? |
|---|---|---|
| 2026-12-23 13:24 | 3.4 | yes, unloaded seconds before |
| 2026-12-23 14:11 | 7.8 | partly, 45 min after the last unload |
| 2026-12-23 15:17 | 5.1 | partly |
| 2026-12-23 15:18 | 2.8 | yes |
| 2026-12-23 15:25 | 3.3 | yes |
| 2026-12-23 16:54 | 4.6 | partly |
| 2026-12-23 17:11 | 2.6 | yes |
| 2026-12-24 13:48 | 12.7 | no, first load in about 20 h |

- Expect about 3-5 s when the model ran in the last hour or two, and about 13 s when it has not run for a day and the weights are read from disk.
- Smaller models load faster: Kokoro and Parakeet showed 3.65 s and 4.09 s first calls against 1.19 s and 0.49 s warm ([voice warm-up off](decision-voice-warmup-off.md)). Two newer chat models showed an ~11 s first answer in the voice demo measurement ([voice demo engines](decision-voice-demo-engines.md)).
- A load blocks only the request that triggered it and any that arrive during it; the rest of a batch runs warm.

## When it bites

A scheduled caller with gaps longer than 15 minutes (an hourly pipeline, a job at :01 and :36) waits one cold load per run. On 2026-12-24 that was the reason not to move a vision caller from the pinned `qwen3.6-35b-a3b` to an unpinned Qwen4 without also moving the pin.

## What to do

- **Swap the pin when you swap the model.** When the pinned model is retired, set `is_pinned: true` on its replacement in the same change. Two 35B-A3B models take the same memory, so this is memory-neutral. See [model retirement](problem-model-retirement.md).
- **Bridge the gap without pinning**: set `ttl_seconds` on the model longer than the caller's largest gap (3600 covers an hourly job). Both models then stay resident; check the total against the memory ceiling first.
- **Accept it** when the caller is not on a critical path or runs rarely, and say so where the caller is documented, as the voice demo does.

## How to measure

```sh
grep -hE "Loading model: <name>|Loaded model: <name>" ~/.omlx/logs/server.log*
```

The gap between the two lines is the load. The `Loaded model` line also reports actual resident size and the total in use, which shows whether the load would have needed an eviction.

Related: [model retirement](problem-model-retirement.md), [backends and model names](decision-backends-and-model-names.md).
