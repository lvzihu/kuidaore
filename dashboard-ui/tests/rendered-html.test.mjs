import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const pageUrl = new URL("../app/page.tsx", import.meta.url);
const cssUrl = new URL("../app/globals.css", import.meta.url);

test("dashboard exposes the complete guarded trip workflow", async () => {
  const page = await readFile(pageUrl, "utf8");
  assert.match(page, /Selection Version 1/);
  assert.match(page, /Approve selection/);
  assert.match(page, /Prepare & run Planner/);
  assert.match(page, /Authorize Go Book/);
  assert.match(page, /SUBMIT_BOOKING/);
  assert.match(page, /CANCEL_BOOKING/);
  assert.match(page, /RESTORE_LOCAL_BACKUP/);
  assert.match(page, /No reservation provider will be contacted/);
  assert.match(page, /Read-only V1 demo/);
  assert.match(page, /demoMode/);
});

test("agent observability connects prompt, eval, run, and rollback evidence", async () => {
  const page = await readFile(pageUrl, "utf8");
  assert.match(page, /Agent Control Room/);
  assert.match(page, /What this prompt is tested against/);
  assert.match(page, /What the agent actually did/);
  assert.match(page, /Prompt versions/);
  assert.match(page, /rollbackAgent/);
  assert.match(page, /prompt_fingerprint/);
});

test("dashboard has responsive styles for added product surfaces", async () => {
  const css = await readFile(cssUrl, "utf8");
  assert.match(css, /\.swapDiff/);
  assert.match(css, /\.promptVersions/);
  assert.match(css, /\.backupPanel/);
  assert.match(css, /\.providerChecks/);
  assert.match(css, /prefers-reduced-motion/);
  assert.match(css, /\.demoMode \.bookingExecution button/);
  assert.match(css, /\.agentEditor \.actions button/);
});
