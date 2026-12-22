---
status: accepted
summary: The deployer builds a new image beside the live one, retries its health check once, and pins a failed commit until the head moves.
governs:
  - stack/deployer/deployer.py
---

# The deployer builds beside the live container

A deploy must never leave an app down because a commit is broken.

## Rules

- **Build beside the live one first.** A broken image never touches what is serving; the live image is replaced only after the new one passes.
- **The health check is tried twice.** One blip on a home connection should not look like a failed deploy.
- **A `failed` pin stops retries.** It records a commit that failed or was rolled back, so it is not retried every minute; the next push moves the head past it.
- **Container labels match compose's.** Deployed containers carry the same label compose sets, so Alloy ships their logs to Loki labelled by app. Change one and the other with it.
