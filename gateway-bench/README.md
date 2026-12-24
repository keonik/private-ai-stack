# The gateway, rebuilt in Rust and in Blood

The part of the AI gateway this stack actually uses, written twice ([`gateway-rs`](../gateway-rs) and
[`gateway-blood`](../gateway-blood)) and measured beside LiteLLM and GoModel. Neither rebuild is deployed, and nothing
in the live stack changes.

## What was built

Worked out on 2026-12-24 from the repo's gateway configs, the watchdog and about three days of the reference host's
access log (routes and status codes only).

| Feature | What the rebuilds do |
|---|---|
| `POST /v1/chat/completions` | JSON and SSE; bodies over 100 KB are the normal case (image inputs) |
| `POST /v1/embeddings`, `/v1/audio/speech`, `/v1/audio/transcriptions` | JSON, binary audio, multipart |
| `GET /v1/models` | Aliases only, limited to the key's `allowed_models` |
| `GET /health`, `GET /metrics` | No key. Prometheus counters, a duration histogram and breaker state, as `gateway_*` |
| Keys | A master key and keys stored as SHA-256, each with a `user_path` and `allowed_models`; 401 otherwise, 400 for a model outside the list |
| Rate limits | Requests a minute per `user_path`: 429 with `Retry-After` and `X-Ratelimit-*` |
| Aliases | The `model` field is rewritten to the upstream's name; streams also get `stream_options.include_usage` |
| Retries and fallback | Per provider retries on 429, 502, 503, 504 and connection errors, then the next target; a per route attempt timeout; a breaker that opens on failures or slow calls |
| Usage | One JSON line a request: key, `user_path`, `X-Gateway-Client` (never forwarded), model, provider, status, duration, tokens |

Left out, though GoModel or LiteLLM has it:

- **Postgres.** Usage goes to a JSONL file. The `gomodel-usage` Grafana data source would have nothing to read.
- **Admin API, dashboard and key minting.** Keys are lines in the config file. `new-gomodel-key.sh` would not work.
- **Budgets.** One is configured, on models priced at millionths of a dollar a request.
- **`/v1/model/info`.** GoModel answers 404 to it today and the voice demo falls back to `/v1/models`.
- **Alert rules and dashboards.** Metric names differ again.
- TLS to providers (every upstream here is plain HTTP on the same machine), and anything else in LiteLLM.

Both read the same file, [`gateway.json`](gateway.json); `${NAME}` is replaced from the environment. It carries the
live route table and two dummy keys (`sk-bench`, and `sk-limited`, held to 3 requests a minute).

## Run it

[`parity.py`](parity.py) starts a rebuild against the mock upstream and checks every feature above, failures included.
[`bench.py`](bench.py) builds nothing: build `gw-rs:bench`, `gw-blood:bench`, `gw-tool:bench` and `gw-client:bench`
first. It starts its own LiteLLM, GoModel and Postgres with the repo's configs and dummy keys, on a private Docker
network with no published ports, and removes them at the end.

```sh
docker build -t gw-rs:bench gateway-rs && docker build -t gw-blood:bench gateway-blood
docker build -t gw-tool:bench gateway-bench/tool && docker build -t gw-client:bench - < gateway-bench/client.Dockerfile
python3 gateway-bench/bench.py      # waits while the 5-minute load is 6 or more
python3 gateway-bench/compile.py    # needs cargo and Blood 0.0.19
python3 gateway-bench/report.py
```

## Writing them

### Blood 0.0.19

- **The library's reverse proxy could not be used.** `pkg/http` has `Outcome.Pipe`, which splices an upstream onto one
  reactor thread and is close to a gateway already. A failed upstream answers 502 or 504 to the client at once, with
  no hook to retry or try another target. So the port speaks HTTP/1.1 itself over `std.sys.Net`: head parsing, chunked
  coding, keep-alive and an upstream pool, about 200 lines in `wire.blood`.
- **No async, so a thread per connection.** A fixed pool of 128 workers takes sockets off a `Channel`. It worked first
  time and held 150,000 requests a second in a probe on macOS. A client past the 128th waits.
- **No read timeout on a socket** that I found, so each connection has its own `std.sys.Poller`.
- **Linear types cost the most rewrites.** Sockets must be consumed on every path: taking one out of the pool became a
  recursive function, `if x is .Some(move v)` is not allowed, a failed `Channel.send` hands the socket back, and the
  config had to be taken apart at exit to release its mutex. The messages named the line and usually the fix.
- **Smaller refusals:** `scope(max_concurrency = ..)` takes only a literal; `move` cannot be a pattern binding in `if`;
  a literal `$` in a string is `$$`; `PoolTasks` can only be provided in `main`.
- **The compiler caught none of the one real bug**, which was mine: SSE chunks were held until the stream ended.
  `parity.py` caught it.
- **Good:** `@derive(std.Json)`, DNS, SHA-256, `Mutex` and channels were all in `std`. No third-party code at all.
- **Trust:** Blood is pre-alpha and its cryptography is unaudited, including the SHA-256 that checks keys here. This
  port also carries a hand-written HTTP parser that has only met friendly clients. Do not put it in front of anything.
- Blood 0.0.22 was released the morning of this work and was not tried.

### Rust

- axum for the server, reqwest without TLS for the upstream. Retries, fallback and streaming are straight-line code.
- The one awkward part is logging usage when a stream ends or the client leaves: it takes a hand-written `Stream` with
  the work in `Drop`.
- It compiled and passed `parity.py` without a compiler fix. Blood took eight rounds of refusals.

### Shared shortcuts

Neither rebuild parses the request into objects: both scan for the top-level `model` and splice the new name in, and
both read token counts from the last 4 KB of the answer. That is less work than LiteLLM or GoModel do, and a body that
is not valid JSON below the top level reaches the upstream unchecked.
