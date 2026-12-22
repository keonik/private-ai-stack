---
type: decision
summary: "Voice demo browser tests: why they run one at a time, against main, and with masked or tolerated regions."
status: active
date: 2026-12-19
---
# Decision: how the voice demo's browser tests are built

Recorded from comments deleted from `demo/voice/web/` at `keonik/private-ai-stack@68e8770`.

- **Why the UI tests exist.** Three UI bugs shipped that could not be seen from a terminal: a dialog that never opened, a mobile-silent reply and a speech gate that only fired for a shout. A browser catches the first class in two seconds (`tests/ui.spec.ts`).
- **One worker.** The conversation tests share one GPU; running them side by side distorts every latency they measure (`playwright.config.ts`).
- **WebKit runs only specs that need no microphone** (`ui`, `visual`, `focus`), because the fake-microphone flags are Chromium's.
- **Conversation tests hold only the filler to a deadline.** The point is that the wait is covered, not how long the answer takes: this engine's speed depends on what else the Mac has resident (measured 1 s a sentence on a quiet machine, 4-6 s with a 35B also loaded). Likewise the answer must start, eventually, but how long a whole reply takes is not a deadline the test should own.
- **Focus ring.** Radix focus handling has changed in minors (Tabs 1.2 began ringing mouse clicks). A ring after a mouse click is a visual regression no behavioural test sees: the trigger must match `:focus-visible` after the keyboard, not the mouse (`tests/focus.spec.ts`). The overlay ignores outside clicks for its first frames, so the test retries the click until it closes. A dialog hands focus back; an outside click on a popover leaves it on the page; neither may ring.
- **Same pixels as main.** The same views on main's build (`BASE_URL`) and the branch's (`APP_URL`) must render the same pixels: icon and styling dependencies change what the page looks like without failing any behavioural test (`tests/visual.spec.ts`, `tests/turn.spec.ts`).
- **Masked and tolerated regions.** The recording's length depends on when the speech gate closed, so its time readouts are masked. The scrolling pane's right edge antialiases differently between loads (2 px seen), so the spoken-turn snapshot allows 8 differing pixels (`turn.spec.ts`). WebKit antialiases the voice dialog's rounded corners differently between loads (15 px seen), so the WebKit visual comparison allows 32 and Chromium none (`visual.spec.ts`).
