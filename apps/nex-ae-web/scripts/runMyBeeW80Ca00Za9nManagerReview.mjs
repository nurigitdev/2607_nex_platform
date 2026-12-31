#!/usr/bin/env node
import { randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { expect } from "@playwright/test";
import { runCancellationBrowser } from "./runMyBeeW80Ca00Za9i6Cancellation.mjs";

const HR_SCOPES = ["hr:attendance:self:read", "hr:attendance:team:read"];
const REVIEW_KEYS = ["employee_ref", "business_date", "revision", "presence_class", "schedule_class", "review_state", "unresolved_codes", "semantic_hash", "employee_id", "display_name"];
function requireValue(value, code) { if (!value) throw new Error("HR_HISTORY_N_" + code); }
const sorted = values => [...values].sort();

export function requireDayReplay(first, replay, config, subject) {
  requireValue(first.schema_version === "eos.hr-day-command-result.v1" && first.canonical_operation_id === "HR.ATTENDANCE_DAY.RECONCILE"
    && first.tenant_id === config.tenant_id && first.company_id === config.company_id && first.actor_subject_id === config.hr_user
    && first.employee_ref === subject && first.business_date === config.review_date && first.revision === 2 && first.replayed === false
    && replay.replayed === true && Object.keys(first).every(key => key === "replayed" || first[key] === replay[key]), "DAY_REPLAY_DIFFERS");
  return first.day_revision_id;
}

export function requireManagerProjection(value, config, subjects, review = false) {
  requireValue(value.schema_version === (review ? "hr.attendance-review-projection.v1" : "hr.attendance-employees.v1")
    && value.tenant_id === config.tenant_id && value.company_id === config.company_id && value.scope_kind === "TEAM"
    && Array.isArray(value.items) && JSON.stringify(sorted(value.items.map(row => row.employee_ref))) === JSON.stringify(sorted(subjects)), "PROJECTION_SCOPE_DIFFERS");
  const fields = ["schema_version", "tenant_id", "company_id", "scope_kind", "items", ...(review ? ["period_start", "period_end", "page", "page_size", "total_count", "has_previous", "has_next"] : [])];
  requireValue(Object.keys(value).length === fields.length && Object.keys(value).every(key => fields.includes(key)), "PROJECTION_FIELDS_DIFFER");
  const allowed = review ? REVIEW_KEYS : ["employee_ref", "employee_id", "display_name"];
  requireValue(value.items.every(row => Object.keys(row).length === allowed.length && Object.keys(row).every(key => allowed.includes(key))), "PROJECTION_FIELDS_DIFFER");
  if (review) requireValue(value.period_start === config.period_start && value.period_end === config.period_end
    && value.items.every(row => row.review_state === "UNRESOLVED" && row.business_date === config.review_date && row.unresolved_codes.length > 0)
    && value.page === 1 && value.page_size === 25 && value.total_count === subjects.length && !value.has_previous && !value.has_next, "REVIEW_BINDING_DIFFERS");
  return value;
}

export async function runManagerBrowser(config, phase, env = process.env) {
  return runCancellationBrowser(config, phase, env, async ({ session, request, capture, origin, hrPath, adminPath, commands, screenshots }) => {
    const period = { company_id: config.company_id, period_start: config.period_start, period_end: config.period_end };
    const query = new URLSearchParams({ ...period, scope_kind: "TEAM", page: "1", page_size: "25" });
    const rosterPath = `${hrPath}/attendance/employees?${query}`, reviewPath = `${hrPath}/attendance/review?${query}`;
    const admin = await session("admin");
    async function effective(alias) {
      const value = (await request(admin, "GET", `${adminPath}/authorization/subjects/${config[alias + "_user"]}/effective-authorization`)).authorization;
      const scopes = value.scopes.filter(scope => scope.startsWith("hr:")).sort();
      requireValue(JSON.stringify(scopes) === JSON.stringify(HR_SCOPES), "MANAGER_SCOPE_TOO_BROAD_OR_MISSING");
      return scopes;
    }
    async function projection(alias, expected) {
      const page = await session(alias);
      const roster = requireManagerProjection(await request(page, "GET", rosterPath), config, expected);
      const review = requireManagerProjection(await request(page, "GET", reviewPath), config, expected, true);
      return { roster, review };
    }
    async function screen(alias, expected, label) {
      const page = await session(alias);
      await page.goto(origin + "/attendance-operations", { waitUntil: "domcontentloaded" });
      await expect(page.getByRole("heading", { name: "근태 운영", exact: true })).toBeVisible();
      await page.getByRole("textbox", { name: "시작일", exact: true }).fill(config.period_start.replaceAll("-", "/"));
      await page.getByRole("textbox", { name: "종료일", exact: true }).fill(config.period_end.replaceAll("-", "/"));
      await page.getByRole("button", { name: "새로고침", exact: true }).click();
      await expect(page.getByRole("alert")).toHaveCount(0);
      const staff = page.getByRole("combobox", { name: "직원", exact: true });
      await expect(staff.locator("option")).toHaveCount(expected.length + 1);
      for (const subject of expected) await expect(page.getByRole("cell", { name: `${subject} · ${config.people.find(row => row.subject_id === subject).name}`, exact: true })).toBeVisible();
      await expect(page.getByRole("button", { name: "마감 미리보기", exact: true })).toHaveCount(0);
      await expect(page.getByRole("option", { name: "법인", exact: true })).toHaveCount(0);
      await capture(page, label);
    }
    async function denied(page, method, path, payload, code = null, statuses = [403]) {
      const result = await request(page, method, path, payload, statuses);
      if (code) requireValue(result.error_code === code, "DENIAL_CODE_DIFFERS");
      return { status: statuses, error_code: result.error_code };
    }
    if (phase === "provision") {
      const stamp = `${config.period_start}T00:00:00+09:00`;
      for (const unit of config.units) await request(admin, "POST", `${adminPath}/organization/units`, { ...unit, effective_from: stamp });
      for (const person of config.people) {
        await request(admin, "POST", `${adminPath}/users`, { command_id: person.command_id, subject_id: person.subject_id, display_name: person.name,
          credential_bootstrap_ref: `oa.invitation:${config.tenant_id}:${person.subject_id}`, authority_profile: person.profile });
        await request(admin, "POST", `${adminPath}/organization/memberships`, { org_membership_id: person.membership_id, org_unit_id: person.org_unit_id,
          principal_ref: { type: "oa.user", id: person.subject_id }, membership_kind: "PRIMARY", effective_from: stamp });
        await request(admin, "POST", `${adminPath}/employee-directory`, { subject_id: person.subject_id, employee_id: person.subject_id,
          display_name: person.name, org_unit_id: person.org_unit_id, position_name: person.position_type ?? "EMPLOYEE", contact: { email: `${person.alias}@example.invalid`, phone: "010-0000-0000" } });
        if (person.position_id) {
          await request(admin, "POST", `${adminPath}/organization/positions`, { position_id: person.position_id, org_unit_id: person.org_unit_id, position_type: person.position_type });
          await request(admin, "POST", `${adminPath}/organization/position-assignments`, { position_assignment_id: person.assignment_id, position_id: person.position_id,
            principal_ref: { type: "oa.user", id: person.subject_id }, effective_from: stamp });
        }
      }
      for (const alias of ["manager", "peer", "group", "replacement"]) await effective(alias);
      await admin.goto(origin + "/tenant-administration", { waitUntil: "domcontentloaded" });
      await admin.getByRole("tab", { name: "조직도", exact: true }).click();
      await expect(admin.getByRole("table", { name: "조직 소속", exact: true }).getByRole("cell", { name: config.member_a_user, exact: true })).toBeVisible();
      await capture(admin, "manager-hierarchy-public-provisioning");
      return { status: "PASS", public_provisioning: true, manager_profiles_existing: true, commands, screenshots };
    }
    if (phase === "prepare-review") {
      const operator = await session("hr");
      const reopen = { ...period, operation_id: config.reopen_operation_id, expected_close_id: config.expected_close_id, reason: "실제 조직 범위 검토를 위한 추가 출입 증거 확인" };
      const opened = await request(operator, "POST", `${hrPath}/attendance/periods:reopen`, reopen);
      requireValue(opened.close_state === "REOPENED" && (await request(operator, "POST", `${hrPath}/attendance/periods:reopen`, reopen)).close_id === opened.close_id, "REOPEN_REPLAY_DIFFERS");
      requireValue(typeof config.attendance_source_id === "string" && config.attendance_source_id.length === 36, "EXISTING_SOURCE_RECEIPT_MISSING");
      const revisions = [];
      for (const subject of config.history_population_subject_ids) {
        const event = { operation_id: randomUUID(), company_id: config.company_id, source_id: config.attendance_source_id, external_subject_ref: subject,
          source_event_id: `review:${subject}:${config.review_date}`, event_type: "ACCESS_IN", occurred_at: `${config.review_date}T17:00:00+09:00`,
          source_digest: config.additional_input_digests[subject] };
        requireValue((await request(operator, "POST", `${hrPath}/attendance-events`, event)).admission_state === "APPLIED", "ADDITIONAL_EVENT_NOT_ADMITTED");
        const input = { operation_id: randomUUID(), company_id: config.company_id, employee_ref: subject, business_date: config.review_date };
        const first = await request(operator, "POST", `${hrPath}/attendance-days:reconcile`, input);
        const replay = await request(operator, "POST", `${hrPath}/attendance-days:reconcile`, input);
        revisions.push({ employee_ref: subject, day_revision_id: requireDayReplay(first, replay, config, subject) });
      }
      const review = await request(operator, "GET", `${hrPath}/attendance/review?${new URLSearchParams({ ...period, scope_kind: "COMPANY", page: "1", page_size: "25" })}`);
      requireValue(review.schema_version === "hr.attendance-review-projection.v1" && review.tenant_id === config.tenant_id && review.company_id === config.company_id
        && review.scope_kind === "COMPANY" && review.total_count === config.history_population_subject_ids.length && !review.has_next
        && JSON.stringify(sorted(review.items.map(row => row.employee_ref))) === JSON.stringify(sorted(config.history_population_subject_ids))
        && review.items.every(row => row.business_date === config.review_date && row.revision === 2 && row.review_state === "UNRESOLVED" && row.unresolved_codes.length > 0), "UNRESOLVED_ROWS_DIFFER");
      return { status: "PASS", reopened: opened, additional_access_input_only: true, revisions, operator_review: review, commands, screenshots };
    }
    if (phase === "review") {
      const views = {};
      for (const alias of ["manager", "peer", "group"]) {
        await effective(alias);
        views[alias] = await projection(alias, config.expected_subjects[alias]);
        await screen(alias, config.expected_subjects[alias], `${alias}-current-subtree-review`);
        const page = await session(alias);
        await denied(page, "GET", reviewPath.replace("scope_kind=TEAM", "scope_kind=COMPANY"), null, "ae.attendance_scope_denied");
        await denied(page, "POST", `${hrPath}/attendance/periods:preview-close`, period, "ae.attendance_period_authority_required");
        await denied(page, "GET", rosterPath.replace(config.company_id, randomUUID()), null, "HR_OWNER_REQUEST_DENIED");
      }
      const page = await session("manager");
      await denied(page, "GET", reviewPath + `&employee_ref=${config.member_b_user}`, null, "HR_OWNER_REQUEST_DENIED", [404]);
      requireManagerProjection(await request(page, "GET", rosterPath + `&employee_ref=${config.member_b_user}&actor_subject_id=${config.group_user}&tenant_id=OTHER`), config, config.expected_subjects.manager);
      return { status: "PASS", views, selector_not_authority: true, outside_employee_owner_denied: true, company_controls_denied: true, commands, screenshots };
    }
    requireValue(phase === "restart-revoke", "UNKNOWN_PHASE");
    for (const alias of ["manager", "peer", "group"]) requireValue(JSON.stringify(await projection(alias, config.expected_subjects[alias])) === JSON.stringify(config.initial_views[alias]), "RESTART_PROJECTION_DIFFERS");
    await screen("manager", config.expected_subjects.manager, "manager-after-owner-worker-restart");
    await screen("group", config.expected_subjects.group, "group-after-owner-worker-restart");
    for (const alias of ["manager", "group"]) {
      const person = config.people.find(row => row.alias === alias);
      const input = { expected_version: 1, status: "INACTIVE" };
      const path = `${adminPath}/organization/position-assignments/${person.assignment_id}/lifecycle`;
      const changed = await request(admin, "PATCH", path, input);
      requireValue(changed.result.status === "INACTIVE" && changed.result.version === 2, "LEADERSHIP_END_DIFFERS");
      await denied(admin, "PATCH", path, input, "EOS_ORGANIZATION_VERSION_CONFLICT", [409]);
      await effective(alias);
      const page = await session(alias);
      const current = await request(page, "GET", "/ae-api/api/v1/auth/session");
      requireValue(current.status === "ACTIVE" && current.scopes.includes("hr:attendance:team:read"), "CURRENT_OA_CHANGED_OR_INACTIVE");
      await denied(page, "GET", rosterPath, null, "HR_OWNER_REQUEST_DENIED");
      await denied(page, "GET", reviewPath, null, "HR_OWNER_REQUEST_DENIED");
      await page.getByRole("button", { name: "새로고침", exact: true }).click();
      await expect(page.getByRole("alert")).toBeVisible();
      await expect(page.getByRole("combobox", { name: "직원", exact: true })).toHaveCount(0);
      for (const subject of config.expected_subjects[alias]) await expect(page.getByRole("cell", { name: `${subject} · ${config.people.find(row => row.subject_id === subject).name}`, exact: true })).toHaveCount(0);
      await capture(page, `${alias}-former-leadership-refused-with-current-oa`);
    }
    const replacement = config.people.find(row => row.alias === "replacement"), previous = config.people.find(row => row.alias === "manager");
    const assignment = { position_assignment_id: config.replacement_assignment_id, position_id: previous.position_id,
      principal_ref: { type: "oa.user", id: replacement.subject_id }, effective_from: new Date().toISOString() };
    const created = await request(admin, "POST", `${adminPath}/organization/position-assignments`, assignment);
    requireValue((await request(admin, "POST", `${adminPath}/organization/position-assignments`, assignment)).result.position_assignment_id === created.result.position_assignment_id, "REPLACEMENT_REPLAY_DIFFERS");
    await effective("replacement");
    const next = await projection("replacement", config.expected_subjects.manager);
    requireValue(JSON.stringify(next) === JSON.stringify(config.initial_views.manager), "REPLACEMENT_HISTORICAL_PROJECTION_DIFFERS");
    await screen("replacement", config.expected_subjects.manager, "replacement-current-leader-historical-subtree");
    const former = await session("manager");
    const own = await request(former, "GET", `${hrPath}/attendance/self?${new URLSearchParams({ ...period, page: "1", page_size: "25" })}`);
    requireValue(own.employee_ref === config.manager_user && own.items.length === 25, "FORMER_LEADER_SELF_LOST");
    return { status: "PASS", actual_restart_same_views: true, current_oa_preserved: true, historical_leadership_not_current_grant: true,
      stale_cached_staff_withdrawn: true, replacement_views: next, former_self_allowed: true, commands, screenshots };
  });
}

if (process.argv[1] && fileURLToPath(import.meta.url) === resolve(process.argv[1])) {
  const config = JSON.parse(await readFile(process.env.NEX_HR_SETUP_PROFILE_FILE, "utf8"));
  const result = await runManagerBrowser(config, process.env.NEX_HR_SETUP_PHASE);
  console.log(JSON.stringify(result));
  process.exitCode = result.status === "PASS" ? 0 : 1;
}
