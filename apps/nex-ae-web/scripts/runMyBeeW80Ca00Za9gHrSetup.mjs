#!/usr/bin/env node
import { createHash, randomUUID } from "node:crypto";
import { chmod, mkdir, readFile } from "node:fs/promises";
import { resolve } from "node:path";
import { chromium, expect } from "@playwright/test";
import { login } from "./runMyBeeW70CpM1ProductGoldenJourney.mjs";
import { fetchJson } from "./runMyBeeW80Ca00Q3ProposalReentry.mjs";
import { attendanceInputDays, historicalPopulation } from "./hrInstalledRosterInputs.mjs";

const config = JSON.parse(await readFile(process.env.NEX_HR_SETUP_PROFILE_FILE, "utf8"));
const phase = process.env.NEX_HR_SETUP_PHASE;
const base = `/ae-api/api/v1/administration/tenants/${config.tenant_id}`;
const hr = "/ae-api/api/v1/hr";
const hash = value => `sha256:${createHash("sha256").update(JSON.stringify(value)).digest("hex")}`;
const requireValue = (value, code) => { if (!value) throw new Error(code); };
const stamp = date => `${date}T00:00:00+09:00`;
const command = value => ({ operation_id: randomUUID(), company_id: config.company_id, ...value });
const commandReceipts = [];
let capturedCount = 0;
const networkFailures = [];
const browser = await chromium.launch({
  headless: process.env.NEX_MYBEE_PLAYWRIGHT_HEADED !== "1",
  executablePath: process.env.NEX_PLAYWRIGHT_CHROMIUM_EXECUTABLE || "/usr/bin/google-chrome",
  args: ["--host-resolver-rules=MAP ae.nex-staging.test 127.0.0.1"]
});
const context = await browser.newContext({ ignoreHTTPSErrors: true, viewport: { width: 1440, height: 1050 } });
const page = await context.newPage();
page.on("requestfailed", request => {
  const path = new URL(request.url()).pathname;
  const code = request.failure()?.errorText || "";
  if (!path.startsWith("/ae-api/api/v1/hr/") || networkFailures.length >= 20) return;
  networkFailures.push({
    observed_at: new Date().toISOString(), method: request.method(), path,
    error_code: /^net::ERR_[A-Z0-9_]+$/.test(code) ? code : "NETWORK_FAILURE_UNCLASSIFIED"
  });
});

async function post(path, payload, allowed = [200, 201]) {
  const result = await fetchJson(page, path, { method: "POST", body: JSON.stringify(payload) });
  requireValue(allowed.includes(result.status), `PublicCommandDenied:${path}:${result.status}:${result.body?.error_code || result.body?.title || "unknown"}`);
  commandReceipts.push({ path, status: result.status, response_hash: hash(result.body) });
  return result.body;
}

async function capture(name) {
  await mkdir(config.screenshot_dir, { recursive: true, mode: 0o700 });
  await page.locator("body").click({ position: { x: 900, y: 100 } });
  await expect(page.getByRole("link", { name: "본문으로 건너뛰기", exact: true })).not.toBeVisible();
  const numbered = Number.isInteger(config.screen_sequence_start)
    ? `${String(config.screen_sequence_start + capturedCount).padStart(3, "0")}_${name.replace(/^\d+_/, "")}` : config.screenshot_names?.[name] ?? name;
  const path = resolve(config.screenshot_dir, numbered);
  await page.screenshot({ path, fullPage: true, animations: "disabled" });
  await chmod(path, 0o600);
  capturedCount += 1;
  return path;
}

async function attendance() {
  await page.goto("https://ae.nex-staging.test:8443/attendance-operations", { waitUntil: "domcontentloaded" });
  await expect(page.getByRole("heading", { name: "근태 운영", exact: true })).toBeVisible();
  await expect(page.getByLabel("법인", { exact: true })).toHaveValue(new RegExp(config.company_code));
  await page.getByRole("textbox", { name: "시작일", exact: true }).fill(config.period_start.replaceAll("-", "/"));
  await page.getByRole("textbox", { name: "종료일", exact: true }).fill(config.period_end.replaceAll("-", "/"));
  await page.getByRole("button", { name: "새로고침", exact: true }).click();
  await expect(page.getByRole("alert")).toHaveCount(0);
}

async function execute() {
  await page.goto("https://ae.nex-staging.test:8443", { waitUntil: "domcontentloaded" });
  await login(page, {
    tenantId: phase === "platform" ? "platform-home" : config.tenant_id,
    employeeId: phase === "platform" ? config.platform_user : phase === "provision" ? config.admin_user : config.hr_user,
    password: process.env.NEX_HR_SETUP_PASSWORD,
    timeout: 60_000
  });
  if (phase === "platform") {
    const payload = { command_id: config.tenant_command_id, tenant_id: config.tenant_id, display_name: "HR Product Entry Tenant", first_admin_subject_id: config.admin_user, first_admin_display_name: "Tenant Administrator", credential_bootstrap_ref: `oa.invitation:${config.tenant_id}:${config.admin_user}`, metadata: {} };
    const result = await post("/ae-api/api/v1/administration/platform/tenants", payload);
    requireValue(result.tenant?.tenant_id === config.tenant_id, "TenantIdentityMismatch");
    await expect(page.getByRole("navigation", { name: "주요 탐색" })).toBeVisible();
    return { status: "PASS", public_tenant_created: true, screenshots: [await capture("001_platform-session.png")] };
  }
  if (phase === "provision") {
    const foundation = await post(`${base}/business-foundations`, {
      foundation_id: config.foundation_id, company_id: config.company_id,
      company_code: config.company_code, company_name: "HR Acceptance Company",
      functional_currency: "KRW", presentation_currency: "KRW", business_timezone: "Asia/Seoul",
      tenant_code: config.tenant_id, entity_code: config.company_code, effective_from: config.period_start,
      initial_period: { period_id: config.period_id, fiscal_year: Number(config.period_start.slice(0, 4)), period_no: Number(config.period_start.slice(5, 7)), start_date: config.period_start, end_date: config.period_end },
      finance_authority_subject_id: config.admin_user,
      approval_proof_hash: hash({ tenant_id: config.tenant_id, subject_id: config.admin_user, authority: "TENANT_FOUNDATION" }),
      profile_id: config.foundation_profile_id, profile_digest: config.foundation_profile_digest
    });
    requireValue(foundation.state === "FOUNDATION_READY", "FoundationNotReady");
    await post(`${base}/organization/units`, { org_unit_id: config.org_id, org_unit_code: config.company_code, name: "HR Acceptance Company", org_unit_type: "COMPANY", parent_org_unit_id: null, effective_from: stamp(config.period_start) });
    await post(`${base}/users`, { command_id: config.hr_user_command_id, subject_id: config.hr_user, display_name: "Attendance Setup Administrator", credential_bootstrap_ref: `oa.invitation:${config.tenant_id}:${config.hr_user}`, authority_profile: "ATTENDANCE_ADMINISTRATOR" });
    await post(`${base}/organization/memberships`, { org_membership_id: config.membership_id, org_unit_id: config.org_id, principal_ref: { type: "oa.user", id: config.hr_user }, membership_kind: "PRIMARY", effective_from: stamp(config.period_start) });
    await post(`${base}/employee-directory`, { subject_id: config.hr_user, employee_id: config.hr_user, display_name: "Attendance Setup Administrator", org_unit_id: config.org_id, position_name: "EMPLOYEE", contact: { email: "hr-setup@example.invalid", phone: "010-0000-0000" } });
    await post(`${base}/approval-policies`, { approval_policy_id: config.approval_policy_id, policy_key: "HR_DOCUMENT_REVIEW", name: "HR Document Review", approval_domain: "BUSINESS_FORMAL", transaction_type: "DOCUMENT_SIGNOFF", effective_from: stamp(config.period_start), stages: [{ position_type: "TEAM_LEAD", quorum_count: 1, separation_policy: "REQUESTER_EXCLUDED" }] });
    const denied = await fetchJson(page, `${hr}/work-calendars/releases`, { method: "POST", body: JSON.stringify(command({ calendar_year: Number(config.period_start.slice(0, 4)), revision: 1, effective_from: config.period_start, effective_until: config.period_start, days: [{ calendar_date: config.period_start, day_kind: "WORKDAY", required_minutes: 480 }] })) });
    requireValue(denied.status === 403, "TenantAdminUnexpectedSetupAuthority");
    return { status: "PASS", public_foundation_employee_profile: true, screenshots: [await capture("002_tenant-administration-session.png")] };
  }
  if (phase === "setup") {
    const subjects = historicalPopulation(config);
    const days = [];
    for (let date = new Date(`${config.period_start}T00:00:00Z`); date.toISOString().slice(0, 10) <= config.period_end; date.setUTCDate(date.getUTCDate() + 1)) {
      const workday = ![0, 6].includes(date.getUTCDay());
      days.push({ calendar_date: date.toISOString().slice(0, 10), day_kind: workday ? "WORKDAY" : "COMPANY_HOLIDAY", required_minutes: workday ? 480 : 0 });
    }
    const calendar = { operation_id: config.calendar_operation_id, company_id: config.company_id, calendar_year: Number(config.period_start.slice(0, 4)), revision: 1, effective_from: config.period_start, effective_until: config.period_end, days };
    const release = await post(`${hr}/work-calendars/releases`, calendar);
    requireValue((await post(`${hr}/work-calendars/releases`, calendar)).entity_id === release.entity_id, "CalendarReplayMismatch");
    const schedule = await post(`${hr}/work-schedules/policies`, command({ policy_code: "STANDARD", revision: 1, schedule_kind: "STANDARD", required_minutes: 480, start_time: "09:00", end_time: "18:00", break_minutes: 60, effective_from: config.period_start }));
    for (const subject of subjects) await post(`${hr}/work-schedules/assignments`, command({ employee_ref: subject, policy_id: schedule.entity_id, effective_from: config.period_start }));
    const source = await post(`${hr}/attendance-sources`, command({ source_system: "OPERATOR_IMPORT", caller_service_id: "nex-ae-api" }));
    for (const subject of subjects) await post(`${hr}/attendance-sources/identity-mappings`, command({ source_id: source.entity_id, employee_ref: subject, external_subject_ref: subject, effective_from: stamp(config.period_start) }));
    let definition = await post(`${hr}/document-definitions`, { company_id: config.company_id, definition_id: config.definition_id, document_type_code: "HR.LEAVE.REQUEST", catalog_version: "hr-product-entry-v1", definition_version: 1, approval_policy_ref: config.approval_policy_id, template_definition: { template_kind: "FIELD_LIST", title: { default: "Leave request", editable: true, required: true }, fields: [{ key: "leave_class", label: "Leave class", control: "SELECT", required: true, options: config.leave_classes ?? ["ANNUAL_LEAVE"] }, { key: "leave_dates", label: "Dates", control: "DATE_RANGE", required: true }, { key: "quantity_minutes", label: "Minutes", control: "NUMBER", required: true }] } });
    for (const target of ["REVIEWED", "ADMITTED_INACTIVE", "ACTIVE"]) {
      definition = await post(`${hr}/document-definitions/${config.definition_id}:transition`, { company_id: config.company_id, expected_version: definition.activation.version, target_state: target, ...(target === "ACTIVE" ? { effective_from: config.activation_time } : {}) });
    }
    const evidence = [];
    for (const subject of subjects) for (const day of attendanceInputDays(config, days)) {
      for (const [kind, time] of day.day_kind === "WORKDAY" ? [["ACCESS_IN", "09:00"], ["ACCESS_OUT", "18:00"]] : []) {
        const event = await post(`${hr}/attendance-events`, command({ source_id: source.entity_id, source_event_id: `${subject === config.hr_user ? "" : subject + ":"}${day.calendar_date}:${kind}`, external_subject_ref: subject, event_type: kind, occurred_at: `${day.calendar_date}T${time}:00+09:00`, source_digest: hash({ date: day.calendar_date, kind, employee: subject }) }));
        requireValue(event.admission_state === "APPLIED", "AttendanceEventQuarantined");
      }
      const input = command({ employee_ref: subject, business_date: day.calendar_date });
      const first = await post(`${hr}/attendance-days:reconcile`, input);
      requireValue((await post(`${hr}/attendance-days:reconcile`, input)).day_revision_id === first.day_revision_id, "DayReplayMismatch");
      evidence.push({ ...(subjects.length > 1 ? { employee_ref: subject } : {}), date: day.calendar_date, day_revision_id: first.day_revision_id });
    }
    await attendance();
    const screenshot = await capture("003_attendance-product-review.png");
    const period = { company_id: config.company_id, period_start: config.period_start, period_end: config.period_end };
    const preview = await post(`${hr}/attendance/periods:preview-close`, period);
    requireValue(preview.ready_to_close, "PeriodNotReadyToClose");
    const closeInput = { ...period, operation_id: config.close_operation_id, expected_preview_hash: preview.preview_hash };
    const closed = await post(`${hr}/attendance/periods:close`, closeInput);
    requireValue((await post(`${hr}/attendance/periods:close`, closeInput)).close_id === closed.close_id, "CloseReplayMismatch");
    await attendance();
    return { status: "PASS", calendar_id: release.entity_id, attendance_source_id: source.entity_id, day_revisions: evidence, close_id: closed.close_id, catalog_state: definition.activation.state, screenshots: [screenshot, await capture("004_attendance-month-closed.png")] };
  }
  requireValue(phase === "restart", "UnknownPhase");
  const period = { company_id: config.company_id, period_start: config.period_start, period_end: config.period_end };
  const history = await fetchJson(page, `${hr}/attendance/period-closes?${new URLSearchParams({ ...period, scope_kind: "COMPANY", page: "1", page_size: "25" })}`);
  requireValue(history.status === 200 && history.body.items?.some(value => value.close_id === config.expected_close_id && value.close_state === "CLOSED"), "RestartCloseMismatch");
  await attendance();
  return { status: "PASS", restart_preserved_close: true, screenshots: [await capture("005_attendance-after-restart.png")] };
}

try {
  console.log(JSON.stringify({ ...await execute(), network_failures: networkFailures }));
} catch (error) {
  console.log(JSON.stringify({ status: "FAIL", phase, error: error.message, completed_commands: commandReceipts, network_failures: networkFailures, secret_included: false }));
  process.exitCode = 1;
} finally {
  await context.close();
  await browser.close();
}
