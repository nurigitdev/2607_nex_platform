#!/usr/bin/env node
import { chmod, mkdir } from "node:fs/promises";
import { resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

import { chromium } from "@playwright/test";
import { createServer } from "vite";

export const W80_CA00M8_PLAYWRIGHT_SCHEMA_VERSION =
  "mybee_w80_ca00m8_playwright_closure.v1";

const APP_ROOT = fileURLToPath(new URL("..", import.meta.url));
const DEFAULT_EVIDENCE_DIR = resolve(
  APP_ROOT,
  "../../reports/mybee/w80-ca00m8-playwright",
);

export function protectedClosureChecks(observation) {
  return Object.freeze({
    two_authenticated_roles_used: observation.login_count === 2,
    browser_used_ae_facade_only:
      observation.request_paths.length >= 6
      && observation.request_paths.every(path => path.startsWith("/ae-api/")),
    platform_admin_screen_visible: observation.platform_screen_visible === true,
    platform_control_visible: observation.platform_control_visible === true,
    platform_tenant_lifecycle_visible: observation.platform_tenant_lifecycle_visible === true,
    tenant_admin_screen_visible: observation.tenant_screen_visible === true,
    tenant_platform_menu_hidden: observation.tenant_platform_menu_visible === false,
    tenant_direct_route_denied: observation.tenant_direct_route_denied === true,
    soft_removal_explained: observation.soft_removal_explained === true,
    access_audit_visible: observation.access_audit_visible === true,
    tenant_safe_observability_visible: observation.tenant_safe_observability_visible === true,
    private_provider_detail_opaque: observation.private_provider_detail_visible === false,
    four_screen_receipts_written: observation.screenshot_count === 4,
  });
}

export async function runMyBeeW80Ca00M8ProtectedClosure({
  evidenceDir = DEFAULT_EVIDENCE_DIR,
} = {}) {
  const server = await createServer({
    root: APP_ROOT,
    logLevel: "error",
    server: { host: "127.0.0.1", port: 0, strictPort: false },
  });
  let browser;
  try {
    await server.listen();
    const address = server.httpServer?.address();
    if (!address || typeof address === "string") throw new Error("VitePortUnavailable");
    const origin = `http://127.0.0.1:${address.port}`;
    const requests = [];
    const counters = { login: 0 };
    await mkdir(evidenceDir, { recursive: true, mode: 0o700 });
    await chmod(evidenceDir, 0o700);
    browser = await chromium.launch({ headless: true });

    const platformContext = await browser.newContext({ viewport: { width: 1440, height: 1100 } });
    const platformIdentity = { kind: "anonymous" };
    collectRequests(platformContext, requests);
    await platformContext.route("**/ae-api/**", route => handleRoute(route, counters, platformIdentity));
    const platformPage = await platformContext.newPage();
    await login(platformPage, origin, "PLATFORM-ADMIN");
    await platformPage.getByRole("button", { name: "관리" }).click();
    await platformPage.getByRole("link", { name: "Platform 관리" }).click();
    await platformPage.getByRole("heading", { name: "Platform 관리" }).waitFor();
    await platformPage.getByRole("heading", { name: "Tenant 생성" }).waitFor();
    const platformBody = await platformPage.locator("body").innerText();
    await capture(platformPage, evidenceDir, "01-platform-administration.png");
    await platformPage.getByLabel("Tenant ID").first().fill("VO8M");
    await platformPage.getByLabel("Tenant 이름").fill("Protected Tenant");
    await platformPage.getByLabel("최초 관리자 사번").fill("TENANT-ADMIN");
    await platformPage.getByLabel("최초 관리자 이름").fill("Tenant Administrator");
    await capture(platformPage, evidenceDir, "02-platform-tenant-lifecycle.png");

    const tenantContext = await browser.newContext({ viewport: { width: 1440, height: 1100 } });
    const tenantIdentity = { kind: "anonymous" };
    collectRequests(tenantContext, requests);
    await tenantContext.route("**/ae-api/**", route => handleRoute(route, counters, tenantIdentity));
    const tenantPage = await tenantContext.newPage();
    await login(tenantPage, origin, "TENANT-ADMIN");
    await tenantPage.getByRole("button", { name: "관리" }).click();
    const tenantPlatformMenuVisible = await tenantPage
      .getByRole("link", { name: "Platform 관리" })
      .count() > 0;
    await tenantPage.getByRole("link", { name: "Tenant 관리" }).click();
    await tenantPage.getByRole("heading", { name: "Tenant 관리" }).waitFor();
    const tenantBody = await tenantPage.locator("body").innerText();
    await capture(tenantPage, evidenceDir, "03-tenant-administration.png");
    await tenantPage.getByRole("tab", { name: "접속 이력" }).click();
    await tenantPage.getByText("LOGIN_SUCCESS").waitFor();
    const accessAuditVisible = await tenantPage.getByText("FORCED_REVOCATION").isVisible();
    await tenantPage.getByRole("tab", { name: "서비스 상태" }).click();
    await tenantPage.getByRole("heading", { name: "CX 저장·색인" }).waitFor();
    await tenantPage.getByRole("heading", { name: "MO Capability" }).waitFor();
    const observabilityBody = await tenantPage.locator("body").innerText();
    await capture(tenantPage, evidenceDir, "04-tenant-safe-observability.png");

    await tenantPage.evaluate(() => {
      window.history.pushState({}, "", "/platform-administration");
      window.dispatchEvent(new PopStateEvent("popstate"));
    });
    await tenantPage.waitForURL("**/workspace");
    const tenantDirectRouteDenied = tenantPage.url().endsWith("/workspace");

    const observation = Object.freeze({
      login_count: counters.login,
      request_paths: requests,
      platform_screen_visible: platformBody.includes("Platform 관리"),
      platform_control_visible: platformBody.includes("Platform 제어") && platformBody.includes("허용"),
      platform_tenant_lifecycle_visible:
        platformBody.includes("Tenant 생성") && platformBody.includes("Tenant 상태 변경"),
      tenant_screen_visible: tenantBody.includes("Tenant 관리"),
      tenant_platform_menu_visible: tenantPlatformMenuVisible,
      tenant_direct_route_denied: tenantDirectRouteDenied,
      soft_removal_explained: tenantBody.includes("물리 삭제가 아니라 접근 정지"),
      access_audit_visible: accessAuditVisible,
      tenant_safe_observability_visible:
        observabilityBody.includes("CX 저장·색인")
        && observabilityBody.includes("MO Capability")
        && observabilityBody.includes("Provider 내부 상세"),
      private_provider_detail_visible:
        observabilityBody.includes("private-provider-endpoint")
        || observabilityBody.includes("secret-model-revision"),
      screenshot_count: 4,
    });
    const checks = protectedClosureChecks(observation);
    await platformContext.close();
    await tenantContext.close();
    return Object.freeze({
      smoke_schema_version: W80_CA00M8_PLAYWRIGHT_SCHEMA_VERSION,
      status: Object.values(checks).every(Boolean) ? "PASS" : "FAIL",
      runner: Object.freeze({ tool: "Playwright", browser: "chromium", headless: true }),
      observations: Object.freeze({
        request_count: requests.length,
        screenshot_count: observation.screenshot_count,
        evidence_dir: evidenceDir,
        private_payload_included: false,
      }),
      checks,
    });
  } finally {
    if (browser) await browser.close();
    await server.close();
  }
}

function collectRequests(context, requests) {
  context.on("request", request => {
    const path = new URL(request.url()).pathname;
    if (path.startsWith("/ae-api/")) requests.push(path);
  });
}

async function login(page, origin, employeeId) {
  await page.goto(`${origin}/modern.html`, { waitUntil: "networkidle", timeout: 30_000 });
  await page.getByLabel(/^사번\s*\*?$/).fill(employeeId);
  await page.getByLabel(/^비밀번호\s*\*?$/).fill("protected-smoke-password");
  await page.getByRole("button", { name: "로그인" }).click();
  await page.getByRole("heading", { name: "작업 공간" }).waitFor();
}

async function handleRoute(route, counters, identity) {
  const request = route.request();
  const path = new URL(request.url()).pathname.slice("/ae-api".length);
  if (path.endsWith("/session") && request.method() === "GET") return json(route, 401, {});
  if (path.endsWith("/session/login") && request.method() === "POST") {
    counters.login += 1;
    identity.kind = request.postDataJSON().employee_id === "PLATFORM-ADMIN" ? "platform" : "tenant";
    return json(route, 200, activeSession(request.postDataJSON(), identity.kind));
  }
  if (path === "/api/v1/administration/capabilities") {
    return json(route, 200, capabilities(identity.kind));
  }
  if (path.endsWith("/authorization")) {
    return json(route, 200, {
      response_schema_version: "oa_tenant_authorization_administration.v1",
      tenant_id: "VO8M",
      roles: [{ role_id: "finance-reader", display_name: "Finance Reader", status: "ACTIVE" }],
      groups: [{ group_id: "finance-team", display_name: "Finance Team", status: "ACTIVE" }],
      group_members: [],
      group_roles: [],
    });
  }
  if (path.endsWith("/access-events")) {
    return json(route, 200, {
      response_schema_version: "oa_auth_event_list.v1",
      events: [
        { event_id: "event-login", subject_id: "EMP-1", event_type: "LOGIN_SUCCESS", outcome: "SUCCEEDED", occurred_at: "2026-12-01T01:00:00Z" },
        { event_id: "event-revoke", subject_id: "EMP-2", event_type: "FORCED_REVOCATION", outcome: "SUCCEEDED", occurred_at: "2026-12-01T02:00:00Z" },
      ],
    });
  }
  if (path.endsWith("/observability")) return json(route, 200, observability());
  if (path === "/api/v1/administration/platform/tenants" && request.method() === "POST") {
    return json(route, 201, { response_schema_version: "oa_tenant_administration.v1" });
  }
  return json(route, 404, { error_code: "NOT_FOUND", detail: "Not found" });
}

function capabilities(kind) {
  const platform = kind === "platform";
  return {
    projection_schema_version: "ae_administration_capabilities.v1",
    tenant_ref: { type: "oa.tenant", id: platform ? "platform-home" : "VO8M" },
    capabilities: {
      platform_tenant_admin: platform,
      platform_observe: platform,
      platform_control: platform,
      tenant_identity_admin: !platform,
      tenant_authorization_admin: !platform,
      tenant_authorization_read: !platform,
      tenant_audit_read: !platform,
      tenant_observe: !platform,
    },
  };
}

function observability() {
  return {
    projection_schema_version: "ag_tenant_observability.v1",
    tenant_ref: { type: "oa.tenant", id: "VO8M" },
    services: {
      "nex-cx": {
        availability: "AVAILABLE",
        storage: { active_document_count: 12, active_storage_bytes: 4096 },
        index: { status: "READY", indexed_document_count: 12, chunk_count: 48 },
      },
      "nex-mo": {
        availability: "AVAILABLE",
        capabilities: [{ capability: "generation", availability: "AVAILABLE" }],
      },
    },
    privacy: {
      private_payload_included: false,
      infrastructure_detail_included: false,
      cross_tenant_total_included: false,
      provider_identity_included: false,
    },
  };
}

function activeSession(input, kind) {
  const platform = kind === "platform";
  return {
    browser_session_schema_version: "oa_browser_session.v1",
    session_id: `session-w80-ca00m8-${kind}`,
    status: "ACTIVE",
    issuer: "nex-oa",
    audience: "nex-ae-api",
    token_use: "user",
    tenant_ref: { type: "oa.tenant", id: platform ? "platform-home" : "VO8M" },
    subject_ref: { type: "oa.user", id: input.employee_id },
    scopes: platform
      ? ["workspace:use", "platform.tenant:admin", "platform.operations:observe", "platform.operations:control"]
      : ["workspace:use", "tenant.identity:admin", "tenant.authorization:admin", "tenant.authorization:read", "tenant.audit:read", "tenant.operations:observe"],
    roles: platform ? ["platform_admin"] : ["tenant_admin"],
    issued_at: "2026-12-01T00:00:00Z",
    expires_at: "2026-12-01T01:00:00Z",
    auth_time: "2026-12-01T00:00:00Z",
    metadata: {
      raw_token_included: false,
      service_token_included: false,
      password_included: false,
      browser_payload_owner_authoritative: false,
      claim_owner_authoritative: true,
    },
  };
}

async function capture(page, evidenceDir, name) {
  const target = resolve(evidenceDir, name);
  await page.screenshot({ path: target, fullPage: true });
  await chmod(target, 0o600);
}

async function json(route, status, body) {
  await route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
}

export function formatSummary(evidence) {
  return evidence.status === "PASS"
    ? `mybee_w80_ca00m8_playwright=pass checks=${Object.keys(evidence.checks).length} screenshots=${evidence.observations.screenshot_count}`
    : "mybee_w80_ca00m8_playwright=fail reason=checks_failed";
}

export async function main(argv = process.argv.slice(2), output = console.log) {
  try {
    const evidence = await runMyBeeW80Ca00M8ProtectedClosure();
    output(argv.includes("--summary") ? formatSummary(evidence) : JSON.stringify(evidence, null, 2));
    return evidence.status === "PASS" ? 0 : 1;
  } catch (error) {
    output(`mybee_w80_ca00m8_playwright=fail error=${error?.constructor?.name ?? "Error"}`);
    return 1;
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  process.exitCode = await main();
}
