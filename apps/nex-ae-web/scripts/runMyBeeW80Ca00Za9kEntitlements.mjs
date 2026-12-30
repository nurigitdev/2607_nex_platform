#!/usr/bin/env node
import { createHash, randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { expect } from "@playwright/test";
import { runCancellationBrowser } from "./runMyBeeW80Ca00Za9i6Cancellation.mjs";

const hash = value => `sha256:${createHash("sha256").update(JSON.stringify(value)).digest("hex")}`;

export function entitlementInput(config, item, { prior = null, quantity = item.opening_minutes, label = "opening" } = {}) {
  return { command_id: randomUUID(), company_id: config.company_id, employee_ref: config.hr_user,
    leave_class: item.leave_class, period_start: config.entitlement_start, period_end: config.entitlement_end,
    effective_date: config.entitlement_start, quantity_minutes: quantity,
    source_kind: prior ? "CORRECTION" : "OPENING_BALANCE", prior_event_id: prior,
    source_reference: `input:${config.tenant_id}:${item.leave_class}:${label}`, source_revision: 1,
    source_hash: hash({ declared_input: item.leave_class, quantity, label }),
    policy_reference: "declared-installed-entitlement-input", policy_version: 1,
    policy_hash: hash({ declared_policy_input: item.leave_class }), reason: `공개 HR 권한으로 검토한 ${label}` };
}

export function requireResult(result, input, config, operation, first = null) {
  if (result.schema_version !== "hr.leave-entitlement-result.v1" || result.tenant_id !== config.tenant_id
    || result.company_id !== input.company_id || result.employee_ref !== input.employee_ref
    || result.command_id !== input.command_id || result.canonical_operation_id !== "HR.LEAVE_ENTITLEMENT." + operation
    || !/^[0-9a-f-]{36}$/.test(result.effect_receipt_id) || !/^[0-9a-f-]{36}$/.test(result.leave_event_id)
    || !/^sha256:[0-9a-f]{64}$/.test(result.effect_semantic_hash)
    || result.replayed !== Boolean(first)
    || (first && ["effect_receipt_id", "leave_event_id", "effect_semantic_hash"].some(key => result[key] !== first[key]))) throw new Error("HR_HISTORY_K_RESULT_BINDING_DIFFERS");
}

export async function runEntitlementBrowser(config, phase, env = process.env) {
  return runCancellationBrowser(config, phase, env, async ({ session, request, capture, origin, hrPath, adminPath, commands, screenshots }) => {
    const requireValue = (value, code) => { if (!value) throw new Error("HR_HISTORY_K_" + code); };
    const path = operation => `${hrPath}/leave-entitlements:${operation.toLowerCase()}`;
    const role = "hr-manual-entitlement-adjust";
    async function denied(page, input, code, allowed = [409], operation = "ADJUST") {
      const response = await request(page, "POST", path(operation), input, allowed);
      requireValue(response.error_code === code, `DENIAL_DIFFERS:${response.error_code || "missing"}`);
    }
    async function accepted(page, input, operation, actor) {
      const copies = await Promise.all(Array.from({ length: 3 }, () => request(page, "POST", path(operation), input)));
      const first = copies.filter(row => row.replayed === false);
      requireValue(first.length === 1, "CONCURRENT_COMMAND_HAS_NO_UNIQUE_WINNER");
      const result = first[0];
      requireResult(result, input, config, operation);
      for (const copy of copies) requireResult(copy, input, config, operation, copy.replayed ? result : null);
      await denied(page, { ...input, reason: "Changed replay" }, "HR_ENTITLEMENT_REPLAY_CONFLICT", [409], operation);
      return { input, result, operation, actor, concurrent_duplicate_replay: true };
    }
    async function balances(expected, label) {
      const page = await session("hr");
      const query = new URLSearchParams({ company_id: config.company_id, period_start: config.period_start, period_end: config.period_end });
      const current = await request(page, "GET", `${hrPath}/attendance/self?${query}`);
      requireValue(current.employee_ref === config.hr_user && current.leave_balances.length === config.entitlements.length, "SELF_SCOPE_DIFFERS");
      for (const item of config.entitlements) {
        const balance = current.leave_balances.find(row => row.leave_class === item.leave_class);
        requireValue(balance?.basis === "PROVEN_ENTITLEMENT_ONLY" && balance.available_minutes === expected[item.leave_class]
          && balance.usable_minutes === expected[item.leave_class] && balance.reserved_minutes === 0, "BALANCE_DIFFERS");
      }
      await page.goto(origin + "/attendance", { waitUntil: "domcontentloaded" });
      await expect(page.getByRole("heading", { name: "내 근태", exact: true })).toBeVisible();
      await page.getByRole("textbox", { name: "시작일", exact: true }).fill(config.period_start.replaceAll("-", "/"));
      await page.getByRole("textbox", { name: "종료일", exact: true }).fill(config.period_end.replaceAll("-", "/"));
      await page.getByRole("button", { name: "새로고침", exact: true }).click();
      await expect(page.getByRole("alert")).toHaveCount(0);
      const summary = page.getByLabel("휴가 잔여 현황", { exact: true });
      const expectedText = [...config.entitlements].sort((a, b) => a.leave_class.localeCompare(b.leave_class)).map(item => {
        const minutes = expected[item.leave_class];
        return `${Math.floor(minutes / 60)}시간 ${minutes % 60}분`;
      });
      await expect(summary.locator("strong")).toHaveText(expectedText);
      await capture(page, label);
      return current.leave_balances;
    }
    if (phase === "provision") {
      const admin = await session("admin"), ungranted = await session("custodian");
      const sample = entitlementInput(config, config.entitlements[0], { prior: randomUUID(), quantity: 1 });
      for (const page of [admin, ungranted]) await denied(page, sample, "ae.entitlement_authority_required", [403]);
      const delegation = await request(admin, "PUT", `${adminPath}/authorization/roles/${role}`, { command_id: randomUUID(), scopes: ["hr:leave-entitlement:adjust"], expected_revision: 0 }, [403]);
      requireValue(delegation.error_code === "oa.tenant_authorization_forbidden", "DELEGATION_GUARD_DIFFERS");
      requireValue((await request(admin, "GET", `${adminPath}/users/${config.hr_user}`)).user.lifecycle_state === "ACTIVE", "HR_PROFILE_NOT_ACTIVE");
      await admin.goto(origin + "/tenant-administration", { waitUntil: "domcontentloaded" });
      await admin.getByRole("tab", { name: "조직도", exact: true }).click();
      await expect(admin.getByRole("table", { name: "조직 소속", exact: true }).getByRole("cell", { name: config.hr_user, exact: true })).toBeVisible();
      await capture(admin, "existing-hr-profile-and-nonhr-authority-denials");
      return { status: "PASS", existing_profile_reused: true, admin_not_hr: true, ungranted_operator_denied: true, delegation_guard_preserved: true, commands, screenshots };
    }
    if (phase === "openings") {
      const hr = await session("hr"), operator = await session("custodian"), entries = [];
      for (const item of config.entitlements) {
        const input = entitlementInput(config, item);
        await denied(operator, input, "ae.entitlement_authority_required", [403], "ISSUE");
        entries.push(await accepted(hr, input, "ISSUE", config.hr_user));
      }
      const expected = Object.fromEntries(config.entitlements.map(item => [item.leave_class, item.opening_minutes]));
      return { status: "PASS", entries, balances: await balances(expected, "opening-proven-entitlements"), commands, screenshots };
    }
    if (phase === "adjustments") {
      const operator = await session("hr"), ungranted = await session("custodian"), entries = [];
      const expected = Object.fromEntries(config.entitlements.map(item => [item.leave_class, item.opening_minutes]));
      for (const item of config.entitlements) {
        const opening = config.entitlement_commands.find(row => row.input.leave_class === item.leave_class);
        let prior = opening.result.leave_event_id;
        for (const [label, quantity] of [["increase", config.increase_minutes], ["decrease", -config.decrease_minutes]]) {
          const input = entitlementInput(config, item, { prior, quantity, label });
          const entry = await accepted(operator, input, "ADJUST", config.hr_user);
          entries.push(entry); prior = entry.result.leave_event_id; expected[item.leave_class] += quantity;
          await denied(ungranted, input, "ae.entitlement_authority_required", [403]);
          await balances(expected, `${item.leave_class}-${label}-balance`);
        }
        await denied(operator, entitlementInput(config, item, { prior, quantity: -expected[item.leave_class] - 1, label: "overdraw" }), "LEAVE_BALANCE_INSUFFICIENT");
        await denied(operator, entitlementInput(config, item, { prior: randomUUID(), quantity: 1, label: "missing-prior" }), "HR_ENTITLEMENT_PRIOR_UNPROVEN");
      }
      const sample = entries[0].input;
      await request(operator, "POST", path("ADJUST"), { ...sample, tenant_id: config.other_tenant_id }, [422]);
      await request(operator, "POST", path("ADJUST"), { ...sample, authority_receipt: {} }, [422]);
      await request(operator, "POST", path("ADJUST"), { ...sample, command_id: randomUUID(), company_id: randomUUID() }, [403]);
      return { status: "PASS", entries, expected_balances: expected,
        overdraw_and_missing_prior_denied: true, non_hr_replay_denied: true,
        body_identity_and_authority_denied: true, foreign_company_denied: true, commands, screenshots };
    }
    if (phase === "restart") {
      for (const entry of config.entitlement_commands) {
        const page = await session("hr");
        const result = await request(page, "POST", path(entry.operation), entry.input);
        requireResult(result, entry.input, config, entry.operation, entry.result);
        await denied(page, { ...entry.input, reason: "Changed after restart" }, "HR_ENTITLEMENT_REPLAY_CONFLICT", [409], entry.operation);
      }
      return { status: "PASS", replay_no_duplicate: true, balances: await balances(config.expected_balances, "entitlements-after-owner-worker-restart"), commands, screenshots };
    }
    if (phase === "suspend") {
      const admin = await session("admin"), operator = await session("hr"), old = config.entitlement_commands.find(row => row.operation === "ADJUST").input;
      async function transition(target_state) {
        const user = (await request(admin, "GET", `${adminPath}/users/${config.hr_user}`)).user;
        await request(admin, "PATCH", `${adminPath}/users/${config.hr_user}/lifecycle`, {
          command_id: randomUUID(), target_state, expected_subject_revision: user.subject_revision,
          expected_membership_revision: user.membership_revision, reason_code: "INSTALLED_ENTITLEMENT_AUTHORITY_REVIEW" });
        requireValue((await request(admin, "GET", `${adminPath}/users/${config.hr_user}`)).user.lifecycle_state === target_state, "LIFECYCLE_DIFFERS");
      }
      await transition("SUSPENDED");
      async function deniedLogin(label) {
        await operator.locator('input[name="employee_id"]').fill(config.hr_user);
        await operator.locator('input[name="password"]').fill(env.NEX_HR_HISTORY_HR_PASSWORD);
        const response = operator.waitForResponse(reply => reply.request().method() === "POST" && new URL(reply.url()).pathname === "/ae-api/api/v1/auth/session/login");
        await operator.locator('form button[type="submit"]').click();
        requireValue([401, 403].includes((await response).status()), "INACTIVE_CREDENTIAL_LOGIN_SUCCEEDED");
        await expect(operator.getByRole("alert").last()).toBeVisible();
        await capture(operator, label);
      }
      try {
        await request(operator, "POST", path("ADJUST"), old, [401, 403]);
        await request(operator, "POST", path("ADJUST"), { ...old, command_id: randomUUID(), source_reference: "input:suspended-new-command", quantity_minutes: 1 }, [401, 403]);
        await operator.goto(origin, { waitUntil: "domcontentloaded" });
        await expect(operator.getByLabel(/사번/).first()).toBeVisible();
        await capture(operator, "suspended-hr-old-session-denied");
        await deniedLogin("suspended-hr-new-login-denied");
      } finally {
        await transition("ACTIVE");
      }
      await request(operator, "POST", path("ADJUST"), old, [401, 403]);
      await deniedLogin("reactivated-hr-password-reset-still-required");
      return { status: "PASS", old_session_denied: true, historical_receipt_not_current_authority: true,
        suspended_login_denied: true, explicit_reactivation: true, old_session_not_revived: true,
        reactivated_credential_login_denied: true, credential_recovery_not_bypassed: true, commands, screenshots };
    }
    throw new Error("HR_HISTORY_K_UNKNOWN_PHASE");
  });
}

if (process.argv[1] && fileURLToPath(import.meta.url) === resolve(process.argv[1])) {
  const config = JSON.parse(await readFile(process.env.NEX_HR_SETUP_PROFILE_FILE, "utf8"));
  const receipt = await runEntitlementBrowser(config, process.env.NEX_HR_SETUP_PHASE);
  console.log(JSON.stringify(receipt));
  process.exitCode = receipt.status === "PASS" ? 0 : 1;
}
