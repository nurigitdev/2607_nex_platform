#!/usr/bin/env node
import { randomUUID } from "node:crypto";
import { chmod, mkdir, readFile, writeFile } from "node:fs/promises";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { expect } from "@playwright/test";
import { runCancellationBrowser } from "./runMyBeeW80Ca00Za9i6Cancellation.mjs";
import { login } from "./runMyBeeW70CpM1ProductGoldenJourney.mjs";
import { fetchJson } from "./runMyBeeW80Ca00Q3ProposalReentry.mjs";
import { platformLoginInput, requireAdministrativeSession } from "./runMyBeeW80Ca00Za9oPlatformPrivacy.mjs";

export const PAYROLL_SCOPE = "hr:payroll-attendance:read";
const requireValue = (value, code) => { if (!value) throw new Error("HR_P3_" + code); };

export function payrollQuery(config, extra = {}) {
  return new URLSearchParams({ company_id: config.company_id, employee_ref: config.hr_user,
    period_start: config.period_start, period_end: config.period_end, ...extra });
}

export async function runPayrollBrowser(config, phase, env = process.env) {
  return runCancellationBrowser(config, phase, env, async ({ session, request, capture, origin, adminPath, hrPath, commands, screenshots }) => {
    const path = extra => `${hrPath}/attendance/payroll-summary?${payrollQuery(config, extra)}`;
    async function loginAgain(page, actor = "payroll") {
      await page.goto(origin + "/login", { waitUntil: "domcontentloaded" });
      await login(page, { tenantId: config.actor_tenants?.[actor] ?? config.tenant_id, employeeId: config[actor + "_user"], password: env[`NEX_HR_HISTORY_${actor.toUpperCase()}_PASSWORD`], timeout: 60_000 });
    }
    async function denial(page, target = path(), status = 403) {
      const value = await request(page, "GET", target, null, [status]);
      requireValue(!value.summary && !value.attestation_jws, "DENIAL_DISCLOSED_PAYROLL");
      return value.error_code;
    }
    async function screen(page, label, expected = null) {
      await page.goto(origin + "/payroll-attendance", { waitUntil: "domcontentloaded" });
      await expect(page.getByRole("heading", { name: "급여 근태 요약", exact: true })).toBeVisible();
      await expect(page.getByLabel("법인", { exact: true })).toHaveValue(new RegExp(config.company_code));
      await page.getByLabel("직원 계정", { exact: true }).fill(config.hr_user);
      await page.getByLabel("귀속 월", { exact: true }).fill(config.period_start.slice(0, 7).replace("-", "/"));
      await page.getByRole("button", { name: "조회", exact: true }).click();
      if (expected) {
        await expect(page.getByLabel("확정 급여 근태")).toBeVisible();
        await expect(page.getByText(`확정 · ${expected.close_revision}차 마감`, { exact: true })).toBeVisible();
        await expect(page.getByRole("table").locator("tbody tr")).toHaveCount(6);
        for (const key of ["scheduled_regular_minutes", "recognized_regular_work_minutes", "paid_non_project_minutes", "paid_leave_minutes", "unpaid_classified_minutes", "approved_overtime_minutes"]) {
          requireValue(Number.isSafeInteger(expected[key]) && expected[key] >= 0, "INVALID_MINUTES");
        }
        requireValue(!await page.locator("body").innerText().then(value => /attestation_jws|eyJhbG|source_event_id|close_hash|bank_account/.test(value)), "RAW_PAYROLL_DATA_IN_UI");
        for (const name of ["월 마감", "월 재개방", "마감 미리보기"]) await expect(page.getByRole("button", { name, exact: true })).toHaveCount(0);
      } else {
        await expect(page.getByRole("alert")).toBeVisible();
        await expect(page.getByLabel("확정 급여 근태")).toHaveCount(0);
      }
      await capture(page, label);
      if (phase === "review" && expected) {
        await page.setViewportSize({ width: 390, height: 844 });
        await expect(page.getByLabel("확정 급여 근태")).toBeVisible();
        await capture(page, label + "-mobile");
        await page.setViewportSize({ width: 1440, height: 1050 });
      }
    }
    async function positive(label) {
      const page = await session("payroll");
      const first = await request(page, "GET", path());
      const repeat = await request(page, "GET", path());
      requireValue(JSON.stringify(first.summary) === JSON.stringify(repeat.summary) && first.attestation_jws !== repeat.attestation_jws, "REPLAY_CHANGED_BUSINESS_OR_REUSED_DELIVERY");
      requireValue(first.summary.scheduled_regular_minutes > 0 && first.summary.recognized_regular_work_minutes > 0, "EMPTY_APPROVED_MONTH");
      const directory = resolve(config.private_evidence_dir);
      await mkdir(directory, { recursive: true, mode: 0o700 });
      const file = resolve(directory, `${phase}.json`);
      await writeFile(file, JSON.stringify({ first, repeat }), { flag: "wx", mode: 0o600 });
      await chmod(file, 0o600);
      await screen(page, label, first.summary);
      return { summary_hash: first.summary.summary_hash, snapshot_hash: first.summary.snapshot_hash, close_id: first.summary.close_id, close_revision: first.summary.close_revision, signed_evidence_file: file };
    }
    if (phase === "provision-payroll") {
      const admin = await session("admin");
      for (const person of config.payroll_people) {
        const payload = { command_id: person.command_id, subject_id: person.subject_id, display_name: person.display_name,
          credential_bootstrap_ref: `oa.invitation:${config.tenant_id}:${person.subject_id}`, authority_profile: person.profile };
        const first = await request(admin, "POST", `${adminPath}/users`, payload);
        await request(admin, "POST", `${adminPath}/users`, payload);
        requireValue(first.user?.subject_id === person.subject_id, "USER_REPLAY_IDENTITY_DIFFERS");
        await request(admin, "POST", `${adminPath}/organization/memberships`, { org_membership_id: person.membership_id,
          org_unit_id: config.org_id, principal_ref: { type: "oa.user", id: person.subject_id }, membership_kind: "PRIMARY", effective_from: `${config.period_start}T00:00:00+09:00` });
        await request(admin, "POST", `${adminPath}/employee-directory`, { subject_id: person.subject_id, employee_id: person.subject_id,
          display_name: person.display_name, org_unit_id: config.org_id, position_name: "EMPLOYEE", contact: { email: `${person.alias}@example.invalid`, phone: "010-0000-0000" } });
      }
      const group = config.payroll_group;
      await request(admin, "PUT", `${adminPath}/authorization/roles/${group}`, { command_id: randomUUID(), scopes: [PAYROLL_SCOPE], expected_revision: 0 });
      await request(admin, "PUT", `${adminPath}/authorization/groups/${group}`, { command_id: randomUUID(), expected_revision: 0 });
      await request(admin, "PUT", `${adminPath}/authorization/groups/${group}/roles/${group}`, { command_id: randomUUID(), expected_revision: 0 });
      const grant = await request(admin, "PUT", `${adminPath}/authorization/groups/${group}/members/${config.payroll_user}`, { command_id: randomUUID(), expected_revision: 0, status: "ACTIVE" });
      await admin.goto(origin + "/tenant-administration", { waitUntil: "domcontentloaded" });
      await capture(admin, "explicit-payroll-role-group-provisioning");
      return { status: "PASS", group_revision: grant.record.revision, commands, screenshots };
    }
    if (["review", "rotation", "restart", "retired-history"].includes(phase)) {
      const proof = await positive(`payroll-${phase}-verified-minimal-summary`);
      const payroll = await session("payroll");
      const auth = await request(payroll, "GET", "/ae-api/api/v1/auth/session");
      requireValue(auth.scopes.filter(scope => scope.startsWith("hr:")).join() === PAYROLL_SCOPE, "PAYROLL_PRIVILEGES_TOO_BROAD");
      const denied = {};
      for (const actor of ["ordinary", "manager", "hr", "admin", "platform"]) {
        const page = await session(actor === "platform" ? "admin" : actor);
        if (actor === "platform") {
          await request(page, "POST", "/ae-api/api/v1/auth/session/logout");
          await request(page, "POST", "/ae-api/api/v1/auth/session/login", platformLoginInput(config, env));
        }
        if (["admin", "platform"].includes(actor)) {
          requireAdministrativeSession(await request(page, "GET", "/ae-api/api/v1/auth/session"),
            await request(page, "GET", "/ae-api/api/v1/administration/capabilities"),
            actor === "platform" ? config.platform_tenant_id : config.tenant_id,
            config[actor + "_user"], actor === "platform" ? "PLATFORM" : "TENANT");
        }
        denied[actor] = await denial(page);
        await page.goto(origin + "/payroll-attendance", { waitUntil: "domcontentloaded" });
        await expect(page).toHaveURL(origin + "/workspace");
        await expect(page.locator('a[href="/payroll-attendance"]')).toHaveCount(0);
        await capture(page, `${phase}-${actor}-no-implicit-payroll`);
      }
      await denial(payroll, path({ company_id: config.foreign_company_id }));
      await denial(payroll, path({ employee_ref: "NOT-PRESENT-EMPLOYEE" }), 404);
      await denial(payroll, path({ expected_snapshot_hash: "sha256:" + "0".repeat(64) }), 409);
      await denial(payroll, path({ tenant_id: "OTHER" }), 422);
      const forged = await fetchJson(payroll, path(), { headers: { "X-NeX-Tenant-Id": "OTHER", "X-NeX-Subject-Id": config.admin_user } });
      requireValue(forged.status === 200 && forged.body.summary.tenant_id === config.tenant_id && forged.body.summary.summary_hash === proof.summary_hash, "HEADER_CHANGED_IDENTITY");
      for (const url of ["/attendance/self", "/attendance/review", "/attendance/period-closes", "/attendance/employees"]) {
        await denial(payroll, `${hrPath}${url}?${payrollQuery(config)}&page=1&page_size=25`);
      }
      return { status: "PASS", ...proof, denied, narrow_scope_verified: true, commands, screenshots };
    }
    if (phase === "reopen-reclose") {
      const operator = await session("hr"), payroll = await session("payroll");
      const period = { company_id: config.company_id, period_start: config.period_start, period_end: config.period_end };
      const input = { ...period, operation_id: randomUUID(), expected_close_id: config.expected_close_id, reason: "급여 원천 최신성 검증을 위한 명시적 재개방" };
      const opened = await request(operator, "POST", `${hrPath}/attendance/periods:reopen`, input);
      requireValue((await request(operator, "POST", `${hrPath}/attendance/periods:reopen`, input)).close_id === opened.close_id, "REOPEN_REPLAY_DIFFERS");
      await denial(payroll, path(), 409);
      await screen(payroll, "reopened-month-withdraws-payroll-summary");
      const preview = await request(operator, "POST", `${hrPath}/attendance/periods:preview-close`, period);
      const close = { ...period, operation_id: randomUUID(), expected_preview_hash: preview.preview_hash };
      const closed = await request(operator, "POST", `${hrPath}/attendance/periods:close`, close);
      requireValue((await request(operator, "POST", `${hrPath}/attendance/periods:close`, close)).close_id === closed.close_id, "RECLOSE_REPLAY_DIFFERS");
      const proof = await positive("reclosed-month-new-approved-source");
      requireValue(proof.close_id === closed.close_id && proof.close_revision === 3 && proof.summary_hash !== config.original_summary_hash, "RECLOSE_REUSED_OLD_SOURCE");
      return { status: "PASS", ...proof, commands, screenshots };
    }
    if (phase === "revocation") {
      const admin = await session("admin"), payroll = await session("payroll");
      const target = `${adminPath}/authorization/groups/${config.payroll_group}/members/${config.payroll_user}`;
      const input = { command_id: randomUUID(), expected_revision: config.payroll_group_revision, status: "DISABLED" };
      const disabled = await request(admin, "PUT", target, input);
      requireValue((await request(admin, "PUT", target, input)).record.revision === disabled.record.revision, "REVOCATION_REPLAY_DIFFERS");
      await denial(payroll, path(), 401);
      await payroll.goto(origin + "/payroll-attendance", { waitUntil: "domcontentloaded" });
      await expect(payroll.getByRole("heading", { name: "사번 로그인", exact: true })).toBeVisible();
      await capture(payroll, "scope-revocation-invalidates-session-and-cached-summary");
      await loginAgain(payroll);
      await denial(payroll);
      await request(admin, "PUT", target, { command_id: randomUUID(), expected_revision: disabled.record.revision, status: "ACTIVE" });
      await denial(payroll, path(), 401);
      await loginAgain(payroll);
      const verified = await positive("explicit-regrant-same-approved-summary");
      async function transition(target_state) {
        const user = (await request(admin, "GET", `${adminPath}/users/${config.payroll_user}`)).user;
        await request(admin, "PATCH", `${adminPath}/users/${config.payroll_user}/lifecycle`, { command_id: randomUUID(), target_state,
          expected_subject_revision: user.subject_revision, expected_membership_revision: user.membership_revision, reason_code: "INSTALLED_PAYROLL_AUTHORITY_REVIEW" });
      }
      await transition("SUSPENDED");
      await denial(payroll, path(), 401);
      const loginResult = await fetchJson(payroll, "/ae-api/api/v1/auth/session/login", { method: "POST", body: JSON.stringify({ tenant_id: config.tenant_id, employee_id: config.payroll_user, password: env.NEX_HR_HISTORY_PAYROLL_PASSWORD }) });
      requireValue([401, 403].includes(loginResult.status), "SUSPENDED_PAYROLL_LOGIN_SUCCEEDED");
      await payroll.goto(origin + "/payroll-attendance", { waitUntil: "domcontentloaded" });
      await expect(payroll.getByRole("heading", { name: "사번 로그인", exact: true })).toBeVisible();
      await capture(payroll, "suspended-payroll-account-and-session-denied");
      await transition("ACTIVE");
      await denial(payroll, path(), 401);
      const reactivated = await fetchJson(payroll, "/ae-api/api/v1/auth/session/login", { method: "POST", body: JSON.stringify({ tenant_id: config.tenant_id, employee_id: config.payroll_user, password: env.NEX_HR_HISTORY_PAYROLL_PASSWORD }) });
      requireValue([401, 403].includes(reactivated.status), "REACTIVATED_CREDENTIAL_RECOVERY_BYPASSED");
      await payroll.goto(origin + "/payroll-attendance", { waitUntil: "domcontentloaded" });
      await expect(payroll.getByRole("heading", { name: "사번 로그인", exact: true })).toBeVisible();
      await capture(payroll, "reactivated-user-still-requires-credential-recovery");
      return { status: "PASS", ...verified, current_revocation: true, suspension_denied: true, old_sessions_not_revived: true,
        reactivated_credential_login_denied: true, credential_recovery_not_bypassed: true, commands, screenshots };
    }
    throw new Error("HR_P3_UNKNOWN_PHASE");
  });
}

if (process.argv[1] && fileURLToPath(import.meta.url) === resolve(process.argv[1])) {
  const config = JSON.parse(await readFile(process.env.NEX_HR_SETUP_PROFILE_FILE, "utf8"));
  const result = await runPayrollBrowser(config, process.env.NEX_HR_SETUP_PHASE);
  console.log(JSON.stringify(result));
  process.exitCode = result.status === "PASS" ? 0 : 1;
}
