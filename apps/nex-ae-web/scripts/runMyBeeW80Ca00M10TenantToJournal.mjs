#!/usr/bin/env node
import { chmod, mkdir } from "node:fs/promises";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

import { chromium } from "@playwright/test";

import {
  login,
  readResult
} from "./runMyBeeW70CpM1ProductGoldenJourney.mjs";
import {
  runProtectedMatrix
} from "./runMyBeeW80Ca00G7ProtectedMatrix.mjs";

const PHASES = new Set([
  "platform",
  "tenant-users",
  "organization",
  "project",
  "journal",
  "post-restart"
]);

function required(name) {
  const value = String(process.env[name] ?? "").trim();
  if (!value) throw new Error(`MissingEnvironment:${name}`);
  return value;
}

function jsonValue(name) {
  try {
    return JSON.parse(required(name));
  } catch {
    throw new Error(`InvalidEnvironment:${name}`);
  }
}

async function capture(page, name) {
  const target = resolve(required("NEX_MYBEE_W80_CA00M10_SCREENSHOT_DIR"), name);
  if (typeof page.evaluate === "function") {
    await page.evaluate(() => {
      const active = document.activeElement;
      if (active instanceof HTMLElement) active.blur();
    });
  }
  const skipLink = page.getByRole?.("link", { name: "본문으로 건너뛰기", exact: true });
  if (skipLink && await skipLink.count() > 0 && await skipLink.isVisible()) {
    throw new Error("SkipLinkVisibleDuringCapture");
  }
  await page.screenshot({ path: target, fullPage: true });
  await chmod(target, 0o600);
  return target;
}

async function fetchJson(page, path, options = {}) {
  return page.evaluate(async ({ requestPath, requestOptions }) => {
    const response = await fetch(requestPath, {
      credentials: "same-origin",
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json",
        ...(requestOptions.headers ?? {})
      },
      ...requestOptions
    });
    let body = {};
    try { body = await response.json(); } catch { body = {}; }
    return { status: response.status, body };
  }, { requestPath: path, requestOptions: options });
}

export function effectiveAuthorizationScopes(body) {
  const scopes = body?.authorization?.scopes;
  return Array.isArray(scopes) ? scopes : null;
}

export function activeLeadershipPosition(positions, orgUnitId, positionType) {
  return (Array.isArray(positions) ? positions : []).find(position =>
    position?.org_unit_id === orgUnitId &&
    position?.position_type === positionType &&
    position?.status !== "INACTIVE"
  ) ?? null;
}

export function hasActiveLeadershipAssignment(assignments, positionId, subjectId) {
  return (Array.isArray(assignments) ? assignments : []).some(assignment =>
    assignment?.position_id === positionId &&
    (assignment?.principal_id ?? assignment?.principal_ref?.id) === subjectId &&
    assignment?.status !== "INACTIVE"
  );
}

export function accessHistoryIdentityChecks(items, expectedAccounts, expectedNames) {
  const events = Array.isArray(items) ? items : [];
  const identities = new Set(events.map(item => item?.subject_identity?.account_id));
  const names = new Set(events.map(item => item?.subject_identity?.display_name));
  return {
    accounts_present: expectedAccounts.every(value => identities.has(value)),
    names_present: expectedNames.every(value => names.has(value)),
    timestamps_present: events.every(item =>
      typeof item.occurred_at === "string" || typeof item.created_at === "string"
    )
  };
}

export function admittedApprovedProject(items, projectName) {
  const values = Array.isArray(items) ? items : [];
  return values.find(item =>
    item?.name === projectName &&
    item?.state === "APPROVED" &&
    typeof item?.project_request_code === "string" &&
    typeof item?.approved_project_code === "string" &&
    item?.handoff_readiness?.downstream_ready === true
  ) ?? null;
}

export function projectCommandAdmission(records) {
  const byCommand = new Map(records.map(record => [record.command, record]));
  const submit = byCommand.get("submit");
  if (!submit) throw new Error("ProjectCommandMissing:submit");
  if (submit.status < 200 || submit.status >= 300) {
    throw new Error(
      `ProjectCommandFailed:submit:${submit.status}:${commandErrorCode(submit.body)}`
    );
  }
  const approval = byCommand.get("request-approval");
  if (!approval) throw new Error("ProjectCommandMissing:request-approval");
  if (approval.status < 200 || approval.status >= 300) {
    throw new Error(
      `ProjectCommandFailed:request-approval:${approval.status}:${commandErrorCode(approval.body)}`
    );
  }
  return { submit_status: submit.status, approval_status: approval.status };
}

function commandErrorCode(body) {
  const code = typeof body?.error_code === "string" ? body.error_code.trim() : "unknown";
  return code.replace(/[^A-Za-z0-9_.:-]/g, "_").slice(0, 96) || "unknown";
}

async function saveProjectDraft(page) {
  const responsePromise = page.waitForResponse(response => {
    const path = new URL(response.url()).pathname;
    return response.request().method() === "POST" &&
      path.endsWith("/api/v1/project-applications");
  }, { timeout: 30_000 });
  await page.getByRole("button", { name: "DRAFT 저장", exact: true }).click();
  const response = await responsePromise;
  if (!response.ok()) {
    const body = await response.json().catch(() => ({}));
    throw new Error(
      `ProjectDraftCreateFailure:${response.status()}:${commandErrorCode(body)}`
    );
  }
}

async function saveProjectDraftAttachment(page, projectRequestCode) {
  const responses = [];
  const observeResponse = response => {
    const path = new URL(response.url()).pathname;
    if (!path.includes(`/api/v1/project-applications/${projectRequestCode}`)) return;
    responses.push({
      method: response.request().method(),
      path: path.slice(path.indexOf(`/api/v1/project-applications/`)),
      status: response.status(),
      response
    });
  };
  page.on("response", observeResponse);
  try {
    await page.getByRole("button", { name: "DRAFT 저장", exact: true }).click();
    const deadline = Date.now() + 60_000;
    let finalResponse = null;
    while (Date.now() < deadline && finalResponse === null) {
      const failed = responses.find(value => value.status >= 400);
      if (failed) {
        const body = await failed.response.json().catch(() => ({}));
        throw new Error(
          `ProjectAttachmentSaveFailure:${failed.method}:${failed.status}:${commandErrorCode(body)}`
        );
      }
      finalResponse = responses.find(value =>
        value.method === "PATCH" &&
        value.path.endsWith(`/api/v1/project-applications/${projectRequestCode}`)
      )?.response ?? null;
      if (finalResponse === null) await page.waitForTimeout(100);
    }
    if (finalResponse === null) {
      const statusTrace = responses
        .map(value => `${value.method}:${value.status}`)
        .join("|") || "none";
      throw new Error(`ProjectAttachmentSaveIncomplete:${statusTrace}`);
    }
  } finally {
    page.off("response", observeResponse);
  }
}

async function waitForApprovedProjectProjection(page, projectName, projectCode) {
  const deadline = Date.now() + 180_000;
  while (Date.now() < deadline) {
    const projectNameCell = page.getByRole("cell", {
      name: projectName,
      exact: true
    });
    const row = page.locator("tbody tr").filter({ has: projectNameCell }).first();
    if (
      await row.count() > 0 &&
      await row.getByText(projectCode, { exact: true }).count() > 0 &&
      await row.getByText("사용 가능", { exact: true }).count() > 0
    ) {
      return;
    }
    const refresh = page.getByRole("button", { name: "새로고침", exact: true });
    if (await refresh.isEnabled()) await refresh.click();
    await page.waitForTimeout(500);
  }
  throw new Error("ApprovedProjectProjectionTimeout");
}

async function authenticatedPage(browser, employeeId, password) {
  const context = await browser.newContext({
    ignoreHTTPSErrors: true,
    viewport: { width: 1440, height: 1050 }
  });
  const page = await context.newPage();
  await page.goto(required("NEX_MYBEE_W80_CA00M10_WEB_URL"), {
    waitUntil: "domcontentloaded",
    timeout: 60_000
  });
  await login(page, {
    tenantId: required("NEX_MYBEE_W80_CA00M10_TENANT_ID"),
    employeeId,
    password,
    timeout: 60_000
  });
  return { context, page };
}

async function openAdministration(page, linkName, headingName) {
  await page.getByRole("button", { name: "관리" }).click();
  await page.getByRole("link", { name: linkName }).click();
  await page.getByRole("heading", { name: headingName }).waitFor();
}

async function platformPhase(browser) {
  const screenshots = [];
  const { context, page } = await authenticatedPage(
    browser,
    required("NEX_MYBEE_W80_CA00M10_PLATFORM_EMPLOYEE_ID"),
    required("NEX_MYBEE_W80_CA00M10_PLATFORM_PASSWORD")
  );
  try {
    await openAdministration(page, "Platform 관리", "Platform 관리");
    const tenantId = required("NEX_MYBEE_W80_CA00M10_TENANT_ID");
    const tenantAdmin = required("NEX_MYBEE_W80_CA00M10_TENANT_ADMIN_EMPLOYEE_ID");
    await page.getByLabel("Tenant ID").first().fill(tenantId);
    await page.getByLabel("Tenant 이름").fill("W80 CA00M10 Installed Tenant");
    await page.getByLabel("최초 관리자 사번").fill(tenantAdmin);
    await page.getByLabel("최초 관리자 이름").fill("M10 Tenant Administrator");
    await page.getByLabel("최초 관리자 Credential Bootstrap Ref")
      .fill(`oa.invitation:${tenantId}:${tenantAdmin}`);
    const responsePromise = page.waitForResponse(response =>
      response.url().includes("/api/v1/administration/platform/tenants") &&
      response.request().method() === "POST"
    );
    await page.getByRole("button", { name: "Tenant 생성" }).click();
    const response = await responsePromise;
    await page.getByRole("status")
      .filter({ hasText: "Tenant와 최초 관리자를 생성했습니다." }).waitFor();
    const requestBody = response.request().postDataJSON();
    const replay = await fetchJson(
      page,
      "/ae-api/api/v1/administration/platform/tenants",
      { method: "POST", body: JSON.stringify(requestBody) }
    );
    screenshots.push(await capture(page, "01-platform-tenant-created.png"));
    return {
      status: "PASS",
      creation_status: response.status(),
      replay_status: replay.status,
      replay_same_tenant: replay.body?.tenant?.tenant_id === tenantId,
      screenshots
    };
  } finally {
    await context.close();
  }
}

async function tenantUsersPhase(browser) {
  const tenantId = required("NEX_MYBEE_W80_CA00M10_TENANT_ID");
  const users = jsonValue("NEX_MYBEE_W80_CA00M10_USERS_JSON");
  if (!Array.isArray(users) || users.length !== 4) {
    throw new Error("TenantUserSetInvalid");
  }
  const { context, page } = await authenticatedPage(
    browser,
    required("NEX_MYBEE_W80_CA00M10_TENANT_ADMIN_EMPLOYEE_ID"),
    required("NEX_MYBEE_W80_CA00M10_TENANT_ADMIN_PASSWORD")
  );
  try {
    await openAdministration(page, "Tenant 관리", "Tenant 관리");
    const created = [];
    for (const user of users) {
      const response = await fetchJson(
        page,
        `/ae-api/api/v1/administration/tenants/${encodeURIComponent(tenantId)}/users`,
        {
          method: "POST",
          body: JSON.stringify({
            command_id: crypto.randomUUID(),
            subject_id: user.subject_id,
            display_name: user.display_name,
            credential_bootstrap_ref: `oa.invitation:${tenantId}:${user.employee_id}`,
            authority_profile: user.authority_profile,
            metadata: { employee_id: user.employee_id }
          })
        }
      );
      if (![200, 201].includes(response.status)) {
        throw new Error(`TenantUserCreateStatus${response.status}`);
      }
      created.push({ subject_id: user.subject_id, status: response.status });
    }

    const roleId = "installed-tenant-auditor";
    const groupId = "installed-approval-participants";
    const projectManager = users.find(
      item => item.authority_profile === "BUSINESS_APPROVER"
    );
    if (!projectManager) throw new Error("ProjectManagerPrincipalMissing");
    const projectManagerRoleId = "installed-project-manager-capability";
    const projectManagerGroupId = "installed-project-managers";
    const role = await fetchJson(
      page,
      `/ae-api/api/v1/administration/tenants/${tenantId}/authorization/roles/${roleId}`,
      {
        method: "PUT",
        body: JSON.stringify({
          command_id: crypto.randomUUID(),
          display_name: "Installed Tenant Auditor",
          status: "ACTIVE",
          scopes: ["tenant:audit:read"],
          metadata: {}
        })
      }
    );
    const group = await fetchJson(
      page,
      `/ae-api/api/v1/administration/tenants/${tenantId}/authorization/groups/${groupId}`,
      {
        method: "PUT",
        body: JSON.stringify({
          command_id: crypto.randomUUID(),
          display_name: "Installed Approval Participants",
          status: "ACTIVE",
          metadata: {}
        })
      }
    );
    if (role.status !== 200 || group.status !== 200) {
      throw new Error("TenantRoleGroupCreateFailed");
    }
    for (const user of users.slice(1)) {
      const member = await fetchJson(
        page,
        `/ae-api/api/v1/administration/tenants/${tenantId}/authorization/groups/${groupId}/members/${encodeURIComponent(user.subject_id)}`,
        {
          method: "PUT",
          body: JSON.stringify({
            command_id: crypto.randomUUID(),
            status: "ACTIVE",
            expected_revision: 0
          })
        }
      );
      if (member.status !== 200) throw new Error("TenantGroupMemberFailed");
    }
    const groupRole = await fetchJson(
      page,
      `/ae-api/api/v1/administration/tenants/${tenantId}/authorization/groups/${groupId}/roles/${roleId}`,
      {
        method: "PUT",
        body: JSON.stringify({
          command_id: crypto.randomUUID(),
          status: "ACTIVE",
          expected_revision: 0
        })
      }
    );
    if (groupRole.status !== 200) throw new Error("TenantGroupRoleFailed");

    const projectManagerRole = await fetchJson(
      page,
      `/ae-api/api/v1/administration/tenants/${tenantId}/authorization/roles/${projectManagerRoleId}`,
      {
        method: "PUT",
        body: JSON.stringify({
          command_id: crypto.randomUUID(),
          display_name: "Installed Project Manager Capability",
          status: "ACTIVE",
          scopes: ["project:work-code:approve"],
          metadata: {}
        })
      }
    );
    const projectManagerGroup = await fetchJson(
      page,
      `/ae-api/api/v1/administration/tenants/${tenantId}/authorization/groups/${projectManagerGroupId}`,
      {
        method: "PUT",
        body: JSON.stringify({
          command_id: crypto.randomUUID(),
          display_name: "Installed Project Managers",
          status: "ACTIVE",
          metadata: {}
        })
      }
    );
    if (projectManagerRole.status !== 200 || projectManagerGroup.status !== 200) {
      throw new Error(
        `ProjectManagerRoleGroupCreateFailed:role=${projectManagerRole.status}:group=${projectManagerGroup.status}`
      );
    }
    const projectManagerMember = await fetchJson(
      page,
      `/ae-api/api/v1/administration/tenants/${tenantId}/authorization/groups/${projectManagerGroupId}/members/${encodeURIComponent(projectManager.subject_id)}`,
      {
        method: "PUT",
        body: JSON.stringify({
          command_id: crypto.randomUUID(),
          status: "ACTIVE",
          expected_revision: 0
        })
      }
    );
    const projectManagerGroupRole = await fetchJson(
      page,
      `/ae-api/api/v1/administration/tenants/${tenantId}/authorization/groups/${projectManagerGroupId}/roles/${projectManagerRoleId}`,
      {
        method: "PUT",
        body: JSON.stringify({
          command_id: crypto.randomUUID(),
          status: "ACTIVE",
          expected_revision: 0
        })
      }
    );
    if (
      projectManagerMember.status !== 200 ||
      projectManagerGroupRole.status !== 200
    ) {
      throw new Error("ProjectManagerCapabilityBindingFailed");
    }

    const authority = {};
    for (const user of users) {
      const response = await fetchJson(
        page,
        `/ae-api/api/v1/administration/tenants/${tenantId}/authorization/subjects/${encodeURIComponent(user.subject_id)}/effective-authorization`
      );
      const scopes = effectiveAuthorizationScopes(response.body);
      if (response.status !== 200 || scopes === null) {
        throw new Error(`EffectiveAuthorizationUnavailable:${response.status}`);
      }
      authority[user.authority_profile + ":" + user.subject_id] = scopes;
    }
    const requester = users.find(item => item.authority_profile === "ORDINARY_USER");
    const business = users.filter(item => item.authority_profile === "BUSINESS_APPROVER");
    const accounting = users.find(item => item.authority_profile === "ACCOUNTING_APPROVER");
    const requesterScopes = authority[`ORDINARY_USER:${requester?.subject_id}`] ?? [];
    const businessScopes = business.map(item => authority[`BUSINESS_APPROVER:${item.subject_id}`] ?? []);
    const accountingScopes = authority[`ACCOUNTING_APPROVER:${accounting?.subject_id}`] ?? [];
    const sod = {
      distinct_principals: new Set(users.map(item => item.subject_id)).size === 4,
      requester_cannot_decide: !requesterScopes.includes("approval:decide"),
      business_can_decide: business.length === 2 && businessScopes.every(scopes => scopes.includes("approval:decide")),
      business_cannot_post: businessScopes.every(scopes => !scopes.includes("finance:journal:approve")),
      accounting_can_post: accountingScopes.includes("finance:journal:approve"),
      project_manager_capability_bound: businessScopes[0]?.includes("project:work-code:approve") === true,
      project_manager_capability_isolated: businessScopes.slice(1).every(
        scopes => !scopes.includes("project:work-code:approve")
      ) && !accountingScopes.includes("project:work-code:approve")
    };
    if (!Object.values(sod).every(Boolean)) throw new Error("TenantSoDAdmissionFailed");
    await page.getByRole("tab", { name: "Role과 Group" }).click();
    const refreshedAuthorization = page.waitForResponse(response =>
      response.url().includes(`/api/v1/administration/tenants/${tenantId}/authorization`) &&
      response.request().method() === "GET"
    );
    await page.getByRole("button", { name: "새로고침" }).click();
    if ((await refreshedAuthorization).status() !== 200) {
      throw new Error("TenantAuthorizationRefreshFailed");
    }
    await page.getByText(roleId, { exact: true }).waitFor();
    await page.getByText(groupId, { exact: true }).waitFor();
    const screenshot = await capture(page, "02-users-role-group-sod.png");
    const crossTenant = await fetchJson(
      page,
      "/ae-api/api/v1/administration/tenants/OTHER/authorization"
    );
    return {
      status: "PASS",
      created,
      role_status: role.status,
      group_status: group.status,
      group_role_status: groupRole.status,
      project_manager_role_status: projectManagerRole.status,
      project_manager_group_status: projectManagerGroup.status,
      project_manager_group_role_status: projectManagerGroupRole.status,
      sod,
      cross_tenant_status: crossTenant.status,
      screenshots: [screenshot]
    };
  } finally {
    await context.close();
  }
}

async function organizationPhase(browser) {
  const tenantId = required("NEX_MYBEE_W80_CA00M10_TENANT_ID");
  const users = jsonValue("NEX_MYBEE_W80_CA00M10_USERS_JSON");
  const { context, page } = await authenticatedPage(
    browser,
    required("NEX_MYBEE_W80_CA00M10_TENANT_ADMIN_EMPLOYEE_ID"),
    required("NEX_MYBEE_W80_CA00M10_TENANT_ADMIN_PASSWORD")
  );
  try {
    const base = `/ae-api/api/v1/administration/tenants/${tenantId}/organization`;
    const initial = await fetchJson(page, base);
    if (initial.status !== 200) throw new Error("OrganizationSnapshotUnavailable");
    const units = Array.isArray(initial.body?.org_units) ? initial.body.org_units : [];
    const positions = Array.isArray(initial.body?.positions) ? initial.body.positions : [];
    const assignments = Array.isArray(initial.body?.position_assignments)
      ? initial.body.position_assignments : [];
    const businessUnit = units.find(item => item.org_unit_code === "M1-BUSINESS");
    const financeUnit = units.find(item => item.org_unit_code === "M1-FINANCE");
    if (!businessUnit || !financeUnit) throw new Error("OrganizationSeedUnitsMissing");

    for (const user of users) {
      const target = user.authority_profile === "ACCOUNTING_APPROVER"
        ? financeUnit : businessUnit;
      const membership = await fetchJson(page, `${base}/memberships`, {
        method: "POST",
        body: JSON.stringify({
          org_membership_id: crypto.randomUUID(),
          org_unit_id: target.org_unit_id,
          principal_ref: { type: "oa.user", id: user.subject_id },
          membership_kind: "PRIMARY",
          effective_from: new Date().toISOString()
        })
      });
      if (membership.status !== 201) throw new Error("OrganizationMembershipFailed");
    }

    const businessApprovers = users.filter(item => item.authority_profile === "BUSINESS_APPROVER");
    const leadership = [];
    for (const [index, positionType] of ["TEAM_LEAD", "CEO"].entries()) {
      const principal = businessApprovers[index];
      if (!principal) throw new Error("OrganizationLeadershipPrincipalMissing");
      let position = activeLeadershipPosition(
        positions,
        businessUnit.org_unit_id,
        positionType
      );
      let positionCreated = false;
      if (!position) {
        const positionId = crypto.randomUUID();
        const created = await fetchJson(page, `${base}/positions`, {
          method: "POST",
          body: JSON.stringify({
            position_id: positionId,
            position_type: positionType,
            org_unit_id: businessUnit.org_unit_id
          })
        });
        if (created.status !== 201) throw new Error("OrganizationLeadershipPositionFailed");
        position = { position_id: positionId, position_type: positionType };
        positions.push(position);
        positionCreated = true;
      }
      let assignmentCreated = false;
      if (!hasActiveLeadershipAssignment(
        assignments,
        position.position_id,
        principal.subject_id
      )) {
        const assignmentId = crypto.randomUUID();
        const assigned = await fetchJson(page, `${base}/position-assignments`, {
          method: "POST",
          body: JSON.stringify({
            position_assignment_id: assignmentId,
            position_id: position.position_id,
            principal_ref: { type: "oa.user", id: principal.subject_id },
            effective_from: new Date().toISOString()
          })
        });
        if (assigned.status !== 201) throw new Error("OrganizationLeadershipAssignmentFailed");
        assignments.push({
          position_assignment_id: assignmentId,
          position_id: position.position_id,
          principal_id: principal.subject_id,
          status: "ACTIVE"
        });
        assignmentCreated = true;
      }
      leadership.push({
        subject_id: principal.subject_id,
        position_type: positionType,
        position_created: positionCreated,
        assignment_created: assignmentCreated
      });
    }

    await openAdministration(page, "Tenant 관리", "Tenant 관리");
    await page.getByRole("tab", { name: "조직도" }).click();
    await page.getByRole("region", { name: "Tenant 조직도" }).waitFor();
    const leadershipTable = page.getByRole("region", { name: "리더 직책 담당자" });
    for (const item of leadership) {
      await leadershipTable.getByText(item.subject_id, { exact: true }).waitFor();
    }
    const screenshot = await capture(page, "03-organization-and-leadership.png");
    const finalSnapshot = await fetchJson(page, base);
    return {
      status: "PASS",
      membership_count: finalSnapshot.body?.memberships?.length ?? 0,
      position_assignment_count: finalSnapshot.body?.position_assignments?.length ?? 0,
      leadership,
      screenshots: [screenshot]
    };
  } finally {
    await context.close();
  }
}

async function openProjectApplications(page) {
  await page.getByRole("button", { name: "Project", exact: true }).click();
  await page.getByRole("link", { name: "Project 신청", exact: true }).click();
  await page.getByRole("heading", { name: "Project 신청", exact: true }).waitFor();
}

async function openApprovalInbox(page) {
  await page.getByRole("button", { name: "전자결재", exact: true }).click();
  await page.getByRole("link", { name: "승인함", exact: true }).click();
  await page.getByRole("heading", { name: "승인함", exact: true }).waitFor();
}

async function approveProjectApplication(
  browser,
  user,
  projectName,
  screenshotName,
  expectedReview = null
) {
  const { context, page } = await authenticatedPage(
    browser,
    user.employee_id,
    user.password
  );
  const networkFailures = [];
  const approvalResponses = [];
  const observeFailure = request => {
    let path = "unknown";
    try { path = new URL(request.url()).pathname; } catch { path = "invalid-url"; }
    networkFailures.push({
      method: request.method(),
      path,
      error: String(request.failure()?.errorText ?? "unknown").replaceAll(/[^A-Za-z0-9_.:-]/g, "_").slice(0, 96)
    });
  };
  const observeApprovalResponse = response => {
    const url = new URL(response.url());
    if (!url.pathname.includes("/api/v1/approval-gates/")) return;
    approvalResponses.push({
      method: response.request().method(),
      path: url.pathname.split("/api/v1/approval-gates/")[1]?.slice(0, 120) ?? "unknown",
      status: response.status()
    });
  };
  page.on("requestfailed", observeFailure);
  page.on("response", observeApprovalResponse);
  try {
    await openApprovalInbox(page);
    const deadline = Date.now() + 180_000;
    let item = page.getByRole("button").filter({ hasText: projectName }).first();
    while (Date.now() < deadline && await item.count() === 0) {
      await page.getByRole("button", { name: "새로고침", exact: true }).click();
      await page.waitForTimeout(500);
      item = page.getByRole("button").filter({ hasText: projectName }).first();
    }
    if (await item.count() === 0) throw new Error("ProjectApprovalGateUnavailable");
    await item.click();
    await page.getByRole("heading", { name: "Project 신청 내용", exact: true })
      .waitFor();
    if (expectedReview) {
      await page.getByText(expectedReview.overview, { exact: true }).waitFor();
      await page.getByText(expectedReview.attachmentName, { exact: true }).waitFor();
      const contentLink = page.getByRole("link", {
        name: `${expectedReview.attachmentName} 열기`,
        exact: true
      });
      const href = await contentLink.getAttribute("href");
      if (!href) throw new Error("ProjectAttachmentContentRouteMissing");
      const content = await page.evaluate(async route => {
        const response = await fetch(route, { credentials: "same-origin" });
        return { status: response.status, size: (await response.arrayBuffer()).byteLength };
      }, href);
      if (content.status !== 200 || content.size < 1) {
        throw new Error(`ProjectAttachmentContentUnavailable:${content.status}:${content.size}`);
      }
    }
    await page.getByRole("button", { name: "승인", exact: true }).click();
    await page.getByRole("alertdialog", { name: "이 요청을 승인하시겠습니까?" })
      .waitFor();
    await page.getByRole("button", { name: "승인 확정", exact: true }).click();
    await page.getByRole("heading", { name: "결정이 기록되었습니다" }).waitFor();
    return await capture(page, screenshotName);
  } catch (error) {
    await capture(page, `diagnostic-project-approval-${user.subject_id}.png`).catch(() => null);
    const latest = networkFailures.at(-1);
    const code = String(error?.message ?? error)
      .replaceAll(/[^A-Za-z0-9_.:-]/g, "_")
      .slice(0, 160);
    const network = latest
      ? `${latest.method}:${latest.path}:${latest.error}`
      : "none";
    const responses = approvalResponses.slice(-6)
      .map(value => `${value.method}:${value.path}:${value.status}`)
      .join("|") || "none";
    const alerts = (await page.getByRole("alert").allTextContents().catch(() => []))
      .map(value => value.replaceAll(/[^A-Za-z0-9가-힣_.:-]/g, "_").slice(0, 96))
      .join("|") || "none";
    throw new Error(
      `ProjectApprovalFailure:${user.subject_id}:${code}:network=${network}:responses=${responses}:alerts=${alerts}`
    );
  } finally {
    page.off("requestfailed", observeFailure);
    page.off("response", observeApprovalResponse);
    await context.close();
  }
}

async function rejectProjectApplication(
  browser,
  user,
  projectName,
  rejectionReason,
  screenshotName
) {
  const { context, page } = await authenticatedPage(
    browser,
    user.employee_id,
    user.password
  );
  try {
    await openApprovalInbox(page);
    const deadline = Date.now() + 180_000;
    let item = page.getByRole("button").filter({ hasText: projectName }).first();
    while (Date.now() < deadline && await item.count() === 0) {
      await page.getByRole("button", { name: "새로고침", exact: true }).click();
      await page.waitForTimeout(500);
      item = page.getByRole("button").filter({ hasText: projectName }).first();
    }
    if (await item.count() === 0) throw new Error("ProjectRejectionGateUnavailable");
    await item.click();
    await page.getByRole("heading", { name: "Project 신청 내용", exact: true })
      .waitFor();
    await page.getByLabel(/반려 사유/).fill(rejectionReason);
    await page.getByRole("button", { name: "반려", exact: true }).click();
    await page.getByRole("alertdialog").waitFor();
    await page.getByRole("button", { name: "반려 확정", exact: true }).click();
    await page.getByRole("heading", { name: "결정이 기록되었습니다" }).waitFor();
    await page.getByText("반려됨", { exact: true }).waitFor();
    return await capture(page, screenshotName);
  } finally {
    await context.close();
  }
}

async function projectPhase(browser) {
  const users = jsonValue("NEX_MYBEE_W80_CA00M10_USERS_JSON");
  const requester = users.find(item => item.authority_profile === "ORDINARY_USER");
  const business = users.filter(item => item.authority_profile === "BUSINESS_APPROVER");
  const accounting = users.find(item => item.authority_profile === "ACCOUNTING_APPROVER");
  if (!requester || business.length !== 2 || !accounting) {
    throw new Error("ProjectParticipantSetInvalid");
  }
  const projectName = required("NEX_MYBEE_W80_CA00M10_PROJECT_NAME");
  const projectOverview = "고객용 개발 범위, 일정, 초기 멤버와 운영 인수 조건을 정의합니다.";
  const projectAttachmentName = "project-scope.pdf";
  const rejectedProjectName = `${projectName} 반려 검증`;
  const rejectionReason = "Project 범위와 첨부 근거를 보완해 주세요.";
  const screenshots = [];
  const { context, page } = await authenticatedPage(
    browser,
    requester.employee_id,
    requester.password
  );
  let projectRequestCode = null;
  let rejectedProjectRequestCode = null;
  try {
    await openProjectApplications(page);
    const createButton = page.getByRole("button", { name: "신청서 작성", exact: true });
    await createButton.waitFor();
    const draftActionDeadline = Date.now() + 30_000;
    while (Date.now() < draftActionDeadline && await createButton.isDisabled()) {
      await page.waitForTimeout(100);
    }
    if (await createButton.isDisabled()) throw new Error("ProjectDraftActionDisabled");
    await createButton.click();
    await page.getByLabel("Project 이름").fill(projectName);
    if (await page.getByLabel("Project Owner 계정").inputValue() !== requester.employee_id) {
      throw new Error("ProjectOwnerAuthorityDefaultMismatch");
    }
    await page.getByLabel("Project Manager").selectOption(business[0].subject_id);
    await page.getByLabel("시작일").fill("2026/11/01");
    await page.getByLabel("종료일").fill("2027/10/31");
    await page.getByLabel("Project 개요").fill(projectOverview);
    for (const member of [business[1], accounting]) {
      await page.getByRole("button", { name: "멤버 추가", exact: true }).click();
      await page.getByLabel("사용자").last().selectOption(member.subject_id);
    }
    await saveProjectDraft(page);
    const row = page.locator("tbody tr").filter({ hasText: projectName }).first();
    await row.waitFor();
    projectRequestCode = (await row.locator("td").first().innerText()).trim();
    if (!/^[A-Z0-9]{4}R[0-9]{6}$/.test(projectRequestCode)) {
      throw new Error("ProjectRequestCodeInvalid");
    }
    await row.getByRole("button", { name: "수정", exact: true }).click();
    await page.getByLabel("첨부파일 선택").setInputFiles({
      name: projectAttachmentName,
      mimeType: "application/pdf",
      buffer: Buffer.from("%PDF-1.4\n% NeX Project application evidence\n%%EOF\n")
    });
    await saveProjectDraftAttachment(page, projectRequestCode);
    await page.getByText(projectAttachmentName, { exact: true }).waitFor();
    screenshots.push(await capture(page, "04-project-application-draft.png"));
    await page.getByRole("button", { name: "닫기", exact: true }).click();
    const commandResponses = new Map();
    const observeCommand = response => {
      const url = response.url();
      const command = url.endsWith(":request-approval")
        ? "request-approval"
        : url.endsWith(":submit") ? "submit" : null;
      if (command && response.request().method() === "POST") {
        commandResponses.set(command, response);
      }
    };
    page.on("response", observeCommand);
    await row.getByRole("button", { name: "결재 상신", exact: true }).click();
    const commandDeadline = Date.now() + 30_000;
    while (
      Date.now() < commandDeadline &&
      !commandResponses.has("request-approval") &&
      !(commandResponses.has("submit") && !commandResponses.get("submit").ok())
    ) {
      await page.waitForTimeout(100);
    }
    page.off("response", observeCommand);
    const commandRecords = [];
    for (const [command, response] of commandResponses) {
      commandRecords.push({
        command,
        status: response.status(),
        body: await response.json().catch(() => ({}))
      });
    }
    projectCommandAdmission(commandRecords);
    await row.getByText("결재 진행", { exact: true }).waitFor();
    screenshots.push(await capture(page, "05-project-application-submitted.png"));

    await createButton.click();
    await page.getByLabel("Project 이름").fill(rejectedProjectName);
    await page.getByLabel("Project Manager").selectOption(business[0].subject_id);
    await page.getByLabel("시작일").fill("2026/12/01");
    await page.getByLabel("종료일").fill("2027/11/30");
    await page.getByLabel("Project 개요").fill("위원회 반려 receipt 검증용 신청입니다.");
    await saveProjectDraft(page);
    const rejectedRow = page.locator("tbody tr").filter({ hasText: rejectedProjectName }).first();
    await rejectedRow.waitFor();
    rejectedProjectRequestCode = (await rejectedRow.locator("td").first().innerText()).trim();
    await rejectedRow.getByRole("button", { name: "결재 상신", exact: true }).click();
    await rejectedRow.getByText("결재 진행", { exact: true }).waitFor();
    screenshots.push(await capture(page, "05a-project-application-rejection-submitted.png"));
  } finally {
    await context.close();
  }

  screenshots.push(await approveProjectApplication(
    browser,
    business[0],
    projectName,
    "06-project-committee-stage-1-approved.png",
    { overview: projectOverview, attachmentName: projectAttachmentName }
  ));
  screenshots.push(await approveProjectApplication(
    browser,
    business[1],
    projectName,
    "07-project-committee-stage-2-approved.png",
    { overview: projectOverview, attachmentName: projectAttachmentName }
  ));
  screenshots.push(await rejectProjectApplication(
    browser,
    business[0],
    rejectedProjectName,
    rejectionReason,
    "07a-project-committee-rejected.png"
  ));

  const owner = await authenticatedPage(browser, requester.employee_id, requester.password);
  try {
    await openProjectApplications(owner.page);
    const deadline = Date.now() + 180_000;
    let approved = null;
    let approvedFetchFailures = 0;
    let lastApprovedFetchFailure = null;
    while (Date.now() < deadline && approved === null) {
      let response;
      try {
        response = await fetchJson(
          owner.page,
          "/ae-api/api/v1/project-applications?state=APPROVED&limit=100"
        );
      } catch (error) {
        lastApprovedFetchFailure = String(error?.message ?? error)
          .replaceAll(/[^A-Za-z0-9_.:-]/g, "_")
          .slice(0, 160);
        approvedFetchFailures += 1;
        await owner.page.waitForTimeout(500);
        continue;
      }
      if (response.status !== 200) throw new Error("ApprovedProjectListUnavailable");
      approved = admittedApprovedProject(response.body?.items, projectName);
      if (approved === null) await owner.page.waitForTimeout(500);
    }
    if (approved === null) {
      throw new Error(
        lastApprovedFetchFailure
          ? `ApprovedProjectFetchFailure:${approvedFetchFailures}:${lastApprovedFetchFailure}`
          : "ApprovedProjectReadinessTimeout"
      );
    }
    await waitForApprovedProjectProjection(
      owner.page,
      projectName,
      approved.approved_project_code
    );
    screenshots.push(await capture(owner.page, "08-approved-project-ready.png"));
    const rejectionDeadline = Date.now() + 180_000;
    let rejectedRow = owner.page.locator("tbody tr").filter({ hasText: rejectedProjectName }).first();
    while (Date.now() < rejectionDeadline && await rejectedRow.getByText(rejectionReason, { exact: true }).count() === 0) {
      await owner.page.getByRole("button", { name: "새로고침", exact: true }).click();
      await owner.page.waitForTimeout(500);
      rejectedRow = owner.page.locator("tbody tr").filter({ hasText: rejectedProjectName }).first();
    }
    await rejectedRow.getByText(rejectionReason, { exact: true }).waitFor();
    const rejectedAt = (await rejectedRow.locator("time").innerText()).trim();
    if (!/^\d{4}\/\d{2}\/\d{2} \d{2}:\d{2}:\d{2}$/.test(rejectedAt)) {
      throw new Error("ProjectRejectionTimestampPresentationInvalid");
    }
    screenshots.push(await capture(owner.page, "08a-project-rejection-receipt.png"));
    return {
      status: "PASS",
      project_name: projectName,
      project_request_code: projectRequestCode,
      project_code: approved.approved_project_code,
      rejected_project_name: rejectedProjectName,
      rejected_project_request_code: rejectedProjectRequestCode,
      rejection_reason: rejectionReason,
      rejected_at: rejectedAt,
      downstream_ready: true,
      approved_project_fetch_failures: approvedFetchFailures,
      screenshots
    };
  } finally {
    await owner.context.close();
  }
}

export function singleJourneyChecks(results) {
  const result = results[0] ?? {};
  const finalPair = (result.accounting_documents ?? []).slice(-2);
  return {
    exactly_one_journey: results.length === 1,
    two_distinct_business_stages: result.business_stage_count === 2 &&
      result.business_decisions?.length === 2,
    approved_envelope_materialized: result.approved_envelope_present === true,
    spend_evidence_ready_before_voucher: result.spend_evidence_ready === true,
    voucher_materialized: result.voucher_created === true,
    immutable_journal_completed: result.terminal_status === "SUCCEEDED",
    all_replays_idempotent: result.decision_replay_statuses?.every(status => status === 200) === true,
    accounting_lineage_visible: finalPair.length === 2 &&
      finalPair.map(item => item.approval_domain).join(",") === "BUSINESS_FORMAL,NSL_WRITE" &&
      new Set(finalPair.map(item => item.document_identity)).size === 1 &&
      finalPair.every(item => /^receipt-.+\.pdf$/.test(item.evidence_name)),
    screen_evidence_present: result.screen_capture_count > 0
  };
}

async function journalPhase() {
  const users = jsonValue("NEX_MYBEE_W80_CA00M10_USERS_JSON");
  const requester = users.find(item => item.authority_profile === "ORDINARY_USER");
  const business = users.filter(item => item.authority_profile === "BUSINESS_APPROVER");
  const accounting = users.find(item => item.authority_profile === "ACCOUNTING_APPROVER");
  const mapped = {
    ...process.env,
    NEX_MYBEE_W80_CA00G7_WEB_URL: required("NEX_MYBEE_W80_CA00M10_WEB_URL"),
    NEX_MYBEE_W80_CA00G7_TENANT_ID: required("NEX_MYBEE_W80_CA00M10_TENANT_ID"),
    NEX_MYBEE_W80_CA00G7_SCENARIOS_JSON: required("NEX_MYBEE_W80_CA00M10_SCENARIO_JSON"),
    NEX_MYBEE_W80_CA00G7_REQUESTER_EMPLOYEE_ID: requester.employee_id,
    NEX_MYBEE_W80_CA00G7_REQUESTER_PASSWORD: requester.password,
    NEX_MYBEE_W80_CA00G7_REQUESTER_SUBJECT_ID: requester.subject_id,
    NEX_MYBEE_W80_CA00G7_BUSINESS_EMPLOYEE_ID: business[0].employee_id,
    NEX_MYBEE_W80_CA00G7_BUSINESS_PASSWORD: business[0].password,
    NEX_MYBEE_W80_CA00G7_BUSINESS_SUBJECT_ID: business[0].subject_id,
    NEX_MYBEE_W80_CA00G7_BUSINESS_APPROVERS_JSON: JSON.stringify(business),
    NEX_MYBEE_W80_CA00G7_ACCOUNTING_EMPLOYEE_ID: accounting.employee_id,
    NEX_MYBEE_W80_CA00G7_ACCOUNTING_PASSWORD: accounting.password,
    NEX_MYBEE_W80_CA00G7_SCREENSHOT_DIR: required("NEX_MYBEE_W80_CA00M10_SCREENSHOT_DIR")
  };
  return runProtectedMatrix({
    environ: mapped,
    expectedScenarioCount: 1,
    checkResults: singleJourneyChecks,
    schemaVersion: "mybee_w80_ca00m10_tenant_to_journal.v1",
    screenPrefix: "w80-ca00m10"
  });
}

async function postRestartPhase(browser) {
  const tenantId = required("NEX_MYBEE_W80_CA00M10_TENANT_ID");
  const users = jsonValue("NEX_MYBEE_W80_CA00M10_USERS_JSON");
  const interactionId = required("NEX_MYBEE_W80_CA00M10_INTERACTION_ID");
  const screenshots = [];
  let identityChecks = null;
  const admin = await authenticatedPage(
    browser,
    required("NEX_MYBEE_W80_CA00M10_TENANT_ADMIN_EMPLOYEE_ID"),
    required("NEX_MYBEE_W80_CA00M10_TENANT_ADMIN_PASSWORD")
  );
  try {
    await openAdministration(admin.page, "Tenant 관리", "Tenant 관리");
    await admin.page.getByRole("tab", { name: /접속 이력/ }).click();
    const events = await fetchJson(
      admin.page,
      `/ae-api/api/v1/administration/tenants/${tenantId}/access-events`
    );
    const items = Array.isArray(events.body?.events) ? events.body.events : [];
    const expectedAccounts = [
      required("NEX_MYBEE_W80_CA00M10_TENANT_ADMIN_EMPLOYEE_ID"),
      ...users.map(item => item.subject_id)
    ];
    identityChecks = accessHistoryIdentityChecks(
      items,
      expectedAccounts,
      users.map(item => item.display_name)
    );
    if (!Object.values(identityChecks).every(Boolean)) {
      throw new Error("AccessHistoryIdentityIncomplete");
    }
    await admin.page.getByText(/LOGIN_/).first().waitFor();
    const accessTable = admin.page.getByRole("table", { name: "접속 이력" });
    const accessRows = accessTable.locator("tbody tr");
    if (await accessRows.count() > 25) throw new Error("AccessHistoryPageSizeExceeded");
    await admin.page.getByRole("navigation", { name: "접속 이력 페이지" })
      .waitFor({ timeout: 60_000 });
    screenshots.push(await capture(admin.page, "10-post-restart-access-history.png"));
  } finally {
    await admin.context.close();
  }

  const requester = users.find(item => item.authority_profile === "ORDINARY_USER");
  const owner = await authenticatedPage(browser, requester.employee_id, requester.password);
  try {
    const result = await readResult(owner.page, interactionId);
    if (result?.terminal !== true || result?.result?.status !== "SUCCEEDED") {
      throw new Error("PostRestartAgentResultUnavailable");
    }
    await owner.page.goto(
      `${required("NEX_MYBEE_W80_CA00M10_WEB_URL")}/workspace?interaction_id=${encodeURIComponent(interactionId)}`,
      { waitUntil: "domcontentloaded", timeout: 60_000 }
    );
    const resultSurface = owner.page.locator('[data-ux-region="primary-result"]');
    await resultSurface.getByRole("heading", { name: "전표 등록 결과", exact: true })
      .waitFor({ timeout: 60_000 });
    await resultSurface.getByText("완료", { exact: true }).waitFor({ timeout: 60_000 });
    const voucherTable = resultSurface.getByRole("table", { name: "등록된 전표" });
    for (const heading of ["번호", "구분", "계정과목", "차변", "대변"]) {
      await voucherTable.getByRole("columnheader", { name: heading, exact: true })
        .waitFor({ timeout: 60_000 });
    }
    await voucherTable.getByRole("rowheader", { name: "합계", exact: true })
      .waitFor({ timeout: 60_000 });
    await owner.page.getByText("보관된 Agent 업무 처리 결과를 복구했습니다.", { exact: true })
      .waitFor({ timeout: 60_000 });
    await owner.page.getByRole("button", { name: "로그아웃", exact: true }).waitFor();
    screenshots.push(await capture(owner.page, "11-post-restart-workspace-result.png"));
    return {
      status: "PASS",
      interaction_id: interactionId,
      result_status: result.result.status,
      result_surface_visible: true,
      access_history: identityChecks,
      screenshots
    };
  } finally {
    await owner.context.close();
  }
}

export async function run() {
  const phase = required("NEX_MYBEE_W80_CA00M10_PHASE");
  if (!PHASES.has(phase)) throw new Error("InvalidPhase");
  const screenshotDir = required("NEX_MYBEE_W80_CA00M10_SCREENSHOT_DIR");
  await mkdir(screenshotDir, { recursive: true, mode: 0o700 });
  await chmod(screenshotDir, 0o700);
  if (phase === "journal") return journalPhase();

  const executablePath = String(process.env.NEX_PLAYWRIGHT_CHROMIUM_EXECUTABLE ?? "").trim();
  const browser = await chromium.launch({
    headless: true,
    args: ["--host-resolver-rules=MAP ae.nex-staging.test 127.0.0.1"],
    ...(executablePath ? { executablePath } : {})
  });
  try {
    return phase === "platform" ? await platformPhase(browser)
      : phase === "tenant-users" ? await tenantUsersPhase(browser)
      : phase === "organization" ? await organizationPhase(browser)
      : phase === "project" ? await projectPhase(browser)
      : await postRestartPhase(browser);
  } finally {
    await browser.close();
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  try {
    console.log(JSON.stringify(await run()));
  } catch (error) {
    console.log(JSON.stringify({
      schema_version: "mybee_w80_ca00m10_playwright.v1",
      status: "FAIL",
      failure_code: error instanceof Error
        ? error.message.replace(/[^A-Za-z0-9_.:-]/g, "_").slice(0, 512)
        : "UnknownError",
      secret_included: false,
      raw_prompt_included: false
    }));
    process.exitCode = 1;
  }
}
