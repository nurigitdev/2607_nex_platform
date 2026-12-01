#!/usr/bin/env node
import { chmod, mkdir } from "node:fs/promises";
import { resolve } from "node:path";

import { chromium } from "@playwright/test";

const PHASES = new Set([
  "platform",
  "tenant",
  "ordinary",
  "suspend",
  "denied",
  "post-restart",
]);

function required(name) {
  const value = String(process.env[name] ?? "").trim();
  if (!value) throw new Error(`MissingEnvironment:${name}`);
  return value;
}

async function login(page, employeeId, password, { denied = false } = {}) {
  await page.goto(required("NEX_MYBEE_W80_CA00M9_WEB_URL"), {
    waitUntil: "domcontentloaded",
    timeout: 60_000,
  });
  await page.getByLabel(/^사번\s*\*?$/).fill(employeeId);
  await page.getByLabel(/^비밀번호\s*\*?$/).fill(password);
  await page.getByRole("button", { name: "로그인" }).click();
  if (denied) {
    await page.getByRole("alert").waitFor({ timeout: 30_000 });
    return;
  }
  await page.getByRole("heading", { name: "작업 공간" }).waitFor({ timeout: 30_000 });
}

async function openAdministration(page, linkName, headingName) {
  await page.getByRole("button", { name: "관리" }).click();
  await page.getByRole("link", { name: linkName }).click();
  await page.getByRole("heading", { name: headingName }).waitFor();
}

async function capture(page, directory, name) {
  const target = resolve(directory, name);
  await page.screenshot({ path: target, fullPage: true });
  await chmod(target, 0o600);
  return target;
}

async function fetchJson(page, path, options = {}) {
  return page.evaluate(async ({ path: requestPath, options: requestOptions }) => {
    const response = await fetch(requestPath, {
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", ...(requestOptions.headers ?? {}) },
      ...requestOptions,
    });
    let body = {};
    try { body = await response.json(); } catch { body = {}; }
    return { status: response.status, body };
  }, { path, options });
}

async function waitForLoginAudit(page, tenantId) {
  const deadline = Date.now() + 30_000;
  while (Date.now() < deadline) {
    const response = await fetchJson(
      page,
      `/ae-api/api/v1/administration/tenants/${encodeURIComponent(tenantId)}/access-events`,
    );
    const events = Array.isArray(response.body?.events) ? response.body.events : [];
    if (
      response.status === 200
      && events.some(event => String(event?.event_type ?? "").startsWith("LOGIN_"))
    ) {
      return events;
    }
    await page.waitForTimeout(500);
  }
  throw new Error("LoginAuditUnavailable");
}

async function platformPhase(page, screenshots) {
  await login(page, required("NEX_MYBEE_W80_CA00M9_PLATFORM_EMPLOYEE_ID"), required("NEX_MYBEE_W80_CA00M9_PLATFORM_PASSWORD"));
  await openAdministration(page, "Platform 관리", "Platform 관리");
  const tenantId = required("NEX_MYBEE_W80_CA00M9_TENANT_ID");
  const firstAdmin = required("NEX_MYBEE_W80_CA00M9_TENANT_ADMIN_EMPLOYEE_ID");
  await page.getByLabel("Tenant ID").first().fill(tenantId);
  await page.getByLabel("Tenant 이름").fill("W80 CA00M9 Installed Tenant");
  await page.getByLabel("최초 관리자 사번").fill(firstAdmin);
  await page.getByLabel("최초 관리자 이름").fill("Installed Tenant Administrator");
  await page.getByLabel("최초 관리자 Credential Bootstrap Ref").fill(`oa.invitation:${tenantId}:${firstAdmin}`);
  const responsePromise = page.waitForResponse(response =>
    response.url().includes("/api/v1/administration/platform/tenants")
    && response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Tenant 생성" }).click();
  const response = await responsePromise;
  await page.getByRole("status").filter({ hasText: "Tenant와 최초 관리자를 생성했습니다." }).waitFor();
  const requestBody = response.request().postDataJSON();
  const replay = await fetchJson(page, "/ae-api/api/v1/administration/platform/tenants", {
    method: "POST",
    body: JSON.stringify(requestBody),
  });
  screenshots.push(await capture(page, required("NEX_MYBEE_W80_CA00M9_SCREENSHOT_DIR"), "01-platform-tenant-created.png"));
  return {
    creation_status: response.status(),
    replay_status: replay.status,
    replay_same_tenant: replay.body?.tenant?.tenant_id === tenantId,
    platform_control_visible: await page.getByText("Platform 제어").isVisible(),
  };
}

async function tenantPhase(page, screenshots) {
  const tenantId = required("NEX_MYBEE_W80_CA00M9_TENANT_ID");
  const userId = required("NEX_MYBEE_W80_CA00M9_USER_EMPLOYEE_ID");
  await login(page, required("NEX_MYBEE_W80_CA00M9_TENANT_ADMIN_EMPLOYEE_ID"), required("NEX_MYBEE_W80_CA00M9_TENANT_ADMIN_PASSWORD"));
  await openAdministration(page, "Tenant 관리", "Tenant 관리");
  const platformMenuHidden = await page.getByRole("link", { name: "Platform 관리" }).count() === 0;

  await page.getByLabel(/^사번/).first().fill(userId);
  await page.getByLabel(/^이름/).fill("Installed Accounting Approver");
  await page.getByLabel("권한 프로필").selectOption("ACCOUNTING_APPROVER");
  await page.getByLabel("Credential Bootstrap Ref").fill(`oa.invitation:${tenantId}:${userId}`);
  const createResponse = page.waitForResponse(response =>
    response.url().includes(`/api/v1/administration/tenants/${tenantId}/users`)
    && response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "사용자 추가" }).click();
  await page.getByRole("status").filter({ hasText: "사용자 계정을 추가했습니다." }).waitFor();
  const created = await createResponse;

  await page.getByRole("tab", { name: "Role과 Group" }).click();
  await page.getByLabel("Role ID").fill("installed-auditor");
  await page.getByLabel("Role 이름").fill("Installed Auditor");
  await page.getByLabel("위임 Scope").fill("tenant:audit:read");
  await page.getByRole("button", { name: "Role 저장" }).click();
  await page.getByRole("status").filter({ hasText: "Role을 저장했습니다." }).waitFor();
  await page.getByLabel("Group ID").fill("installed-reviewers");
  await page.getByLabel("Group 이름").fill("Installed Reviewers");
  await page.getByRole("button", { name: "Group 저장" }).click();
  await page.getByRole("status").filter({ hasText: "Group을 저장했습니다." }).waitFor();

  const member = await fetchJson(page, `/ae-api/api/v1/administration/tenants/${tenantId}/authorization/groups/installed-reviewers/members/${userId}`, {
    method: "PUT",
    body: JSON.stringify({ command_id: `m9-member-${tenantId}`, status: "ACTIVE", expected_revision: 0 }),
  });
  const role = await fetchJson(page, `/ae-api/api/v1/administration/tenants/${tenantId}/authorization/groups/installed-reviewers/roles/installed-auditor`, {
    method: "PUT",
    body: JSON.stringify({ command_id: `m9-role-${tenantId}`, status: "ACTIVE", expected_revision: 0 }),
  });
  screenshots.push(await capture(page, required("NEX_MYBEE_W80_CA00M9_SCREENSHOT_DIR"), "02-tenant-users-and-authorization.png"));

  await page.getByRole("tab", { name: /접속 이력/ }).click();
  const accessEvents = await waitForLoginAudit(page, tenantId);
  const capabilitiesResponse = page.waitForResponse(response =>
    response.url().includes("/api/v1/administration/capabilities")
    && response.request().method() === "GET",
  );
  const authorizationResponse = page.waitForResponse(response =>
    response.url().includes(`/api/v1/administration/tenants/${tenantId}/authorization`)
    && response.request().method() === "GET",
  );
  const refreshResponse = page.waitForResponse(response =>
    response.url().includes(`/api/v1/administration/tenants/${tenantId}/access-events`)
    && response.request().method() === "GET",
  );
  const observabilityResponse = page.waitForResponse(response =>
    response.url().includes(`/api/v1/administration/tenants/${tenantId}/observability`)
    && response.request().method() === "GET",
  );
  await page.getByRole("button", { name: "새로고침" }).click();
  const [refreshedCapabilities, refreshedAuthorization, refreshedAccess, refreshedObservability] = await Promise.all([
    capabilitiesResponse,
    authorizationResponse,
    refreshResponse,
    observabilityResponse,
  ]);
  const refreshedPayload = await refreshedAccess.json();
  const refreshedEvents = Array.isArray(refreshedPayload?.events) ? refreshedPayload.events : [];
  const observabilityPayload = await refreshedObservability.json();
  const observabilityError = String(observabilityPayload?.error_code ?? "none");
  await page.waitForTimeout(1_000);
  await capture(page, required("NEX_MYBEE_W80_CA00M9_SCREENSHOT_DIR"), "03-tenant-access-audit.png");
  const accessTab = page.getByRole("tab", { name: /접속 이력/ });
  const accessTabLabel = String(await accessTab.getAttribute("aria-label") ?? "");
  if (!/^접속 이력 [1-9][0-9]*건$/.test(accessTabLabel)) {
    throw new Error(
      `LoginAuditProjectionUnavailable:cap-${refreshedCapabilities.status()}:auth-${refreshedAuthorization.status()}:access-${refreshedAccess.status()}:observe-${refreshedObservability.status()}-${observabilityError}:api-${refreshedEvents.length}:tab-${accessTabLabel}`,
    );
  }
  await accessTab.click();
  const accessTable = page.getByRole("table", { name: "접속 이력" });
  await accessTable.waitFor();
  await accessTable.getByRole("columnheader", { name: "계정" }).waitFor();
  await accessTable.getByRole("columnheader", { name: "이름" }).waitFor();
  await accessTable.getByText(/LOGIN_/).first().waitFor();
  const displayedTimes = await accessTable.locator("tbody tr td:first-child").allTextContents();
  if (displayedTimes.length === 0 || displayedTimes.some(value => !/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/.test(value.trim()))) {
    throw new Error("LoginAuditTimestampPresentationInvalid");
  }
  screenshots.push(resolve(required("NEX_MYBEE_W80_CA00M9_SCREENSHOT_DIR"), "03-tenant-access-audit.png"));
  await page.getByRole("tab", { name: "서비스 상태" }).click();
  await page.getByRole("heading", { name: "CX 저장·색인" }).waitFor();
  await page.getByRole("heading", { name: "MO Capability" }).waitFor();
  const body = await page.locator("body").innerText();
  screenshots.push(await capture(page, required("NEX_MYBEE_W80_CA00M9_SCREENSHOT_DIR"), "04-tenant-safe-observability.png"));

  const crossTenant = await fetchJson(page, "/ae-api/api/v1/administration/tenants/OTHER/authorization");
  await page.evaluate(() => {
    window.history.pushState({}, "", "/platform-administration");
    window.dispatchEvent(new PopStateEvent("popstate"));
  });
  await page.waitForURL("**/workspace");
  const directRouteDenied = page.url().endsWith("/workspace");
  await page.getByRole("button", { name: "로그아웃" }).click();
  await page.getByRole("heading", { name: "사번 로그인" }).waitFor();
  return {
    user_creation_status: created.status(),
    group_member_status: member.status,
    group_role_status: role.status,
    platform_menu_hidden: platformMenuHidden,
    platform_direct_route_denied: directRouteDenied,
    cross_tenant_status: crossTenant.status,
    private_provider_detail_hidden: !body.includes("private-provider") && !body.includes("model_revision"),
    access_event_count: accessEvents.length,
  };
}

async function ordinaryPhase(page, screenshots) {
  await login(page, required("NEX_MYBEE_W80_CA00M9_USER_EMPLOYEE_ID"), required("NEX_MYBEE_W80_CA00M9_USER_PASSWORD"));
  await page.getByRole("button", { name: "로그아웃" }).click();
  await page.getByRole("heading", { name: "사번 로그인" }).waitFor();
  await login(page, required("NEX_MYBEE_W80_CA00M9_USER_EMPLOYEE_ID"), required("NEX_MYBEE_W80_CA00M9_USER_PASSWORD"));
  screenshots.push(await capture(page, required("NEX_MYBEE_W80_CA00M9_SCREENSHOT_DIR"), "05-ordinary-user-workspace.png"));
  return { login_succeeded: true, logout_succeeded: true, active_session_left_for_forced_revocation: true };
}

async function suspendPhase(page, screenshots) {
  await login(page, required("NEX_MYBEE_W80_CA00M9_TENANT_ADMIN_EMPLOYEE_ID"), required("NEX_MYBEE_W80_CA00M9_TENANT_ADMIN_PASSWORD"));
  await openAdministration(page, "Tenant 관리", "Tenant 관리");
  await page.getByLabel(/^사번/).nth(1).fill(required("NEX_MYBEE_W80_CA00M9_USER_EMPLOYEE_ID"));
  await page.getByLabel("변경 상태").selectOption("SUSPENDED");
  await page.getByLabel("변경 사유 코드").fill("INSTALLED_ACCEPTANCE");
  await page.getByRole("button", { name: "상태 변경" }).click();
  await page.getByRole("status").filter({ hasText: "사용자 상태를 변경했습니다." }).waitFor();
  screenshots.push(await capture(page, required("NEX_MYBEE_W80_CA00M9_SCREENSHOT_DIR"), "06-user-suspended.png"));
  return { suspension_succeeded: true };
}

async function deniedPhase(page, screenshots) {
  await login(page, required("NEX_MYBEE_W80_CA00M9_USER_EMPLOYEE_ID"), required("NEX_MYBEE_W80_CA00M9_USER_PASSWORD"), { denied: true });
  screenshots.push(await capture(page, required("NEX_MYBEE_W80_CA00M9_SCREENSHOT_DIR"), "07-suspended-user-login-denied.png"));
  return { suspended_login_denied: true };
}

async function postRestartPhase(page, screenshots) {
  await login(page, required("NEX_MYBEE_W80_CA00M9_TENANT_ADMIN_EMPLOYEE_ID"), required("NEX_MYBEE_W80_CA00M9_TENANT_ADMIN_PASSWORD"));
  await openAdministration(page, "Tenant 관리", "Tenant 관리");
  await page.getByRole("tab", { name: "Role과 Group" }).click();
  await page.getByText("installed-auditor", { exact: true }).waitFor();
  await page.getByText("installed-reviewers", { exact: true }).waitFor();
  await page.getByRole("tab", { name: /접속 이력/ }).click();
  await page.getByText(/LOGIN_/).first().waitFor();
  screenshots.push(await capture(page, required("NEX_MYBEE_W80_CA00M9_SCREENSHOT_DIR"), "08-post-restart-authority-and-audit.png"));
  return { authority_restored: true, audit_restored: true };
}

export async function run() {
  const phase = required("NEX_MYBEE_W80_CA00M9_PHASE");
  if (!PHASES.has(phase)) throw new Error("InvalidPhase");
  const screenshotDir = required("NEX_MYBEE_W80_CA00M9_SCREENSHOT_DIR");
  await mkdir(screenshotDir, { recursive: true, mode: 0o700 });
  await chmod(screenshotDir, 0o700);
  const executablePath = String(process.env.NEX_PLAYWRIGHT_CHROMIUM_EXECUTABLE ?? "").trim();
  const resolverRules = String(process.env.NEX_MYBEE_W80_CA00M9_BROWSER_HOST_RESOLVER_RULES ?? "").trim();
  const browser = await chromium.launch({
    headless: true,
    ...(executablePath ? { executablePath } : {}),
    ...(resolverRules ? { args: [`--host-resolver-rules=${resolverRules}`] } : {}),
  });
  const context = await browser.newContext({ ignoreHTTPSErrors: true, viewport: { width: 1440, height: 1050 } });
  const page = await context.newPage();
  const screenshots = [];
  try {
    const result = phase === "platform" ? await platformPhase(page, screenshots)
      : phase === "tenant" ? await tenantPhase(page, screenshots)
      : phase === "ordinary" ? await ordinaryPhase(page, screenshots)
      : phase === "suspend" ? await suspendPhase(page, screenshots)
      : phase === "denied" ? await deniedPhase(page, screenshots)
      : await postRestartPhase(page, screenshots);
    return {
      schema_version: "mybee_w80_ca00m9_playwright.v1",
      status: "PASS",
      phase,
      result,
      screenshot_count: screenshots.length,
      screenshots: screenshots.map(item => item.split("/").at(-1)),
      secret_included: false,
    };
  } finally {
    await context.close();
    await browser.close();
  }
}

try {
  console.log(JSON.stringify(await run()));
} catch (error) {
  console.log(JSON.stringify({
    schema_version: "mybee_w80_ca00m9_playwright.v1",
    status: "FAIL",
    failure_code: error instanceof Error ? error.message.replace(/[^A-Za-z0-9_.:-]/g, "_").slice(0, 160) : "UnknownError",
    secret_included: false,
  }));
  process.exitCode = 1;
}
