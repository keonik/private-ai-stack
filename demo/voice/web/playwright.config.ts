import { defineConfig } from "@playwright/test";

const fakeMedia = ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"];

export default defineConfig({
  testDir: "./tests",
  timeout: 20_000,
  workers: 1, // the conversation tests share one GPU; running them side by side distorts every latency they measure
  use: { headless: true },
  snapshotPathTemplate: "test-results/snapshots/{arg}-{projectName}{ext}",
  projects: [
    { name: "chromium", use: { browserName: "chromium", launchOptions: { args: fakeMedia } } },
    // The fake-microphone flags are Chromium's, so WebKit runs the specs that need no microphone input.
    { name: "webkit", use: { browserName: "webkit" }, testMatch: /(ui|visual|focus)\.spec\.ts/ },
  ],
  reporter: [["list"]],
});
