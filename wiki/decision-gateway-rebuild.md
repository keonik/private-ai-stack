---
type: decision
summary: "Rust and Blood rebuilds of the used gateway features are a measured comparison, not a deployment; GoModel stays."
status: active
date: 2026-12-24
---
# Decision: the gateway rebuilds are not deployed

`gateway-rs/` and `gateway-blood/` hold the gateway features this stack uses, and [`gateway-bench/`](../gateway-bench/README.md) the measurements, notes on writing each, and what was left out. Related: [GoModel as the gateway](decision-gomodel-gateway.md).

- Both are far lighter than GoModel, but the saving is tens of MiB and microseconds at this host's traffic.
- Both lack Postgres usage, the admin API and budgets.
- Blood is pre-alpha with unaudited cryptography, and its port carries a hand-written HTTP parser.

Traps found: `axum::serve` leaves Nagle's algorithm on, which held Rust to 856 streams a second until `TCP_NODELAY` was set. `pkg/http`'s `Outcome.Pipe` has no hook to retry or fail over.
