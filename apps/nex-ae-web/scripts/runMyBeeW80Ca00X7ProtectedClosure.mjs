#!/usr/bin/env node
import { chmod, mkdir } from "node:fs/promises";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

import { chromium } from "@playwright/test";

const PHASES = new Set([
  "bootstrap",
  "platform",
  "platform-partial",
  "tenant",
  "post-restart-platform",
  "post-restart-tenant",
]);

function required(name) {
  const value = String(process.env[name] ?? "").trim();
  if (!value) throw new Error(`MissingEnvironment:${name}`);
  return value;
}

async function login(page, employeeId, password) {
  await page.goto(required("NEX_MYBEE_W80_CA00X7_WEB_URL"), {
    waitUntil: "domcontentloaded",
    timeout: 60_000,
  });
  await page.getByLabel(/^사번\s*\*?$/).fill(employeeId);
  await page.getByLabel(/^비밀번호\s*\*?$/).fill(password);
  await page.getByRole("button", { name: "로그인" }).click();
  await page.getByRole("heading", { name: "작업 공간" }).waitFor({ timeout: 30_000 });
}

async function capture(page, sequence, name) {
  const target = resolve(
    required("NEX_MYBEE_W80_CA00X7_SCREENSHOT_DIR"),
    `${String(sequence).padStart(3, "0")}_${name}.png`,
  );
  await page.screenshot({ path: target, fullPage: true });
  await chmod(target, 0o600);
  return target;
}

async function fetchJson(page, path) {
  return page.evaluate(async requestPath => {
    const response = await fetch(requestPath, {
      credentials: "same-origin",
      headers: { Accept: "application/json" },
    });
    let body = {};
    try { body = await response.json(); } catch { body = {}; }
    return { status: response.status, body };
  }, path);
}

async function openPlatformOperations(page) {
  await page.goto(`${required("NEX_MYBEE_W80_CA00X7_WEB_URL")}/operations`, {
    waitUntil: "domcontentloaded",
    timeout: 60_000,
  });
  await page.getByRole("heading", { name: "운영/진단" }).waitFor();
  const capabilities = await fetchJson(page, "/ae-api/api/v1/administration/capabilities");
  const summary = await fetchJson(page, "/ae-api/api/v1/web/operations/summary");
  const safeDiagnostic = {
    capabilities_status: capabilities.status,
    platform_observe: capabilities.body?.capabilities?.platform_observe === true,
    platform_control: capabilities.body?.capabilities?.platform_control === true,
    summary_status: summary.status,
    summary_error_code: String(summary.body?.error_code ?? ""),
  };
  if (
    safeDiagnostic.capabilities_status !== 200
    || safeDiagnostic.platform_observe !== true
    || safeDiagnostic.summary_status !== 200
  ) {
    throw new Error(`PlatformOperationsAdmissionFailed:${JSON.stringify(safeDiagnostic)}`);
  }
  await page.getByRole("heading", { name: "Platform 운영" }).waitFor({ timeout: 30_000 });
}

async function searchTrace(page) {
  await page.getByLabel("Correlation", { exact: true }).selectOption("trace_id");
  await page.getByLabel("Correlation ID", { exact: true }).fill(required("NEX_MYBEE_W80_CA00X7_TRACE_ID"));
  const responsePromise = page.waitForResponse(response =>
    response.url().includes("/api/v1/administration/platform/operations/logs?")
      && response.url().includes("trace_id="),
  );
  await page.getByRole("button", { name: "검색" }).click();
  const response = await responsePromise;
  if (response.status() !== 200) throw new Error(`TraceSearchFailed:${response.status()}`);
  await page.getByRole("table").filter({ hasText: "CA00X.PROTECTED.ACCEPTANCE" }).waitFor();
}

async function bootstrapPhase(page) {
  await login(
    page,
    required("NEX_MYBEE_W80_CA00X7_PLATFORM_EMPLOYEE_ID"),
    required("NEX_MYBEE_W80_CA00X7_PLATFORM_PASSWORD"),
  );
  await page.goto(`${required("NEX_MYBEE_W80_CA00X7_WEB_URL")}/platform-administration`, {
    waitUntil: "domcontentloaded",
    timeout: 60_000,
  });
  await page.getByRole("heading", { name: "Platform 관리" }).waitFor();
  const tenantId = required("NEX_MYBEE_W80_CA00X7_TENANT_ID");
  const tenantAdmin = required("NEX_MYBEE_W80_CA00X7_TENANT_ADMIN_EMPLOYEE_ID");
  await page.getByLabel("Tenant ID").first().fill(tenantId);
  await page.getByLabel("Tenant 이름").fill("W80 CA00X7 Protected Tenant");
  await page.getByLabel("최초 관리자 사번").fill(tenantAdmin);
  await page.getByLabel("최초 관리자 이름").fill("CA00X Tenant Administrator");
  await page.getByLabel("최초 관리자 Credential Bootstrap Ref").fill(`oa.invitation:${tenantId}:${tenantAdmin}`);
  const responsePromise = page.waitForResponse(response =>
    response.url().includes("/api/v1/administration/platform/tenants")
      && response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Tenant 생성" }).click();
  const response = await responsePromise;
  await page.getByRole("status").filter({ hasText: "Tenant와 최초 관리자를 생성했습니다." }).waitFor();
  if (![200, 201].includes(response.status())) throw new Error(`TenantBootstrapFailed:${response.status()}`);
  const capabilities = await fetchJson(page, "/ae-api/api/v1/administration/capabilities");
  return {
    tenant_created: true,
    creation_status: response.status(),
    capabilities_status: capabilities.status,
    platform_tenant_admin: capabilities.body?.capabilities?.platform_tenant_admin === true,
    platform_observe: capabilities.body?.capabilities?.platform_observe === true,
    platform_control: capabilities.body?.capabilities?.platform_control === true,
  };
}

function forbiddenPlatformDetail(body) {
  return ["private-provider.invalid", "must-not-leak", "private-model-revision"]
    .some(value => body.includes(value));
}

export function protectedClosureChecks(observation) {
  return Object.freeze({
    all_owner_trace_ready: observation.all_owner_trace_ready === true,
    detail_and_timeline_ready: observation.detail_and_timeline_ready === true,
    slo_incident_ready: observation.slo_incident_ready === true,
    partial_source_visible: observation.partial_source_visible === true,
    tenant_safe_projection_ready: observation.tenant_safe_projection_ready === true,
    tenant_platform_route_denied: observation.tenant_platform_route_denied === true,
    cross_tenant_denied: observation.cross_tenant_denied === true,
    diagnostic_payload_hidden: observation.diagnostic_payload_hidden === true,
    restart_projection_restored: observation.restart_projection_restored === true,
  });
}

async function platformPhase(page, screenshots, { postRestart = false } = {}) {
  await login(
    page,
    required("NEX_MYBEE_W80_CA00X7_PLATFORM_EMPLOYEE_ID"),
    required("NEX_MYBEE_W80_CA00X7_PLATFORM_PASSWORD"),
  );
  await openPlatformOperations(page);
  await searchTrace(page);
  const sourceStrip = page.getByLabel("로그 source 상태");
  for (const label of ["OA", "AG", "AE", "CX", "MO", "WC", "EOS", "WA"]) {
    await sourceStrip.getByText(label, { exact: true }).waitFor();
  }
  screenshots.push(await capture(
    page,
    postRestart ? 7 : 1,
    postRestart ? "post_restart_platform_trace" : "platform_trace_all_owner",
  ));

  const firstRow = page.getByRole("table").filter({ hasText: "CA00X.PROTECTED.ACCEPTANCE" }).locator("tbody tr").first();
  await firstRow.click();
  await page.getByRole("heading", { name: "로그 상세" }).waitFor();
  await page.getByRole("button", { name: "Cross-service timeline" }).click();
  await page.getByText("Correlation 검색: 전체 owner-service").waitFor();
  if (!postRestart) screenshots.push(await capture(page, 2, "platform_log_detail_timeline"));

  await page.getByRole("tab", { name: /SLO·Alert·Incident/ }).click();
  await page.getByRole("heading", { name: "SLO" }).waitFor();
  if (!postRestart) screenshots.push(await capture(page, 3, "platform_slo_alert_incident"));
  const body = await page.locator("body").innerText();
  if (forbiddenPlatformDetail(body)) throw new Error("PlatformDiagnosticPayloadLeak");
  return {
    all_owner_trace_ready: true,
    detail_and_timeline_ready: true,
    slo_incident_ready: true,
    diagnostic_payload_hidden: true,
    restart_projection_restored: postRestart,
  };
}

async function partialPhase(page, screenshots) {
  await login(
    page,
    required("NEX_MYBEE_W80_CA00X7_PLATFORM_EMPLOYEE_ID"),
    required("NEX_MYBEE_W80_CA00X7_PLATFORM_PASSWORD"),
  );
  await openPlatformOperations(page);
  await searchTrace(page);
  const sourceStrip = page.getByLabel("로그 source 상태");
  const mo = sourceStrip.locator("div").filter({ has: page.getByText("MO", { exact: true }) });
  await mo.getByText(/사용 불가|부분 장애|권한 거부/).waitFor();
  await page.getByText("PARTIAL").waitFor();
  screenshots.push(await capture(page, 4, "platform_partial_source"));
  return { partial_source_visible: true };
}

async function tenantPhase(page, screenshots, { postRestart = false } = {}) {
  const tenantId = required("NEX_MYBEE_W80_CA00X7_TENANT_ID");
  await login(
    page,
    required("NEX_MYBEE_W80_CA00X7_TENANT_ADMIN_EMPLOYEE_ID"),
    required("NEX_MYBEE_W80_CA00X7_TENANT_ADMIN_PASSWORD"),
  );
  await page.goto(`${required("NEX_MYBEE_W80_CA00X7_WEB_URL")}/tenant-administration`, {
    waitUntil: "domcontentloaded",
    timeout: 60_000,
  });
  await page.getByRole("heading", { name: "Tenant 관리" }).waitFor();
  await page.getByRole("tab", { name: "서비스 상태" }).click();
  await page.getByRole("heading", { name: "Tenant 운영 상태" }).waitFor();
  await page.getByRole("heading", { name: "Tenant 운영 이슈" }).waitFor();
  await page.getByRole("table", { name: "Tenant 운영 이슈 요약" }).waitFor();
  const body = await page.locator("body").innerText();
  const forbidden = [
    "Protected owner operation failed safely.",
    "private-provider.invalid",
    "private-model-revision",
    required("NEX_MYBEE_W80_CA00X7_TRACE_ID"),
  ];
  if (forbidden.some(value => body.includes(value))) throw new Error("TenantDiagnosticPayloadLeak");
  screenshots.push(await capture(
    page,
    postRestart ? 8 : 5,
    postRestart ? "post_restart_tenant_safe_operations" : "tenant_safe_operations",
  ));

  const crossTenant = await fetchJson(
    page,
    `/ae-api/api/v1/administration/tenants/${encodeURIComponent(`${tenantId}-OTHER`)}/observability`,
  );
  await page.goto(`${required("NEX_MYBEE_W80_CA00X7_WEB_URL")}/operations`, {
    waitUntil: "domcontentloaded",
    timeout: 60_000,
  });
  await page.waitForURL("**/workspace");
  if (!postRestart) screenshots.push(await capture(page, 6, "tenant_platform_route_denied"));
  return {
    tenant_safe_projection_ready: true,
    tenant_platform_route_denied: page.url().endsWith("/workspace"),
    cross_tenant_denied: crossTenant.status === 403,
    diagnostic_payload_hidden: true,
    restart_projection_restored: postRestart,
  };
}

export async function run() {
  const phase = required("NEX_MYBEE_W80_CA00X7_PHASE");
  if (!PHASES.has(phase)) throw new Error("InvalidPhase");
  const screenshotDir = required("NEX_MYBEE_W80_CA00X7_SCREENSHOT_DIR");
  await mkdir(screenshotDir, { recursive: true, mode: 0o700 });
  await chmod(screenshotDir, 0o700);
  const executablePath = String(process.env.NEX_PLAYWRIGHT_CHROMIUM_EXECUTABLE ?? "").trim();
  const resolverRules = String(process.env.NEX_MYBEE_W80_CA00X7_BROWSER_HOST_RESOLVER_RULES ?? "").trim();
  const browser = await chromium.launch({
    headless: true,
    ...(executablePath ? { executablePath } : {}),
    ...(resolverRules ? { args: [`--host-resolver-rules=${resolverRules}`] } : {}),
  });
  const context = await browser.newContext({ ignoreHTTPSErrors: true, viewport: { width: 1440, height: 1050 } });
  const page = await context.newPage();
  const screenshots = [];
  try {
    const result = phase === "bootstrap" ? await bootstrapPhase(page)
      : phase === "platform" ? await platformPhase(page, screenshots)
      : phase === "platform-partial" ? await partialPhase(page, screenshots)
      : phase === "tenant" ? await tenantPhase(page, screenshots)
      : phase === "post-restart-platform" ? await platformPhase(page, screenshots, { postRestart: true })
      : await tenantPhase(page, screenshots, { postRestart: true });
    return {
      schema_version: "mybee_w80_ca00x7_playwright.v1",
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

function isMainModule() {
  return process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href;
}

if (isMainModule()) {
  try {
    console.log(JSON.stringify(await run()));
  } catch (error) {
    console.log(JSON.stringify({
      schema_version: "mybee_w80_ca00x7_playwright.v1",
      status: "FAIL",
      failure_code: error instanceof Error ? error.message.replace(/[^A-Za-z0-9_.:-]/g, "_").slice(0, 160) : "UnknownError",
      secret_included: false,
    }));
    process.exitCode = 1;
  }
}
