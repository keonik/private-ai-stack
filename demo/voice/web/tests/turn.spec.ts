import { expect, test, type Page } from "@playwright/test";
import { mkdir, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

// One spoken turn with /api/talk stubbed, so the transcript and the recording's player are checked without a
// model behind the app.
const HERE = path.dirname(fileURLToPath(import.meta.url));
const APP = process.env.APP_URL ?? "http://localhost:8085";
const BASE = process.env.BASE_URL;

test.use({
  launchOptions: {
    args: [
      "--use-fake-ui-for-media-stream",
      "--use-fake-device-for-media-stream",
      `--use-file-for-fake-audio-capture=${path.join(HERE, "fixtures", "turn.wav")}`,
      "--autoplay-policy=no-user-gesture-required",
    ],
  },
});

const sse = (...events: object[]) => events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join("");

/** Opens the page, speaks the fixture into it and waits for the stubbed turn to show. */
async function speak(page: Page, url: string) {
  await page.addInitScript(() => {
    localStorage.setItem("lab", JSON.stringify({ reply: "eager", barge: "off", fillers: "off", endOfTurn: 700,
      turn: "pause", transcript: "written" }));
  });
  await page.route("**/api/talk", (route) =>
    route.fulfill({
      contentType: "text/event-stream",
      body: sse(
        { type: "proceed", at: 0.01 },
        { type: "heard", text: "why is the sky blue", at: 0.1, realtime: 20, model: "stub",
          segments: [{ text: "why is the sky", startSecond: 0, endSecond: 0.8 },
                     { text: "blue", startSecond: 0.8, endSecond: 1.2 }] },
        { type: "sentence", i: 0, text: "Sunlight scatters off the air." },
        { type: "done", at: 0.3 },
      ),
    })
  );
  await page.goto(url);
  await page.getByRole("button", { name: /start conversation/i }).click();
  const you = page.locator("[data-slot='transcription']").first();
  await expect(you.locator("[data-slot='transcription-segment']")).toHaveText(["why is the sky", "blue"], { timeout: 20_000 });
  await expect(page.getByText("Sunlight scatters off the air.")).toBeVisible();
  return you;
}

test("a spoken turn shows a clickable transcript and a player for the recording", async ({ page }) => {
  test.setTimeout(40_000);
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const you = await speak(page, APP);

  const player = page.locator("[data-slot='audio-player']").first();
  await expect(player.locator("media-play-button")).toBeVisible();
  await expect(player.locator("media-time-range")).toBeVisible();
  const time = player.locator("[data-slot='audio-player-time-display']");
  await expect(time).toHaveClass(/\bbg-transparent\b/);
  await expect(time).not.toHaveClass(/\bbg-muted\b/);

  await you.getByRole("button", { name: "blue" }).click();
  const audio = player.locator("audio");
  await expect.poll(() => audio.evaluate((a: HTMLAudioElement) => a.currentTime)).toBeGreaterThanOrEqual(0.8);
  await expect(you.getByRole("button", { name: "blue" })).toHaveAttribute("data-active", "true");
  expect(errors, `page errors: ${errors.join(" | ")}`).toHaveLength(0);
});

test("the spoken turn looks the same as main", async ({ browser }, info) => {
  test.skip(!BASE, "set BASE_URL to a running build of main");
  test.setTimeout(60_000);
  const shoot = async (url: string) => {
    const page = await browser.newPage();
    await speak(page, url);
    await page.mouse.move(0, 0);
    const pane = page.locator("section[aria-label='Conversation']");
    // The recording's length depends on when the speech gate closed, so its time readouts are masked.
    const shot = await pane.screenshot({ animations: "disabled", caret: "hide",
      mask: [pane.locator("media-time-display, media-time-range")] });
    await page.close();
    return shot;
  };
  const file = info.snapshotPath("spoken-turn.png");
  await mkdir(path.dirname(file), { recursive: true });
  await writeFile(file, await shoot(BASE!));
  // The scrolling pane's right edge antialiases differently between loads (2 px seen).
  expect(await shoot(APP)).toMatchSnapshot("spoken-turn.png", { threshold: 0, maxDiffPixels: 8 });
});
