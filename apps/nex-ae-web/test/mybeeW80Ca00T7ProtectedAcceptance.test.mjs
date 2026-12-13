import assert from "node:assert/strict";
import { mkdtemp, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";

import {
  CA00T7_PLAYWRIGHT_SCHEMA_VERSION,
  EXPECTED_SCREENSHOTS,
  formatSummary,
  screenshotInventory,
} from "../scripts/runMyBeeW80Ca00T7ProtectedAcceptance.mjs";

test("CA00T7 freezes a contiguous numbered screen contract", () => {
  assert.equal(CA00T7_PLAYWRIGHT_SCHEMA_VERSION, "mybee_w80_ca00t7_playwright_acceptance.v1");
  assert.equal(EXPECTED_SCREENSHOTS.length, 8);
  EXPECTED_SCREENSHOTS.forEach((name, index) => {
    assert.match(name, new RegExp(`^${String(index + 1).padStart(3, "0")}-`));
  });
});

test("CA00T7 inventory and summary remain deterministic", async t => {
  const directory = await mkdtemp(join(tmpdir(), "ca00t7-"));
  t.after(() => rm(directory, { recursive: true, force: true }));
  await writeFile(`${directory}/${EXPECTED_SCREENSHOTS[1]}`, "b");
  await writeFile(`${directory}/${EXPECTED_SCREENSHOTS[0]}`, "a");
  assert.deepEqual(await screenshotInventory(directory), EXPECTED_SCREENSHOTS.slice(0, 2));
  assert.equal(
    formatSummary({ status: "PASS", observations: { screenshot_count: 8 }, checks: { a: true } }),
    "mybee_w80_ca00t7_playwright=pass screens=8 checks=1",
  );
});
