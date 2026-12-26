---
status: accepted
summary: The gateway, its Postgres and LiteLLM carry a negative oom_score_adj and a memory limit, the default colima VM has 12 GiB, and benchmark or trial containers belong in a colima profile of their own.
governs:
  - stack/compose.yaml
---

# The gateway path is the OOM killer's last pick

On 2026-12-24 at 10:44 the default colima VM (6 GiB, shared by every project on the Mac) ran out of memory. In the twenty minutes before, another project's benchmark run started about thirty-five app-and-database pairs, dozens of trial containers and several image builds in it. The kernel OOM killer then killed LiteLLM, the largest container, again and again until about 11:08, and Postgres workers with it, so GoModel stalled on its database too. oMLX runs on the host and stayed healthy; the gateway watchdog rolled back and the soak clock restarted.

## Rules

- **Protect the path a request takes.** `postgres` and `gomodel` carry `oom_score_adj: -900`, `litellm` `-500` while it exists. Anything else, this stack's dashboards included, dies first. Do not raise these toward zero to make room for something else.
- **Every protected service has a limit and a reservation.** The limit is well above its seven-day peak (LiteLLM 1.4 GiB, Postgres 0.4 GiB, GoModel 0.1 GiB, measured 2026-12-24 from `container_memory_bytes`), so a leak in one protected service is killed inside its own cgroup rather than turning the whole VM over. The reservation is what it needs to keep serving when the VM is short. Re-measure before lowering either.
- **The default VM has 12 GiB.** It idles at about 3 GiB used of 6 GiB with no swap; LiteLLM's retirement frees 1.1 GiB, but a burst like the one above needs more than double the idle use. The Mac has 128 GiB and kept about 29 GiB free with the models loaded, so 12 GiB costs little. The size lives in `~/.colima/default/colima.yaml`, outside the repo, and changing it restarts the VM.
- **Benchmarks, trials and throwaway builds run in their own VM.** The `ci` colima profile (6 CPU, 6 GiB since 2026-12-26, owner-approved; it was 12 CPU and 12 GiB) exists for this; use `docker --context colima-ci` or `DOCKER_CONTEXT=colima-ci`. Its size lives outside this repo, like the default VM's. This repo cannot enforce it for other projects, so the protections above must hold on their own.

Applying the compose keys recreates the containers. `docker update --memory --memory-reservation` and writing `/proc/<pid>/oom_score_adj` inside the VM give the same protection to running containers without a restart, until they are next recreated.
