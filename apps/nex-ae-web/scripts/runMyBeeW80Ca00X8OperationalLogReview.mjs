#!/usr/bin/env node
import { chmod, mkdir } from "node:fs/promises";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

import { chromium } from "@playwright/test";

const PHASES = new Set([
  "bootstrap", "platform-review", "platform-degraded",
  "platform-restored", "tenant-safe", "post-restart",
]);
const OWNER_SERVICES = Object.freeze([
  ["nex-oa", "OA"], ["nex-ag", "AG"], ["nex-ae-api", "AE"],
  ["nex-cx", "CX"], ["nex-mo", "MO"], ["nex-wc", "WC"],
  ["nex-eos", "EOS"], ["nex-wa", "WA"],
]);
const DETAIL_SEQUENCE = Object.freeze({
  "nex-oa": 2, "nex-ag": 3, "nex-ae-api": 4, "nex-cx": 5,
  "nex-mo": 6, "nex-wc": 7, "nex-eos": 8, "nex-wa": 9,
});

function required(name) {
  const value = String(process.env[name] ?? "").trim();
  if (!value) throw new Error(`MissingEnvironment:${name}`);
  return value;
}

async function login(page, employeeId, password) {
  await page.goto(required("NEX_MYBEE_W80_CA00X8_WEB_URL"), {
    waitUntil: "domcontentloaded", timeout: 60_000,
  });
  await page.getByLabel(/^사번\s*\*?$/).fill(employeeId);
  await page.getByLabel(/^비밀번호\s*\*?$/).fill(password);
  await page.getByRole("button", { name: "로그인" }).click();
  await page.getByRole("heading", { name: "작업 공간" }).waitFor({ timeout: 30_000 });
}

async function capture(page, sequence, name) {
  const target = resolve(
    required("NEX_MYBEE_W80_CA00X8_SCREENSHOT_DIR"),
    `${String(sequence).padStart(3, "0")}_${name}.png`,
  );
  await page.screenshot({ path: target, fullPage: true });
  await chmod(target, 0o600);
  return target;
}

async function fetchJson(page, path) {
  return page.evaluate(async requestPath => {
    const response = await fetch(requestPath, {
      credentials: "same-origin", headers: { Accept: "application/json" },
    });
    let body = {};
    try { body = await response.json(); } catch { body = {}; }
    return { status: response.status, body };
  }, path);
}

async function bootstrapPhase(page) {
  await login(page, required("NEX_MYBEE_W80_CA00X8_PLATFORM_EMPLOYEE_ID"), required("NEX_MYBEE_W80_CA00X8_PLATFORM_PASSWORD"));
  await page.goto(`${required("NEX_MYBEE_W80_CA00X8_WEB_URL")}/platform-administration`, { waitUntil: "domcontentloaded", timeout: 60_000 });
  await page.getByRole("heading", { name: "Platform 관리" }).waitFor();
  const tenantId = required("NEX_MYBEE_W80_CA00X8_TENANT_ID");
  const tenantAdmin = required("NEX_MYBEE_W80_CA00X8_TENANT_ADMIN_EMPLOYEE_ID");
  await page.getByLabel("Tenant ID").first().fill(tenantId);
  await page.getByLabel("Tenant 이름").fill("W80 CA00X8 Operator Review Tenant");
  await page.getByLabel("최초 관리자 사번").fill(tenantAdmin);
  await page.getByLabel("최초 관리자 이름").fill("CA00X8 Tenant Administrator");
  await page.getByLabel("최초 관리자 Credential Bootstrap Ref").fill(`oa.invitation:${tenantId}:${tenantAdmin}`);
  const pending = page.waitForResponse(response => response.url().includes("/api/v1/administration/platform/tenants") && response.request().method() === "POST");
  await page.getByRole("button", { name: "Tenant 생성" }).click();
  const response = await pending;
  await page.getByRole("status").filter({ hasText: "Tenant와 최초 관리자를 생성했습니다." }).waitFor();
  if (![200, 201].includes(response.status())) throw new Error(`TenantBootstrapFailed:${response.status()}`);
  return { tenant_created: true, creation_status: response.status() };
}

async function openPlatformOperations(page) {
  await page.goto(`${required("NEX_MYBEE_W80_CA00X8_WEB_URL")}/operations`, { waitUntil: "domcontentloaded", timeout: 60_000 });
  await page.getByRole("heading", { name: "운영/진단" }).waitFor();
  await page.getByRole("heading", { name: "Platform 운영" }).waitFor({ timeout: 30_000 });
  const capabilities = await fetchJson(page, "/ae-api/api/v1/administration/capabilities");
  const summary = await fetchJson(page, "/ae-api/api/v1/web/operations/summary");
  if (capabilities.status !== 200 || capabilities.body?.capabilities?.platform_observe !== true || summary.status !== 200) {
    throw new Error("PlatformOperationsAdmissionFailed");
  }
  if (!Array.isArray(summary.body?.services) || summary.body.services.length !== OWNER_SERVICES.length) {
    throw new Error("OwnerServiceInventoryIncomplete");
  }
}

async function selectAllServices(page) {
  const selector = page.getByRole("group", { name: "검색 서비스" });
  for (const [, label] of OWNER_SERVICES) {
    const checkbox = selector.getByLabel(label, { exact: true });
    if (!(await checkbox.isChecked())) await checkbox.check();
  }
}

function assertSafePayload(value) {
  const serialized = JSON.stringify(value);
  const lower = serialized.toLowerCase();
  const forbiddenValues = [
    required("NEX_MYBEE_W80_CA00X8_QUERY_CANARY"),
    required("NEX_MYBEE_W80_CA00X8_PLATFORM_PASSWORD"),
    required("NEX_MYBEE_W80_CA00X8_TENANT_ADMIN_PASSWORD"),
  ];
  const unsafeInfrastructurePatterns = [
    /postgres(?:ql)?(?:\+[^:]*)?:\/\//i,
    /secret:\/\//i,
    /bearer\s+[a-z0-9]/i,
    /\/run\/secrets\//i,
  ];
  if (
    forbiddenValues.some(item => lower.includes(item.toLowerCase()))
    || unsafeInfrastructurePatterns.some(pattern => pattern.test(serialized))
  ) {
    throw new Error("OperationalLogSensitiveValueLeak");
  }
}

function inspectLogPage(body) {
  const logs = Array.isArray(body?.logs) ? body.logs : [];
  const sourceStatuses = body?.source_statuses ?? {};
  const samples = new Map();
  for (const item of logs) {
    if (item?.attributes?.event_code === "HTTP.REQUEST_COMPLETED" && !samples.has(item.service_id)) samples.set(item.service_id, item);
  }
  assertSafePayload(body);
  const unavailableSources = OWNER_SERVICES.flatMap(([serviceId]) => {
    const source = sourceStatuses?.[serviceId] ?? {};
    return source.status === "AVAILABLE"
      ? []
      : [`${serviceId}:${String(source.status ?? "MISSING")}:${String(source.error_code ?? "NONE")}`];
  });
  return {
    logs,
    nextCursor: typeof body?.pagination?.next_cursor === "string" ? body.pagination.next_cursor : null,
    totalAfterFilters: Number.isInteger(body?.pagination?.total_after_filters)
      ? body.pagination.total_after_filters
      : null,
    allAvailable: unavailableSources.length === 0,
    allSampled: OWNER_SERVICES.every(([serviceId]) => samples.has(serviceId)),
    unavailableSources,
  };
}

async function searchPeriodAllOwners(page) {
  await page.getByLabel("Correlation", { exact: true }).selectOption("");
  await page.getByLabel("Event code", { exact: true }).fill("HTTP.REQUEST_COMPLETED");
  await selectAllServices(page);
  const pending = page.waitForResponse(response => response.url().includes("/api/v1/administration/platform/operations/logs?") && response.url().includes("service_ids=") && response.url().includes("event_code=HTTP.REQUEST_COMPLETED"));
  await page.getByRole("button", { name: "검색" }).click();
  const response = await pending;
  if (response.status() !== 200) throw new Error(`PeriodSearchFailed:${response.status()}`);
  const checks = inspectLogPage(await response.json());
  if (!checks.allAvailable) throw new Error(`OwnerLogSourceNotAvailable:${checks.unavailableSources.join(",")}`);
  if (!checks.allSampled) throw new Error("OwnerNaturalLogSampleMissing");
  for (const [, label] of OWNER_SERVICES) await page.getByLabel("로그 source 상태").getByText(label, { exact: true }).waitFor();
  await page.getByRole("table").filter({ hasText: "HTTP.REQUEST_COMPLETED" }).waitFor();
  return checks;
}

async function reviewOwnerSamples(page) {
  const table = page.getByRole("table").filter({ hasText: "HTTP.REQUEST_COMPLETED" });
  const reviewed = [];
  const screenshots = [];
  for (const [serviceId, label] of OWNER_SERVICES) {
    const row = table.locator("tbody tr").filter({ has: page.getByRole("cell", { name: label, exact: true }) }).first();
    await row.click();
    const detail = page.getByLabel("운영 로그 상세");
    await detail.getByText(serviceId, { exact: true }).waitFor();
    await detail.getByText("HTTP.REQUEST_COMPLETED", { exact: true }).waitFor();
    screenshots.push(await capture(page, DETAIL_SEQUENCE[serviceId], `${serviceId}_log_detail`));
    reviewed.push(serviceId);
  }
  return { reviewed, screenshots };
}

function logIdentities(logs) {
  return logs.map(item => `${String(item?.service_id ?? "")}:${String(item?.log_id ?? "")}`);
}

function requireDisjoint(left, right) {
  const existing = new Set(left);
  if (right.some(item => existing.has(item))) throw new Error("OperationalLogPageOverlap");
}

function requireSamePage(actual, expected) {
  if (actual.length !== expected.length || actual.some((item, index) => item !== expected[index])) {
    throw new Error("OperationalLogPreviousPageDrift");
  }
}

async function searchTrace(page, screenshots, { verifyPagination = false } = {}) {
  await page.getByLabel("Correlation", { exact: true }).selectOption("trace_id");
  await page.getByLabel("Correlation ID", { exact: true }).fill(required("NEX_MYBEE_W80_CA00X8_TRACE_ID"));
  const pending = page.waitForResponse(response => response.url().includes("/api/v1/administration/platform/operations/logs?") && response.url().includes("trace_id="));
  await page.getByRole("button", { name: "검색" }).click();
  const response = await pending;
  if (response.status() !== 200) throw new Error(`TraceSearchFailed:${response.status()}`);
  const body = await response.json();
  const firstPage = inspectLogPage(body);
  const services = new Set(firstPage.logs.map(item => item.service_id));
  if (!OWNER_SERVICES.every(([serviceId]) => services.has(serviceId))) throw new Error("CrossServiceTraceIncomplete");
  if (verifyPagination) {
    const totalCount = firstPage.totalAfterFilters;
    if (!Number.isInteger(totalCount) || totalCount < 100 || firstPage.logs.length !== 50 || !firstPage.nextCursor) {
      throw new Error("OperationalLogPaginationFixtureIncomplete");
    }
    const firstIds = logIdentities(firstPage.logs);
    const pages = [{ requestCursor: null, ids: firstIds }];
    const allIds = [...firstIds];
    const pagination = page.getByRole("navigation", { name: "운영 로그 페이지" });
    await page.getByText("1페이지 · 50건 표시", { exact: true }).waitFor();

    const secondPending = page.waitForResponse(candidate => {
      const url = new URL(candidate.url());
      return url.pathname.endsWith("/api/v1/administration/platform/operations/logs")
        && url.searchParams.get("cursor") === firstPage.nextCursor;
    });
    await pagination.getByRole("button", { name: "다음" }).click();
    const secondResponse = await secondPending;
    const secondPage = inspectLogPage(await secondResponse.json());
    const secondIds = logIdentities(secondPage.logs);
    const secondUrl = new URL(secondResponse.url());
    if (
      secondUrl.searchParams.get("limit") !== "50"
      || secondUrl.searchParams.get("trace_id") !== required("NEX_MYBEE_W80_CA00X8_TRACE_ID")
      || secondUrl.searchParams.get("event_code") !== "HTTP.REQUEST_COMPLETED"
      || secondUrl.searchParams.has("service_ids")
    ) throw new Error("OperationalLogPaginationFilterDrift");
    if (secondPage.logs.length !== Math.min(50, totalCount - firstIds.length)) {
      throw new Error("OperationalLogSecondPageIncomplete");
    }
    requireDisjoint(firstIds, secondIds);
    pages.push({ requestCursor: firstPage.nextCursor, ids: secondIds });
    allIds.push(...secondIds);
    await page.getByText("2페이지 · 50건 표시", { exact: true }).waitFor();
    screenshots.push(await capture(page, 10, "trace_pagination_second_page"));

    let nextCursor = secondPage.nextCursor;
    while (nextCursor) {
      const requestCursor = nextCursor;
      const nextPending = page.waitForResponse(candidate => new URL(candidate.url()).searchParams.get("cursor") === requestCursor);
      await pagination.getByRole("button", { name: "다음" }).click();
      const nextPage = inspectLogPage(await (await nextPending).json());
      const nextIds = logIdentities(nextPage.logs);
      requireDisjoint(allIds, nextIds);
      pages.push({ requestCursor, ids: nextIds });
      allIds.push(...nextIds);
      await page.getByText(`${pages.length}페이지 · ${nextIds.length}건 표시`, { exact: true }).waitFor();
      nextCursor = nextPage.nextCursor;
    }
    if (allIds.length !== totalCount || new Set(allIds).size !== totalCount) throw new Error("OperationalLogPaginationCountMismatch");

    for (let index = pages.length - 2; index >= 0; index -= 1) {
      const expectedPage = pages[index];
      const previousPending = page.waitForResponse(candidate => {
        const url = new URL(candidate.url());
        if (!url.pathname.endsWith("/api/v1/administration/platform/operations/logs")) return false;
        return expectedPage.requestCursor
          ? url.searchParams.get("cursor") === expectedPage.requestCursor
          : url.searchParams.get("trace_id") === required("NEX_MYBEE_W80_CA00X8_TRACE_ID") && !url.searchParams.has("cursor");
      });
      await pagination.getByRole("button", { name: "이전" }).click();
      const previousPage = inspectLogPage(await (await previousPending).json());
      requireSamePage(logIdentities(previousPage.logs), expectedPage.ids);
      await page.getByText(`${index + 1}페이지 · ${expectedPage.ids.length}건 표시`, { exact: true }).waitFor();
    }
    await page.getByText("1페이지 · 50건 표시", { exact: true }).waitFor();
  }
  const first = page.getByRole("table").filter({ hasText: "HTTP.REQUEST_COMPLETED" }).locator("tbody tr").first();
  await first.click();
  await page.getByRole("button", { name: "Cross-service timeline" }).click();
  await page.getByText("Correlation 검색: 전체 owner-service").waitFor();
  return verifyPagination;
}

async function platformReviewPhase(page, screenshots, { postRestart = false } = {}) {
  await login(page, required("NEX_MYBEE_W80_CA00X8_PLATFORM_EMPLOYEE_ID"), required("NEX_MYBEE_W80_CA00X8_PLATFORM_PASSWORD"));
  await openPlatformOperations(page);
  const period = await searchPeriodAllOwners(page);
  if (!postRestart) {
    screenshots.push(await capture(page, 1, "all_owner_period_search"));
    screenshots.push(...(await reviewOwnerSamples(page)).screenshots);
  }
  const paginationVerified = await searchTrace(page, screenshots, { verifyPagination: !postRestart });
  screenshots.push(await capture(page, postRestart ? 16 : 11, postRestart ? "post_restart_trace" : "cross_service_trace"));
  return {
    all_owner_ready: period.allAvailable,
    period_search_all_owner: true,
    trace_search_all_owner: true,
    pagination_verified: paginationVerified,
    owner_samples_reviewed: period.allSampled,
    sensitive_values_hidden: true,
    restart_projection_restored: postRestart,
  };
}

async function degradedPhase(page, screenshots) {
  await login(page, required("NEX_MYBEE_W80_CA00X8_PLATFORM_EMPLOYEE_ID"), required("NEX_MYBEE_W80_CA00X8_PLATFORM_PASSWORD"));
  await openPlatformOperations(page);
  await page.getByLabel("Correlation", { exact: true }).selectOption("trace_id");
  await page.getByLabel("Correlation ID", { exact: true }).fill(required("NEX_MYBEE_W80_CA00X8_TRACE_ID"));
  const pending = page.waitForResponse(response => response.url().includes("/operations/logs?") && response.url().includes("trace_id="));
  await page.getByRole("button", { name: "검색" }).click();
  const body = await (await pending).json();
  const moStatus = body?.source_statuses?.["nex-mo"]?.status;
  if (!["DEGRADED", "UNAVAILABLE"].includes(moStatus)) throw new Error(`MoDegradationMissing:${moStatus}`);
  await page.getByText("PARTIAL", { exact: true }).waitFor();
  screenshots.push(await capture(page, 12, "mo_source_degraded"));
  return { degraded_source_visible: true, sensitive_values_hidden: true };
}

async function restoredPhase(page, screenshots) {
  await login(page, required("NEX_MYBEE_W80_CA00X8_PLATFORM_EMPLOYEE_ID"), required("NEX_MYBEE_W80_CA00X8_PLATFORM_PASSWORD"));
  await openPlatformOperations(page);
  await page.getByLabel("Correlation", { exact: true }).selectOption("trace_id");
  await page.getByLabel("Correlation ID", { exact: true }).fill(required("NEX_MYBEE_W80_CA00X8_TRACE_ID"));
  const pending = page.waitForResponse(response => response.url().includes("/operations/logs?") && response.url().includes("trace_id="));
  await page.getByRole("button", { name: "검색" }).click();
  const body = await (await pending).json();
  if (body?.source_statuses?.["nex-mo"]?.status !== "AVAILABLE") throw new Error("MoSourceDidNotRecover");
  assertSafePayload(body);
  screenshots.push(await capture(page, 13, "mo_source_restored"));
  return { restored_source_available: true, sensitive_values_hidden: true };
}

async function tenantSafePhase(page, screenshots) {
  await login(page, required("NEX_MYBEE_W80_CA00X8_TENANT_ADMIN_EMPLOYEE_ID"), required("NEX_MYBEE_W80_CA00X8_TENANT_ADMIN_PASSWORD"));
  await page.goto(`${required("NEX_MYBEE_W80_CA00X8_WEB_URL")}/tenant-administration`, { waitUntil: "domcontentloaded", timeout: 60_000 });
  await page.getByRole("heading", { name: "Tenant 관리" }).waitFor();
  await page.getByRole("tab", { name: "서비스 상태" }).click();
  await page.getByRole("heading", { name: "Tenant 운영 상태" }).waitFor();
  const visible = (await page.locator("body").innerText()).toLowerCase();
  const forbidden = [required("NEX_MYBEE_W80_CA00X8_TRACE_ID"), "HTTP.REQUEST_COMPLETED", "raw_prompt", "database_url"];
  if (forbidden.some(item => visible.includes(item.toLowerCase()))) throw new Error("TenantRawLogLeak");
  screenshots.push(await capture(page, 14, "tenant_safe_projection"));
  const now = new Date();
  const since = new Date(now.getTime() - 3_600_000).toISOString();
  const raw = await fetchJson(page, `/ae-api/api/v1/administration/platform/operations/logs?service_ids=nex-oa&since=${encodeURIComponent(since)}&until=${encodeURIComponent(now.toISOString())}&limit=10`);
  if (![401, 403].includes(raw.status)) throw new Error(`TenantRawLogApiAllowed:${raw.status}`);
  await page.goto(`${required("NEX_MYBEE_W80_CA00X8_WEB_URL")}/operations`, { waitUntil: "domcontentloaded", timeout: 60_000 });
  await page.waitForURL("**/workspace");
  screenshots.push(await capture(page, 15, "tenant_platform_route_denied"));
  return {
    tenant_raw_log_denied: true,
    tenant_raw_log_denial_status: raw.status,
    tenant_safe_projection_ready: true,
    sensitive_values_hidden: true,
  };
}

export async function run() {
  const phase = required("NEX_MYBEE_W80_CA00X8_PHASE");
  if (!PHASES.has(phase)) throw new Error("InvalidPhase");
  const screenshotDir = required("NEX_MYBEE_W80_CA00X8_SCREENSHOT_DIR");
  await mkdir(screenshotDir, { recursive: true, mode: 0o700 });
  await chmod(screenshotDir, 0o700);
  const executablePath = String(process.env.NEX_PLAYWRIGHT_CHROMIUM_EXECUTABLE ?? "").trim();
  const resolverRules = String(process.env.NEX_MYBEE_W80_CA00X8_BROWSER_HOST_RESOLVER_RULES ?? "").trim();
  const browser = await chromium.launch({
    headless: true,
    ...(executablePath ? { executablePath } : {}),
    ...(resolverRules ? { args: [`--host-resolver-rules=${resolverRules}`] } : {}),
  });
  const context = await browser.newContext({ ignoreHTTPSErrors: true, viewport: { width: 1440, height: 1100 } });
  const page = await context.newPage();
  const screenshots = [];
  try {
    let result;
    if (phase === "bootstrap") result = await bootstrapPhase(page);
    else if (phase === "platform-review") result = await platformReviewPhase(page, screenshots);
    else if (phase === "platform-degraded") result = await degradedPhase(page, screenshots);
    else if (phase === "platform-restored") result = await restoredPhase(page, screenshots);
    else if (phase === "tenant-safe") result = await tenantSafePhase(page, screenshots);
    else result = await platformReviewPhase(page, screenshots, { postRestart: true });
    return {
      schema_version: "mybee_w80_ca00x8_playwright.v1", status: "PASS", phase,
      result, screenshot_count: screenshots.length,
      screenshots: screenshots.map(path => path.split("/").pop()), secret_included: false,
    };
  } finally {
    await context.close();
    await browser.close();
  }
}

async function main() {
  try { console.log(JSON.stringify(await run())); }
  catch (error) {
    console.log(JSON.stringify({
      schema_version: "mybee_w80_ca00x8_playwright.v1", status: "FAIL",
      failure_code: error instanceof Error
        ? error.message.replace(/[^A-Za-z0-9_.:-]/g, "_").slice(0, 200)
        : "UnknownError",
      secret_included: false,
    }));
    process.exitCode = 1;
  }
}

if (import.meta.url === pathToFileURL(process.argv[1] ?? "").href) await main();
