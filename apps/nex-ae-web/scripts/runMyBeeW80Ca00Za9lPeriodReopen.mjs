#!/usr/bin/env node
import { randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { expect } from "@playwright/test";
import { runCancellationBrowser } from "./runMyBeeW80Ca00Za9i6Cancellation.mjs";

function requireValue(value, code) { if (!value) throw new Error("HR_HISTORY_L_" + code); }

export function requireHistory(result, period, tenant) {
  requireValue(result.schema_version === "hr.attendance-period-history.v1" && result.tenant_id === tenant
    && result.company_id === period.company_id && Array.isArray(result.items)
    && result.items.every(row => row.period_start === period.period_start && row.period_end === period.period_end), "HISTORY_SCOPE_DIFFERS");
  return result.items;
}

export function requireDecision(result, input, config, operation, prior = null) {
  requireValue(result.tenant_id === config.tenant_id && result.company_id === input.company_id
    && result.period_start === input.period_start && result.period_end === input.period_end
    && result.close_state === (operation === "reopen" ? "REOPENED" : "CLOSED")
    && /^[a-f0-9-]{36}$/i.test(result.close_id) && Number.isSafeInteger(result.revision)
    && result.revision > 0 && result.replayed === Boolean(prior)
    && (!prior || result.close_id === prior.close_id && result.revision === prior.revision), "DECISION_BINDING_DIFFERS");
}

export async function runPeriodBrowser(config, phase, env = process.env) {
  return runCancellationBrowser(config, phase, env, async ({ session, request, capture, origin, hrPath, commands, screenshots }) => {
    const page = await session("hr");
    const period = { company_id: config.company_id, period_start: config.period_start, period_end: config.period_end };
    const path = operation => `${hrPath}/attendance/periods:${operation}`;
    async function history(actor = page) {
      const result = await request(actor, "GET", `${hrPath}/attendance/period-closes?${new URLSearchParams({ ...period, scope_kind: "COMPANY", page: "1", page_size: "25" })}`);
      return requireHistory(result, period, config.tenant_id);
    }
    async function denied(operation, input, code, statuses = [409], actor = page) {
      const result = await request(actor, "POST", path(operation), input, statuses);
      if (code) requireValue(result.error_code === code, `DENIAL_DIFFERS:${result.error_code}`);
    }
    async function screen(label) {
      await page.goto(origin + "/attendance-operations", { waitUntil: "domcontentloaded" });
      await expect(page.getByRole("heading", { name: "근태 운영", exact: true })).toBeVisible();
      await page.getByRole("textbox", { name: "시작일", exact: true }).fill(config.period_start.replaceAll("-", "/"));
      await page.getByRole("textbox", { name: "종료일", exact: true }).fill(config.period_end.replaceAll("-", "/"));
      await page.getByRole("button", { name: "새로고침", exact: true }).click();
      await expect(page.getByRole("alert")).toHaveCount(0);
      const rows = await history();
      const section = page.getByRole("region", { name: "월 마감 이력", exact: true });
      await expect(section.getByRole("row")).toHaveCount(rows.length + 1);
      await expect(section.getByRole("row").nth(1).getByRole("cell").nth(1)).toHaveText(String(rows[0].revision));
      await capture(page, label);
      return rows;
    }
    async function confirmed(operation, button) {
      const awaited = page.waitForResponse(reply => reply.request().method() === "POST" && new URL(reply.url()).pathname === path(operation));
      await button.click();
      const response = await awaited, input = response.request().postDataJSON(), result = await response.json();
      requireValue(response.ok(), `CONFIRMATION_FAILED:${operation}:${response.status()}:${result.error_code}`);
      requireDecision(result, input, config, operation);
      commands.push({ method: "POST", path: path(operation), status: response.status(), close_id: result.close_id });
      await expect(page.getByText(operation === "reopen" ? "월마감이 재개방되었습니다." : "월마감이 완료되었습니다.", { exact: true })).toBeVisible();
      return { operation, input, result };
    }
    async function replay(entry) {
      requireDecision(await request(page, "POST", path(entry.operation), entry.input), entry.input, config, entry.operation, entry.result);
    }
    if (phase === "reopen-reclose") {
      const initial = await screen("original-closed-history");
      requireValue(initial.length === 1 && initial[0].close_id === config.expected_close_id && initial[0].close_state === "CLOSED", "INITIAL_CLOSE_DIFFERS");
      const reopen = { ...period, operation_id: randomUUID(), expected_close_id: initial[0].close_id, reason: "월마감 확인 후 재개방 검토" };
      const preview = await request(page, "POST", path("preview-close"), period);
      requireValue(preview.ready_to_close, "PREVIEW_UNRESOLVED");
      const close = { ...period, operation_id: randomUUID(), expected_preview_hash: preview.preview_hash };
      for (const actor of [await session("admin"), await session("custodian")]) {
        for (const [operation, input] of [["reopen", reopen], ["close", close]]) await denied(operation, input, "ae.attendance_period_authority_required", [403], actor);
      }
      const { reason, ...missingReason } = reopen;
      await denied("reopen", missingReason, null, [422]);
      await denied("reopen", { ...reopen, reason: " " }, null, [422]);
      await denied("reopen", { ...reopen, company_id: randomUUID() }, null, [403]);
      await denied("reopen", { ...reopen, expected_close_id: randomUUID() }, "ATTENDANCE_REOPEN_STALE");
      await denied("close", close, "ATTENDANCE_PERIOD_ALREADY_CLOSED");
      await denied("close", { ...close, expected_preview_hash: "sha256:" + "0".repeat(64) }, "ATTENDANCE_PREVIEW_STALE");
      await denied("close", { ...period, operation_id: randomUUID() }, null, [422]);
      await page.getByRole("button", { name: "마감 재개방", exact: true }).click();
      let dialog = page.getByRole("dialog", { name: "월마감 재개방", exact: true });
      await expect(dialog.getByRole("button", { name: "재개방 확정", exact: true })).toBeDisabled();
      await capture(page, "reopen-requires-reason");
      await dialog.getByLabel(/재개방 사유/).fill(reason);
      await capture(page, "reopen-explicit-review-before-cancel");
      await dialog.getByRole("button", { name: "취소", exact: true }).click();
      requireValue(JSON.stringify(await history()) === JSON.stringify(initial), "CANCEL_CHANGED_HISTORY");
      await page.getByRole("button", { name: "마감 재개방", exact: true }).click();
      dialog = page.getByRole("dialog", { name: "월마감 재개방", exact: true });
      await dialog.getByLabel(/재개방 사유/).fill(reason);
      await capture(page, "reopen-confirmation");
      const opened = await confirmed("reopen", dialog.getByRole("button", { name: "재개방 확정", exact: true }));
      await replay(opened);
      await denied("reopen", { ...opened.input, reason: "Changed replay reason" }, "ATTENDANCE_PERIOD_OPERATION_CONFLICT");
      await denied("reopen", { ...opened.input, operation_id: randomUUID() }, "ATTENDANCE_PERIOD_NOT_CLOSED");
      const openedHistory = await screen("reopened-linked-revision");
      requireValue(openedHistory.length === 2 && openedHistory[0].close_id === opened.result.close_id, "REOPEN_HISTORY_DIFFERS");
      await page.getByRole("button", { name: "마감 미리보기", exact: true }).click();
      await page.getByRole("button", { name: "월마감 확인", exact: true }).click();
      dialog = page.getByRole("dialog", { name: "월마감 확인", exact: true });
      await expect(dialog.getByRole("button", { name: "마감 확정", exact: true })).toBeDisabled();
      await capture(page, "reclose-requires-user-acknowledgement");
      await dialog.getByRole("button", { name: "취소", exact: true }).click();
      requireValue(JSON.stringify(await history()) === JSON.stringify(openedHistory), "RECLOSE_CANCEL_CHANGED_HISTORY");
      await page.getByRole("button", { name: "월마감 확인", exact: true }).click();
      dialog = page.getByRole("dialog", { name: "월마감 확인", exact: true });
      await dialog.getByRole("checkbox").check();
      await capture(page, "reclose-confirmation-acknowledged");
      const reclosed = await confirmed("close", dialog.getByRole("button", { name: "마감 확정", exact: true }));
      await replay(reclosed);
      await denied("close", { ...reclosed.input, expected_preview_hash: "sha256:" + "0".repeat(64) }, "ATTENDANCE_PERIOD_OPERATION_CONFLICT");
      await denied("reopen", { ...opened.input, operation_id: randomUUID() }, "ATTENDANCE_REOPEN_STALE");
      const final = await screen("reclosed-three-revision-history");
      requireValue(final.length === 3 && final[0].close_id === reclosed.result.close_id, "RECLOSE_HISTORY_DIFFERS");
      await page.setViewportSize({ width: 390, height: 844 });
      await capture(page, "reclosed-mobile-history");
      return { status: "PASS", entries: [opened, reclosed], initial, final, explicit_confirmations: true,
        cancel_no_mutation: true, non_hr_denied: true, stale_and_changed_denied: true, commands, screenshots };
    }
    if (phase === "restart") {
      for (const entry of config.period_commands) await replay(entry);
      const [opened, closed] = config.period_commands;
      await denied("reopen", { ...opened.input, reason: "Changed after restart" }, "ATTENDANCE_PERIOD_OPERATION_CONFLICT");
      await denied("reopen", { ...opened.input, operation_id: randomUUID() }, "ATTENDANCE_REOPEN_STALE");
      await denied("close", { ...closed.input, expected_preview_hash: "sha256:" + "0".repeat(64) }, "ATTENDANCE_PERIOD_OPERATION_CONFLICT");
      await denied("close", { ...closed.input, operation_id: randomUUID() }, "ATTENDANCE_PERIOD_ALREADY_CLOSED");
      const rows = await screen("same-closed-history-after-owner-worker-restart");
      requireValue(rows.length === 3 && rows[0].close_id === closed.result.close_id, "RESTART_CLOSE_DIFFERS");
      return { status: "PASS", latest_close_id: rows[0].close_id, exact_replay: true, stale_and_changed_denied: true, commands, screenshots };
    }
    throw new Error("HR_HISTORY_L_UNKNOWN_PHASE");
  });
}

if (process.argv[1] && fileURLToPath(import.meta.url) === resolve(process.argv[1])) {
  const config = JSON.parse(await readFile(process.env.NEX_HR_SETUP_PROFILE_FILE, "utf8"));
  const result = await runPeriodBrowser(config, process.env.NEX_HR_SETUP_PHASE);
  console.log(JSON.stringify(result));
  process.exitCode = result.status === "PASS" ? 0 : 1;
}
