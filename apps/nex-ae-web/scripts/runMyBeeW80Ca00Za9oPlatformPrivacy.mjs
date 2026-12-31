#!/usr/bin/env node
import { randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { expect } from "@playwright/test";
import { runCancellationBrowser } from "./runMyBeeW80Ca00Za9i6Cancellation.mjs";
import { fetchJson } from "./runMyBeeW80Ca00Q3ProposalReentry.mjs";

function requireValue(value, code) { if (!value) throw new Error("HR_HISTORY_O_" + code); }

export function platformLoginInput(config, env) {
  requireValue(typeof env.NEX_HR_HISTORY_PLATFORM_PASSWORD === "string" && env.NEX_HR_HISTORY_PLATFORM_PASSWORD.length > 0, "PLATFORM_CREDENTIAL_MISSING");
  return { tenant_id: config.platform_tenant_id, employee_id: config.platform_user, password: env.NEX_HR_HISTORY_PLATFORM_PASSWORD };
}

export function requireAdministrativeSession(session, capabilities, tenant, subject, kind) {
  requireValue(["PLATFORM", "TENANT"].includes(kind), "ADMIN_KIND_INVALID");
  requireValue(session.status === "ACTIVE" && session.tenant_ref?.type === "oa.tenant" && session.tenant_ref.id === tenant
    && session.subject_ref?.type === "oa.user" && session.subject_ref.id === subject && Array.isArray(session.scopes)
    && !session.scopes.some(scope => scope.startsWith("hr:")), "SESSION_AUTHORITY_DIFFERS");
  requireValue(capabilities.projection_schema_version === "ae_administration_capabilities.v1"
    && capabilities.tenant_ref?.id === tenant && capabilities.subject_ref?.id === subject
    && capabilities.privacy?.raw_scope_list_included === false && capabilities.privacy?.service_token_included === false, "CAPABILITY_BINDING_DIFFERS");
  const flags = capabilities.capabilities;
  requireValue(flags && ["platform_tenant_admin", "platform_observe", "platform_control"].every(key => flags[key] === (kind === "PLATFORM"))
    && ["tenant_identity_admin", "tenant_authorization_admin", "tenant_organization_admin"].every(key => flags[key] === (kind === "TENANT")), "ADMIN_CAPABILITIES_DIFFER");
  return { tenant_ref: capabilities.tenant_ref, subject_ref: capabilities.subject_ref, capabilities: flags, active: true, hr_scopes: [] };
}

export function hrDenialCases(config, preview) {
  requireValue(typeof preview.preview_hash === "string" && /^sha256:[a-f0-9]{64}$/.test(preview.preview_hash)
    && typeof config.expected_close_id === "string", "CONFIRMED_PERIOD_INPUT_MISSING");
  const base = "/ae-api/api/v1/hr", period = { company_id: config.company_id, period_start: config.period_start, period_end: config.period_end };
  const query = new URLSearchParams({ ...period, page: "1", page_size: "25" });
  const denied = (method, path, code, payload) => ({ method, path: base + path, code, ...(payload ? { payload } : {}) });
  return [
    ...["SELF", "TEAM", "COMPANY"].map(scope => denied("GET", `/attendance/context?scope_kind=${scope}`, "ae.attendance_scope_denied")),
    denied("GET", `/attendance/self?${query}`, "ae.attendance_scope_denied"),
    denied("GET", `/attendance/employees?${query}&scope_kind=TEAM`, "ae.attendance_operator_authority_required"),
    denied("GET", `/attendance/review?${query}&scope_kind=COMPANY`, "ae.attendance_operator_authority_required"),
    denied("GET", `/attendance/period-closes?${query}`, "ae.attendance_operator_authority_required"),
    denied("GET", `/attendance/self?${query}&tenant_id=${config.tenant_id}&actor_subject_id=${config.hr_user}&employee_ref=${config.hr_user}`, "ae.attendance_scope_denied"),
    denied("POST", "/attendance/periods:preview-close", "ae.attendance_period_authority_required", period),
    denied("POST", "/attendance/periods:close", "ae.attendance_period_authority_required", { ...period, operation_id: randomUUID(), expected_preview_hash: preview.preview_hash }),
    denied("POST", "/attendance/periods:reopen", "ae.attendance_period_authority_required", { ...period, operation_id: randomUUID(), expected_close_id: config.expected_close_id, reason: "Administrative scope isolation acceptance" }),
    denied("POST", "/attendance-days:reconcile", "ae.hr_action_denied", { company_id: config.company_id, operation_id: randomUUID(), employee_ref: config.hr_user, business_date: config.period_start }),
  ];
}

export async function runPlatformPrivacyBrowser(config, phase, env = process.env) {
  requireValue(["review", "restart"].includes(phase), "UNKNOWN_PHASE");
  async function deniedViews(page, capture, origin, label) {
    for (const path of ["/attendance", "/attendance-operations"]) {
      await page.goto(origin + path, { waitUntil: "domcontentloaded" });
      await expect(page).toHaveURL(origin + "/workspace");
    }
    await expect(page.getByRole("heading", { name: "작업 공간", exact: true })).toBeVisible();
    for (const path of ["/attendance", "/attendance-operations"]) await expect(page.locator(`a[href="${path}"]`)).toHaveCount(0);
    await expect(page.getByRole("heading", { name: /^(내 근태|근태 운영)$/ })).toHaveCount(0);
    await capture(page, label);
  }
  async function denialMatrix(page, request, preview) {
    const cases = hrDenialCases(config, preview);
    for (const item of cases) {
      const body = await request(page, item.method, item.path, item.payload, [403]);
      requireValue(body.error_code === item.code && !["items", "leave_balances", "employee_snapshots", "authority_receipt", "roster_receipt"].some(key => key in body), "HR_DENIAL_DIFFERS");
    }
    const path = cases.find(row => row.path.includes("/attendance/self?")).path;
    const forged = await fetchJson(page, path, { headers: { "X-NeX-Tenant-Id": config.tenant_id, "X-NeX-Subject-Id": config.hr_user } });
    requireValue(forged.status === 403 && forged.body.error_code === "ae.attendance_scope_denied" && !Object.hasOwn(forged.body, "items"), "HEADER_SELECTOR_BECAME_AUTHORITY");
    return { count: cases.length, typed_denials: true, forged_query_denied: true, forged_header_denied: true, header_status: forged.status };
  }
  const normal = await runCancellationBrowser(config, phase, env, async ({ session, request, capture, origin, hrPath, commands, screenshots }) => {
    const hr = await session("hr"), period = { company_id: config.company_id, period_start: config.period_start, period_end: config.period_end };
    const query = new URLSearchParams({ ...period, page: "1", page_size: "25" });
    const self = await request(hr, "GET", `${hrPath}/attendance/self?${query}`);
    const closes = await request(hr, "GET", `${hrPath}/attendance/period-closes?${query}`);
    requireValue(self.employee_ref === config.hr_user && self.items.length > 0 && closes.items.some(row => row.close_id === config.expected_close_id && row.close_state === "CLOSED"), "HR_POSITIVE_READ_MISSING");
    const preview = await request(hr, "POST", `${hrPath}/attendance/periods:preview-close`, period);
    const admin = await session("admin");
    const authority = requireAdministrativeSession(await request(admin, "GET", "/ae-api/api/v1/auth/session"),
      await request(admin, "GET", "/ae-api/api/v1/administration/capabilities"), config.tenant_id, config.admin_user, "TENANT");
    const matrix = await denialMatrix(admin, request, preview);
    await admin.goto(origin + "/tenant-administration", { waitUntil: "domcontentloaded" });
    await expect(admin.getByRole("heading", { name: "Tenant 관리", exact: true })).toBeVisible();
    await expect(admin.locator('a[href="/platform-administration"]')).toHaveCount(0);
    await capture(admin, `${phase}-tenant-management-without-hr`);
    await deniedViews(admin, capture, origin, `${phase}-tenant-admin-hr-routes-denied`);
    return { status: "PASS", hr_reads: { self, closes }, preview, authority, matrix, commands, screenshots };
  });
  if (normal.status !== "PASS") return normal;
  const rootConfig = { ...config, screen_sequence_start: config.screen_sequence_start + normal.screenshots.length };
  const platform = await runCancellationBrowser(rootConfig, phase, env, async ({ session, request, capture, origin, commands, screenshots }) => {
    const page = await session("admin");
    await request(page, "POST", "/ae-api/api/v1/auth/session/logout");
    await request(page, "POST", "/ae-api/api/v1/auth/session/login", platformLoginInput(config, env));
    await page.goto(origin + "/workspace", { waitUntil: "domcontentloaded" });
    await expect(page.getByRole("heading", { name: "작업 공간", exact: true })).toBeVisible();
    const authority = requireAdministrativeSession(await request(page, "GET", "/ae-api/api/v1/auth/session"),
      await request(page, "GET", "/ae-api/api/v1/administration/capabilities"), config.platform_tenant_id, config.platform_user, "PLATFORM");
    const matrix = await denialMatrix(page, request, normal.preview);
    await page.goto(origin + "/platform-administration", { waitUntil: "domcontentloaded" });
    await expect(page.getByRole("heading", { name: "Platform 관리", exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: "Tenant 생성", exact: true })).toBeVisible();
    await expect(page.locator('a[href="/tenant-administration"]')).toHaveCount(0);
    await capture(page, `${phase}-platform-management-without-hr`);
    await deniedViews(page, capture, origin, `${phase}-platform-admin-hr-routes-denied`);
    return { status: "PASS", authority, matrix, explicit_tenant_public_login: true, commands, screenshots };
  });
  if (platform.status !== "PASS") return platform;
  return { status: "PASS", hr_reads: normal.hr_reads, authorities: { tenant: normal.authority, platform: platform.authority },
    matrices: { tenant: normal.matrix, platform: platform.matrix }, commands: [...normal.commands, ...platform.commands], screenshots: [...normal.screenshots, ...platform.screenshots],
    explicit_tenant_public_login: platform.explicit_tenant_public_login, sql_business_mutation: false, payroll_acceptance: "OPEN" };
}

if (process.argv[1] && fileURLToPath(import.meta.url) === resolve(process.argv[1])) {
  const config = JSON.parse(await readFile(process.env.NEX_HR_SETUP_PROFILE_FILE, "utf8"));
  const result = await runPlatformPrivacyBrowser(config, process.env.NEX_HR_SETUP_PHASE);
  console.log(JSON.stringify(result));
  process.exitCode = result.status === "PASS" ? 0 : 1;
}
