#!/usr/bin/env node
import { readFile } from "node:fs/promises";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { expect } from "@playwright/test";
import { runCancellationBrowser } from "./runMyBeeW80Ca00Za9i6Cancellation.mjs";

export async function runLogicalDrBrowser(config, phase, env = process.env) {
  if (!["restored", "restarted-again"].includes(phase)) return runCancellationBrowser(config, phase, env);
  return runCancellationBrowser(config, phase, env, async ({ session, request, capture, documentScreen, ea, hrPath, screenshots, commands }) => {
    const page = await session("hr"), id = config.fault_cancellation.document_id;
    let current;
    await expect.poll(async () => {
      current = await request(page, "GET", `${hrPath}/leave-cancellations/${id}`);
      return current.effect_state === "APPLIED" && current.delivery_state === "PUBLISHED";
    }, { timeout: 120_000 }).toBe(true);
    if (current.event_id !== config.fault_cancellation.status.event_id || current.event_payload_hash !== config.fault_cancellation.status.event_payload_hash) throw new Error("HR_DR_RESTORED_EVENT_DIFFERS");
    const lines = (await readFile(config.replay_commands_file, "utf8")).trim().split("\n").map(line => JSON.parse(line));
    if (!lines.length) throw new Error("HR_DR_NO_REAL_REPLAY_INPUT");
    for (const input of lines) {
      if (input.method !== "POST" || input.path !== `${hrPath}/leave-entitlements:issue`) throw new Error("HR_DR_REPLAY_PATH_REFUSED");
      const reply = await request(page, input.method, input.path, input.payload);
      if (reply.effect_receipt_id !== input.effect_receipt_id) throw new Error("HR_DR_ENTITLEMENT_REPLAY_CHANGED");
      await request(page, input.method, input.path, { ...input.payload, reason: input.payload.reason + " changed replay" }, [409]);
    }
    const history = await request(page, "GET", `${hrPath}/attendance/period-closes?${new URLSearchParams({ company_id: config.company_id, period_start: config.period_start, period_end: config.period_end, scope_kind: "COMPANY", page: "1", page_size: "25" })}`);
    if (!history.items?.some(row => row.close_id === config.expected_close_id && row.close_state === "CLOSED")) throw new Error("HR_DR_CONFIRMED_CLOSE_LOST");
    await documentScreen(page, await request(page, "GET", `${ea}/documents/${id}`));
    await page.getByRole("button", { name: "반영 상태 새로고침", exact: true }).click();
    await expect(page.getByText("반영: 반영 완료", { exact: true })).toBeVisible();
    await capture(page, phase === "restored" ? "restored-pending-event-applied-with-public-replay" : "second-restart-same-approved-state");
    await request(await session("admin"), "GET", `${hrPath}/leave-cancellations/${id}`, null, [403]);
    return { status: "PASS", event_id: current.event_id, event_payload_hash: current.event_payload_hash,
      actual_public_entitlement_replay_count: lines.length, changed_replay_denied: true,
      confirmed_close_preserved: true, admin_not_hr: true, screenshots, commands };
  });
}

if (process.argv[1] && fileURLToPath(import.meta.url) === resolve(process.argv[1])) {
  const config = JSON.parse(await readFile(process.env.NEX_HR_SETUP_PROFILE_FILE, "utf8"));
  const result = await runLogicalDrBrowser(config, process.env.NEX_HR_SETUP_PHASE);
  console.log(JSON.stringify(result));
  process.exitCode = result.status === "PASS" ? 0 : 1;
}
