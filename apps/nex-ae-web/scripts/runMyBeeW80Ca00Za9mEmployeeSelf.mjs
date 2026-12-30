#!/usr/bin/env node
import { randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { expect } from "@playwright/test";
import { login } from "./runMyBeeW70CpM1ProductGoldenJourney.mjs";
import { runCancellationBrowser } from "./runMyBeeW80Ca00Za9i6Cancellation.mjs";
import { entitlementInput, requireResult } from "./runMyBeeW80Ca00Za9kEntitlements.mjs";

const SELF = "hr:attendance:self:read", GROUP = "attendance-self-only";
const DAY_KEYS = ["business_date", "revision", "presence_class", "schedule_class", "pay_class", "capacity_class", "review_state", "required_minutes", "recognized_minutes", "paid_leave_minutes", "unpaid_minutes", "project_claimable_minutes", "non_project_paid_minutes", "unresolved_codes", "semantic_hash"];
function requireValue(value, code) { if (!value) throw new Error("HR_HISTORY_M_" + code); }

export function requireSelfPage(result, config, subject, page) {
  const count = (Date.parse(config.period_end) - Date.parse(config.period_start)) / 86400000 + 1;
  const keys = ["schema_version", "tenant_id", "company_id", "period_start", "period_end", "employee_ref", "items", "leave_balances", "page", "page_size", "total_count", "has_previous", "has_next"];
  requireValue(result.schema_version === "hr.attendance-self-projection.v1" && result.tenant_id === config.tenant_id
    && result.company_id === config.company_id && result.employee_ref === subject
    && result.period_start === config.period_start && result.period_end === config.period_end
    && Object.keys(result).every(key => keys.includes(key))
    && result.page === page && result.page_size === 25 && result.total_count === count
    && result.has_previous === (page > 1) && result.has_next === (page * 25 < count)
    && Array.isArray(result.items) && result.items.length === Math.min(25, count - (page - 1) * 25)
    && result.items.every(row => Object.keys(row).length === DAY_KEYS.length && Object.keys(row).every(key => DAY_KEYS.includes(key)))
    && Array.isArray(result.leave_balances), "SELF_BINDING_OR_FIELDS_DIFFER");
  return result;
}

export async function runEmployeeBrowser(config, phase, env = process.env) {
  return runCancellationBrowser(config, phase, env, async ({ session, request, capture, origin, hrPath, adminPath, commands, screenshots }) => {
    const period = { company_id: config.company_id, period_start: config.period_start, period_end: config.period_end };
    const query = new URLSearchParams({ ...period, page: "1", page_size: "25" });
    const selfPath = `${hrPath}/attendance/self?${query}`;
    async function effective(admin) {
      const result = await request(admin, "GET", `${adminPath}/authorization/subjects/${config.employee_user}/effective-authorization`);
      const value = result.authorization;
      requireValue(value.tenant_id === config.tenant_id && value.subject_id === config.employee_user, "OA_SCOPE_IDENTITY_DIFFERS");
      return value.scopes.filter(scope => scope.startsWith("hr:")).sort();
    }
    async function freshLogin(page) {
      await page.goto(origin + "/login", { waitUntil: "domcontentloaded" });
      await expect(page.getByRole("heading", { name: "사번 로그인", exact: true })).toBeVisible();
      await login(page, { tenantId: config.tenant_id, employeeId: config.employee_user, password: env.NEX_HR_HISTORY_EMPLOYEE_PASSWORD, timeout: 60_000 });
    }
    async function denied(page, method, path, payload, code, statuses = [403]) {
      const result = await request(page, method, path, payload, statuses);
      if (code) requireValue(result.error_code === code, `DENIAL_DIFFERS:${result.error_code}`);
    }
    async function readSelf(page, subject) {
      const first = requireSelfPage(await request(page, "GET", selfPath), config, subject, 1);
      const next = requireSelfPage(await request(page, "GET", selfPath.replace("page=1", "page=2")), config, subject, 2);
      requireValue(JSON.stringify(first.leave_balances) === JSON.stringify(next.leave_balances), "PAGE_BALANCE_DIFFERS");
      const items = [...first.items, ...next.items];
      requireValue(new Set(items.map(row => row.business_date)).size === first.total_count, "PAGE_DUPLICATE_OR_MISSING_DAYS");
      return { employee_ref: subject, items, leave_balances: first.leave_balances };
    }
    async function selfScreen(page, expected, label) {
      await page.goto(origin + "/attendance", { waitUntil: "domcontentloaded" });
      await expect(page.getByRole("heading", { name: "내 근태", exact: true })).toBeVisible();
      await page.getByRole("textbox", { name: "시작일", exact: true }).fill(config.period_start.replaceAll("-", "/"));
      await page.getByRole("textbox", { name: "종료일", exact: true }).fill(config.period_end.replaceAll("-", "/"));
      await page.getByRole("button", { name: "새로고침", exact: true }).click();
      const count = expected.items.length, bar = page.getByRole("navigation", { name: "근태 페이지", exact: true });
      await expect(bar).toContainText(`1페이지 · 25건 표시 · 전체 ${count}건`);
      await expect(page.getByRole("alert")).toHaveCount(0);
      const minutes = expected.leave_balances[0].usable_minutes;
      await expect(page.getByLabel("휴가 잔여 현황").locator("strong")).toHaveText(`${Math.floor(minutes / 60)}시간 ${minutes % 60}분`);
      await expect(page.locator('a[href="/attendance-operations"]')).toHaveCount(0);
      await expect(page.getByRole("button", { name: "마감 미리보기", exact: true })).toHaveCount(0);
      await capture(page, label + "-first-page");
      await bar.getByRole("button", { name: "다음", exact: true }).click();
      await expect(bar).toContainText(`2페이지 · ${count - 25}건 표시 · 전체 ${count}건`);
      await capture(page, label + "-second-page");
      await bar.getByRole("button", { name: "이전", exact: true }).click();
      await expect(bar).toContainText(`1페이지 · 25건 표시 · 전체 ${count}건`);
    }
    async function grantMember(admin, status, revision) {
      const path = `${adminPath}/authorization/groups/${GROUP}/members/${config.employee_user}`;
      const input = { command_id: randomUUID(), expected_revision: revision, status };
      const first = await request(admin, "PUT", path, input), replay = await request(admin, "PUT", path, input);
      requireValue(first.record.revision === replay.record.revision && first.record.status === status, "GROUP_REPLAY_DIFFERS");
      await denied(admin, "PUT", path, { ...input, status: status === "ACTIVE" ? "DISABLED" : "ACTIVE" }, null, [409]);
      return first.record.revision;
    }
    async function deniedViews(page, label, selfDenied = false) {
      for (const path of ["/attendance-operations", ...(selfDenied ? ["/attendance"] : [])]) {
        await page.goto(origin + path, { waitUntil: "domcontentloaded" });
        await expect(page).toHaveURL(origin + "/workspace");
      }
      await expect(page).toHaveURL(origin + "/workspace");
      await expect(page.getByRole("heading", { name: "작업 공간", exact: true })).toBeVisible();
      await expect(page.getByRole("heading", { name: "근태 운영", exact: true })).toHaveCount(0);
      if (selfDenied) await expect(page.locator('a[href="/attendance"]')).toHaveCount(0);
      await capture(page, label);
    }
    if (phase === "provision") {
      const admin = await session("admin");
      await request(admin, "POST", `${adminPath}/users`, { command_id: config.employee_command_id, subject_id: config.employee_user,
        display_name: config.employee_name, credential_bootstrap_ref: `oa.invitation:${config.tenant_id}:${config.employee_user}`, authority_profile: "ORDINARY_USER" });
      await request(admin, "POST", `${adminPath}/organization/memberships`, { org_membership_id: config.employee_membership_id,
        org_unit_id: config.org_id, principal_ref: { type: "oa.user", id: config.employee_user }, membership_kind: "PRIMARY", effective_from: config.activation_time });
      await request(admin, "POST", `${adminPath}/employee-directory`, { subject_id: config.employee_user, employee_id: config.employee_user,
        display_name: config.employee_name, org_unit_id: config.org_id, position_name: "EMPLOYEE", contact: { email: "employee-self@example.invalid", phone: "010-0000-0000" } });
      requireValue((await effective(admin)).length === 0, "ORDINARY_USER_HAS_IMPLICIT_HR_SCOPE");
      await admin.goto(origin + "/tenant-administration", { waitUntil: "domcontentloaded" });
      await admin.getByRole("tab", { name: "조직도", exact: true }).click();
      await expect(admin.getByRole("table", { name: "조직 소속", exact: true }).getByRole("cell", { name: config.employee_user, exact: true })).toBeVisible();
      await capture(admin, "ordinary-employee-public-provisioning");
      return { status: "PASS", ordinary_profile: true, implicit_hr_scopes: false, commands, screenshots };
    }
    const employee = await session("employee"), admin = await session("admin");
    if (phase === "self") {
      await denied(employee, "GET", selfPath, null, "ae.attendance_scope_denied");
      await deniedViews(employee, "ungranted-employee-no-operations", true);
      await request(admin, "PUT", `${adminPath}/authorization/roles/${GROUP}`, { command_id: randomUUID(), scopes: [SELF], expected_revision: 0 });
      await request(admin, "PUT", `${adminPath}/authorization/groups/${GROUP}`, { command_id: randomUUID(), expected_revision: 0 });
      await request(admin, "PUT", `${adminPath}/authorization/groups/${GROUP}/roles/${GROUP}`, { command_id: randomUUID(), expected_revision: 0 });
      const revision = await grantMember(admin, "ACTIVE", 0);
      requireValue(JSON.stringify(await effective(admin)) === JSON.stringify([SELF]), "SELF_GRANT_TOO_BROAD");
      await denied(employee, "GET", selfPath, null, null, [401]);
      await freshLogin(employee);
      const operator = await session("hr"), entries = [];
      for (const [subject, minutes] of [[config.hr_user, config.operator_opening_minutes], [config.employee_user, config.employee_opening_minutes]]) {
        const input = entitlementInput({ ...config, hr_user: subject }, { leave_class: "ANNUAL_LEAVE", opening_minutes: minutes }, { label: `opening:${subject}` });
        const result = await request(operator, "POST", `${hrPath}/leave-entitlements:issue`, input);
        requireResult(result, input, config, "ISSUE");
        requireResult(await request(operator, "POST", `${hrPath}/leave-entitlements:issue`, input), input, config, "ISSUE", result);
        entries.push({ operation: "ISSUE", input, result, actor: config.hr_user });
      }
      const own = await readSelf(employee, config.employee_user), other = await readSelf(operator, config.hr_user);
      requireValue(own.leave_balances[0].usable_minutes === config.employee_opening_minutes && other.leave_balances[0].usable_minutes === config.operator_opening_minutes, "BALANCE_SCOPE_DIFFERS");
      const override = requireSelfPage(await request(employee, "GET", selfPath + `&employee_ref=${config.hr_user}&tenant_id=${config.other_tenant_id}&actor_subject_id=${config.hr_user}`), config, config.employee_user, 1);
      requireValue(JSON.stringify(override.items) === JSON.stringify(own.items.slice(0, 25)), "QUERY_IDENTITY_OVERRIDDEN");
      await denied(employee, "GET", selfPath.replace(config.company_id, randomUUID()), null, "HR_OWNER_REQUEST_DENIED");
      for (const principal of [employee, admin]) {
        for (const suffix of ["review", "employees", "period-closes"]) await denied(principal, "GET", `${hrPath}/attendance/${suffix}?${query}&scope_kind=COMPANY`, null, "ae.attendance_operator_authority_required");
        await denied(principal, "POST", `${hrPath}/attendance/periods:preview-close`, period, "ae.attendance_period_authority_required");
        await denied(principal, "POST", `${hrPath}/leave-entitlements:issue`, entries[0].input, "ae.entitlement_authority_required");
      }
      await denied(admin, "GET", selfPath, null, "ae.attendance_scope_denied");
      await denied(employee, "GET", `${adminPath}/organization`, null, "TOKEN_SCOPE_MISSING", [401]);
      requireValue(JSON.stringify(await readSelf(employee, config.employee_user)) === JSON.stringify(own), "ADMIN_DENIAL_CHANGED_SELF_SESSION");
      await deniedViews(employee, "self-granted-employee-no-operations");
      await selfScreen(employee, own, "employee-own-attendance");
      await employee.setViewportSize({ width: 390, height: 844 });
      await capture(employee, "employee-own-attendance-mobile");
      return { status: "PASS", entries, group_revision: revision, self_reads: { [config.employee_user]: own, [config.hr_user]: other },
        query_override_not_authority: true, operator_admin_denied: true, least_privilege: true, commands, screenshots };
    }
    if (phase === "restart-revoke") {
      const operator = await session("hr");
      for (const entry of config.entitlement_commands) {
        requireResult(await request(operator, "POST", `${hrPath}/leave-entitlements:issue`, entry.input), entry.input, config, "ISSUE", entry.result);
        await denied(employee, "POST", `${hrPath}/leave-entitlements:issue`, entry.input, "ae.entitlement_authority_required");
      }
      const own = await readSelf(employee, config.employee_user), other = await readSelf(operator, config.hr_user);
      await selfScreen(employee, own, "self-after-owner-worker-restart");
      const revoked = await grantMember(admin, "DISABLED", config.self_group_revision);
      requireValue((await effective(admin)).length === 0, "REVOKED_SCOPE_STILL_ACTIVE");
      await denied(employee, "GET", selfPath, null, null, [401]);
      await employee.goto(origin + "/attendance", { waitUntil: "domcontentloaded" });
      await expect(employee.getByRole("heading", { name: "사번 로그인", exact: true })).toBeVisible();
      await capture(employee, "group-revocation-invalidates-old-session");
      await freshLogin(employee);
      await denied(employee, "GET", selfPath, null, "ae.attendance_scope_denied");
      await employee.goto(origin + "/attendance", { waitUntil: "domcontentloaded" });
      await expect(employee).toHaveURL(origin + "/workspace");
      await expect(employee.locator('a[href="/attendance"]')).toHaveCount(0);
      await capture(employee, "active-employee-login-without-revoked-self-authority");
      await grantMember(admin, "ACTIVE", revoked);
      requireValue(JSON.stringify(await effective(admin)) === JSON.stringify([SELF]), "RESTORED_SCOPE_TOO_BROAD");
      await denied(employee, "GET", selfPath, null, null, [401]);
      await freshLogin(employee);
      requireValue(JSON.stringify(await readSelf(employee, config.employee_user)) === JSON.stringify(own), "REGRANT_CHANGED_SELF_DATA");
      await selfScreen(employee, own, "explicit-regrant-same-own-data");
      return { status: "PASS", self_reads: { [config.employee_user]: own, [config.hr_user]: other }, current_group_revocation: true,
        active_user_login_without_hr_authority: true, explicit_regrant: true, old_sessions_not_revived: true, commands, screenshots };
    }
    throw new Error("HR_HISTORY_M_UNKNOWN_PHASE");
  });
}

if (process.argv[1] && fileURLToPath(import.meta.url) === resolve(process.argv[1])) {
  const config = JSON.parse(await readFile(process.env.NEX_HR_SETUP_PROFILE_FILE, "utf8"));
  const result = await runEmployeeBrowser(config, process.env.NEX_HR_SETUP_PHASE);
  console.log(JSON.stringify(result));
  process.exitCode = result.status === "PASS" ? 0 : 1;
}
