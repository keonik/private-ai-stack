---
type: problem
summary: Deleting a model from the engine breaks callers, warm-ups and alerts unless every list follows.
status: active
date: 2026-12-14
---
# Recurring problem: model retirement

Models on the engine change often (18 commits touched `stack/litellm/config.yaml` from 2026-09-18 to 2026-09-30, and more on 2026-12-05/06). Each deletion has to reach every list that names the model, or something keeps calling it.

| Date | What broke or nearly broke | Fix |
|---|---|---|
| 2026-09-18/19 | Clients holding retired names would 404 | Retired names answer on the default model (`086fc5a`, `10a537d`) |
| 2026-09-19 | The voice demo kept a hardcoded model list | It discovers models from the engine (`93d0202`) |
| 2026-09-30 | Pointing two names at one new build made the demo read every dense route as an alias and drop the option | A canonical route whose served name matches the model (`5602925`) |
| 2026-12-05/06 | Models deleted from the engine's model directory; the demo kept its last engine list and warmed a deleted speech model, and "Model requests failing" fired and resolved every few minutes for days | Router lists only what the engine serves (`69aaee2`); the demo drops vanished engines (`0a09f34`); the alert counts 5xx only and the warm-up alert is retired (`d865388`) |
| 2026-12-05 | An embedding model was deleted by mistake and restored | Restored; comment in `stack/litellm/config.yaml` at `a2e2ad9` |

Checklist when deleting a model (inferred from the rows above, 2026-12-14): remove or alias its route in `stack/litellm/config.yaml`, check the demo's discovery and warm-up, check `local/*` friendly names still point at something served, move `is_pinned` to the replacement if the retired model was pinned ([cold loads](problem-cold-loads.md)), and regenerate alerts with `stack/observability/grafana/build_alerts.py` if a rule watched it.

Related: [backends and model names](decision-backends-and-model-names.md), [cold loads](problem-cold-loads.md).
