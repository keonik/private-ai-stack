---
type: problem
summary: Login agents, colima, bind mounts; the incidents and where each is written up.
status: active
date: 2026-12-14
---
# Recurring problem: host outages on macOS

The stack runs on a Mac with Docker in a colima VM. Each failure below is written up in `stack/README.md` (as of `keonik/private-ai-stack@a2e2ad9`); this page is the index with dates.

| Date | Failure | Fix | Write-up |
|---|---|---|---|
| 2026-09-03 | Files written from macOS raise no inotify events in a bind mount; the watcher missed a 500-file drop | Polling watcher by default (`c74e79a`) | "Scaling note" |
| 2026-09-15 | colima "running", containers healthy, host reaches none of them; every public service 502s | `colima-doctor.sh` run by keepalive (`0aa84fe`); drill run for real 2026-09-18 (`9566811`) | "When colima dies from the outside in" |
| 2026-09-18 | `colima status \| grep -q running` reads as down under `pipefail` (SIGPIPE) | Capture output, then match | same section |
| 2026-09-28 | Reboot to the login window: LaunchAgents never loaded, public endpoint down for three hours; ssh cannot start a user agent | Jobs that serve the public run as system daemons (`394c79b`, `install-daemons.sh`); `boot-check.sh` verifies without a login (`c132d3d`); it is safe over ssh because an ssh login is a Background session, so it neither loads the Aqua LaunchAgents nor spoils the test. The daemons run as the user whose files they touch, with `HOME` set: launchd gives a daemon neither, and root would read `/var/root` and write logs nobody reads | "Agents, and why the important ones are daemons" |
| 2026-09-28 | `sudo brew services start omlx` ran the engine as root with an empty model list and took ownership of Homebrew paths | Don't; the engine is a daemon as its owning user | same section |
| undated | `restore.sh` unpacked into a temp dir outside the project, which Docker Desktop cannot bind-mount (macOS `/var/folders` is not shared) | The temp dir sits under the project | `stack/scripts/restore.sh` |
| 2026-12-24 | Another project's benchmark containers filled the 6 GiB default colima VM; the OOM killer killed LiteLLM repeatedly and starved Postgres, so both gateways stalled while oMLX was fine | Negative `oom_score_adj`, limits and reservations on the gateway path; default VM to 12 GiB; benchmarks in the `ci` profile ([ADR 0008](../docs/adr/0008-the-gateway-path-is-the-oom-killers-last-pick.md)) | "When something else fills the Docker VM" |
| 2026-12-25 | An agent ran `colima restart`; the VM's host agent stayed in that session's process tree and died when the idle session was reaped 34 minutes later, so the VM was killed and restarted, the gateway gave two 5xx, and the gateway watchdog disarmed. Also, keepalive ran `compose up` every two minutes because the one-shot `gomodel-db` had exited | Restart colima from a person's terminal, not an agent's shell; the watchdog's 5xx rule needs new 5xx on two checks in a row; keepalive treats a service that exited 0 as done | "When something else fills the Docker VM" |
| undated | A one-file bind mount under virtiofs wedged the VM's bind layer until `colima restart` | Mount directories, never single files | "Monitoring something else on this machine" |

Also: `docker compose restart` does not re-read `.env`; use `up -d <svc>` (`stack/README.md`).

Related: [doc drift](problem-doc-drift.md) (the README's launchd section still leads with agents).
