#!/usr/bin/env node
import { readFile } from "node:fs/promises";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { expect } from "@playwright/test";
import { runCancellationBrowser } from "./runMyBeeW80Ca00Za9i6Cancellation.mjs";

export async function runAckLossBrowser(config, phase, env = process.env) {
  if (!["pending", "applied"].includes(phase)) return runCancellationBrowser(config, phase, env);
  return runCancellationBrowser(config, phase, env, async ({ session, request, capture, documentScreen, ea, hrPath, screenshots, commands }) => {
    const page = await session("hr"), id = config.fault_cancellation.document_id;
    const expectedDelivery = phase === "pending" ? "PENDING" : "PUBLISHED";
    const statusPath = `${hrPath}/leave-cancellations/${id}`;
    const first = await request(page, "GET", statusPath);
    const repeated = await request(page, "GET", statusPath);
    if (first.effect_state !== "APPLIED" || repeated.effect_state !== "APPLIED"
      || first.delivery_state !== expectedDelivery || repeated.delivery_state !== expectedDelivery
      || first.event_id !== config.fault_cancellation.status.event_id
      || repeated.event_id !== first.event_id
      || first.event_payload_hash !== config.fault_cancellation.status.event_payload_hash
      || repeated.event_payload_hash !== config.fault_cancellation.status.event_payload_hash) throw new Error("HR_ACK_LOSS_PUBLIC_IDENTITY_DIFFERS");
    await documentScreen(page, await request(page, "GET", `${ea}/documents/${id}`));
    await page.getByRole("button", { name: "반영 상태 새로고침", exact: true }).click();
    await expect(page.getByText("반영: 반영 완료", { exact: true })).toBeVisible();
    await capture(page, phase === "pending" ? "hr-committed-eos-ack-unconfirmed" : "same-event-published-after-owner-worker-restart");
    if (phase === "applied") {
      const original = await request(page, "GET", `${hrPath}/leave-cancellations/originals/${config.originals[0].document_id}`);
      if (!original.days.every(day => day.remaining_minutes === 0 && day.committed_cancelled_minutes === day.original_minutes)) throw new Error("HR_ACK_LOSS_COMPENSATION_DIFFERS");
      await request(await session("admin"), "GET", statusPath, null, [403]);
    }
    return { status: "PASS", effect_state: "APPLIED", delivery_state: expectedDelivery, event_id: first.event_id,
      event_payload_hash: first.event_payload_hash, repeated_public_read: true, screenshots, commands };
  });
}

if (process.argv[1] && fileURLToPath(import.meta.url) === resolve(process.argv[1])) {
  const config = JSON.parse(await readFile(process.env.NEX_HR_SETUP_PROFILE_FILE, "utf8"));
  const result = await runAckLossBrowser(config, process.env.NEX_HR_SETUP_PHASE);
  console.log(JSON.stringify(result));
  process.exitCode = result.status === "PASS" ? 0 : 1;
}
