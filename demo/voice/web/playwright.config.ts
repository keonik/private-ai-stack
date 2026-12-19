import { defineConfig } from "@playwright/test";

const fakeMedia = ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"];

export default defineConfig({
  testDir: "./tests",
  timeout: 20_000,
  workers: 1,
  use: { headless: true },
  snapshotPathTemplate: "test-results/snapshots/{arg}-{projectName}{ext}",
  projects: [
    { name: "chromium", use: { browserName: "chromium", launchOptions: { args: fakeMedia } } },
    { name: "webkit", use: { browserName: "webkit" }, testMatch: /(ui|visual|focus)\.spec\.ts/ },
  ],
  reporter: [["list"]],
});
