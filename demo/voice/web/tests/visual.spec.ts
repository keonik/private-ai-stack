import { expect, test, type Browser, type Page } from "@playwright/test";
import { mkdir, writeFile } from "node:fs/promises";
import path from "node:path";

// The same views on main's build (BASE_URL) and this one (APP_URL) must render the same pixels: icon and
// styling dependencies change what the page looks like without failing any behavioural test.
const APP = process.env.APP_URL ?? "http://localhost:8085";
const BASE = process.env.BASE_URL;

const VIEWS: Record<string, (page: Page) => Promise<void>> = {
  page: async () => {},
  "voice-selector": async (page) => {
    await page.getByRole("button", { name: /^Voice:/ }).click();
    await expect(page.getByRole("dialog").getByRole("option").first()).toBeVisible();
  },
  "mic-selector": async (page) => {
    await page.getByRole("button", { name: /select microphone|microphone/i }).first().click();
    await expect(page.getByPlaceholder(/search microphones/i)).toBeVisible();
  },
};

async function shoot(browser: Browser, url: string, open: (page: Page) => Promise<void>) {
  const page = await browser.newPage();
  await page.goto(url);
  await expect(page.getByRole("button", { name: /start conversation/i })).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
  await open(page);
  await page.mouse.move(0, 0);
  const shot = await page.screenshot({ fullPage: true, animations: "disabled", caret: "hide", mask: [page.locator("canvas")] });
  await page.close();
  return shot;
}

for (const [name, open] of Object.entries(VIEWS)) {
  test(`looks the same as main: ${name}`, async ({ browser }, info) => {
    test.skip(!BASE, "set BASE_URL to a running build of main");
    const file = info.snapshotPath(`${name}.png`);
    await mkdir(path.dirname(file), { recursive: true });
    await writeFile(file, await shoot(browser, BASE!, open));
    // WebKit antialiases the voice dialog's rounded corners differently from one load to the next (15 px).
    const maxDiffPixels = info.project.name === "webkit" ? 32 : 0;
    expect(await shoot(browser, APP, open)).toMatchSnapshot(`${name}.png`, { threshold: 0, maxDiffPixels });
  });
}
