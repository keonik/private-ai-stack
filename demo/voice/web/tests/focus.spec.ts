import { expect, test, type Locator } from "@playwright/test";

const APP = process.env.APP_URL ?? "http://localhost:8085";

const ringed = (el: Locator) => el.evaluate((n) => n.matches(":focus-visible"));

const OVERLAYS = [
  { name: "voice selector (dialog)", trigger: /^Voice:/ },
  { name: "microphone selector (popover)", trigger: /select microphone|microphone/i },
];

for (const o of OVERLAYS) {
  test(`${o.name}: focus ring follows the input device`, async ({ page }) => {
    await page.goto(APP);
    const trigger = page.getByRole("button", { name: o.trigger }).first();
    await expect(trigger).toBeVisible();

    await trigger.click();
    await expect(page.getByRole("dialog")).toBeVisible();
    await expect(async () => {
      await page.mouse.click(1, 1);
      await expect(page.getByRole("dialog")).toBeHidden({ timeout: 500 });
    }).toPass();
    expect(await ringed(trigger), "ring after a mouse-opened overlay closes").toBe(false);

    await trigger.focus();
    await page.keyboard.press("Enter");
    await expect(page.getByRole("dialog")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toBeHidden();
    await expect(trigger).toBeFocused();
    expect(await ringed(trigger), "ring after a keyboard-opened overlay closes").toBe(true);
  });
}
