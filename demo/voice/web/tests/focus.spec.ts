import { expect, test, type Locator } from "@playwright/test";

// Radix focus handling has changed in minors (Tabs 1.2 began ringing mouse clicks). A ring after a mouse click is
// a visual regression no behavioural test sees: the trigger must match :focus-visible after the keyboard, not the mouse.
const APP = process.env.APP_URL ?? "http://localhost:8085";

const ringed = (el: Locator) => el.evaluate((n) => n.matches(":focus-visible"));

const OVERLAYS = [
  { name: "voice selector (dialog)", trigger: /^Voice:/, panel: "dialog" as const },
  { name: "microphone selector (popover)", trigger: /select microphone|microphone/i, panel: "dialog" as const },
];

for (const o of OVERLAYS) {
  test(`${o.name}: focus ring follows the input device`, async ({ page }) => {
    await page.goto(APP);
    const trigger = page.getByRole("button", { name: o.trigger }).first();
    await expect(trigger).toBeVisible();

    await trigger.click();
    await expect(page.getByRole(o.panel)).toBeVisible();
    // The overlay ignores outside clicks for its first frames, so retry the click until it closes.
    await expect(async () => {
      await page.mouse.click(1, 1);
      await expect(page.getByRole(o.panel)).toBeHidden({ timeout: 500 });
    }).toPass();
    // A dialog hands focus back; an outside click on a popover leaves it on the page. Neither may ring.
    expect(await ringed(trigger), "ring after a mouse-opened overlay closes").toBe(false);

    await trigger.focus();
    await page.keyboard.press("Enter");
    await expect(page.getByRole(o.panel)).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByRole(o.panel)).toBeHidden();
    await expect(trigger).toBeFocused();
    expect(await ringed(trigger), "ring after a keyboard-opened overlay closes").toBe(true);
  });
}
