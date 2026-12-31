import assert from "node:assert/strict";
import { mkdir, mkdtemp, readFile, rm, stat } from "node:fs/promises";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import test from "node:test";
import { captureEntitlementReplay } from "../scripts/runMyBeeW80Ca00Za9i6Cancellation.mjs";

test("DR capture is opt-in and saves only accepted entitlement input without auth headers", async () => {
  const prefix = fileURLToPath(new URL("../../../reports/private/hr-dr-unit-", import.meta.url));
  await mkdir(dirname(prefix), { recursive: true, mode: 0o700 });
  const root = await mkdtemp(prefix);
  try {
    const file = resolve(root, "commands.jsonl");
    const path = "/ae-api/api/v1/hr/leave-entitlements:issue";
    await captureEntitlementReplay({}, "POST", path, { command_id: "unit" }, { status: 200 });
    await captureEntitlementReplay({ replay_commands_file: file }, "GET", path, null, { status: 200 });
    await captureEntitlementReplay({ replay_commands_file: file }, "POST", path, { command_id: "unit" }, { status: 200, body: { effect_receipt_id: "unit-receipt" } });
    const rows = (await readFile(file, "utf8")).trim().split("\n").map(JSON.parse);
    assert.deepEqual(rows, [{ method: "POST", path, payload: { command_id: "unit" }, effect_receipt_id: "unit-receipt" }]);
    assert.equal((await stat(file)).mode & 0o077, 0);
  } finally {
    await rm(root, { recursive: true, force: true });
  }
});

test("DR capture refuses nonprivate paths and missing owner receipt", async () => {
  const path = "/ae-api/api/v1/hr/leave-entitlements:issue";
  await assert.rejects(captureEntitlementReplay({ replay_commands_file: "/tmp/not-private.jsonl" }, "POST", path, {}, { status: 200, body: { effect_receipt_id: "unit" } }), /REPLAY_CAPTURE_BOUNDARY/);
  const file = fileURLToPath(new URL("../../../reports/private/never-created-unit.jsonl", import.meta.url));
  await assert.rejects(captureEntitlementReplay({ replay_commands_file: file }, "POST", path, {}, { status: 200, body: {} }), /REPLAY_CAPTURE_BOUNDARY/);
});
