---
status: accepted
summary: The host watchdogs repair crashes but leave a deliberately stopped Docker or colima alone, and repair only on strong evidence and not repeatedly.
governs:
  - stack/scripts/colima-doctor.sh
  - stack/scripts/keepalive.sh
  - stack/scripts/docker-boot.sh
---

# Watchdogs never undo an operator stop

Stopping Docker or colima is an operator decision, not a fault. `keepalive.sh` (every five minutes) does nothing when Docker is down. `colima-doctor.sh` does nothing when colima is stopped. `docker-boot.sh` runs once at login, because a reboot is not a decision, and starts colima only if the engine is unreachable, so it never fights a deliberate `colima stop` later in the day.

## Rules

- **The doctor runs first in `keepalive.sh`.** A colima whose host-side plumbing is dead looks like every service down at once and cannot be fixed by anything below it. The check is cheap and usually silent.
- **Diagnosis needs many ports.** One dead port is an app's problem; every published port at once is the plumbing. A restarting container or a busy moment must not count, so the check needs more than one thing wrong.
- **A one-shot that finished is not down.** `keepalive.sh` counts a service that exited with code 0 as done, so a setup job such as `gomodel-db` does not trigger `docker compose up` every run, and a service stopped cleanly stays stopped.
- **A restart is never repeated inside the cooldown.** A machine that cannot recover reports instead of thrashing; a loop of restarts helps nobody.
- **Restore what was running.** Containers without a restart policy (a scratch database, say) do not come back on their own, so the doctor notes what ran inside the VM, which still works when the host side does not, and starts them after the restart.
- **The drill forces only the diagnosis.** `COLIMA_DOCTOR_FORCE` makes it believe the plumbing is dead; the restart, what comes back and the final check stay real, or the rehearsal proves nothing. `COLIMA_DOCTOR_DRY=1` stops before the restart.
