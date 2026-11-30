#!/usr/bin/env node
import { chmod, mkdir } from "node:fs/promises";
import { resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

import { chromium } from "@playwright/test";
import { createServer } from "vite";

export const W80_CA00L8_PLAYWRIGHT_SCHEMA_VERSION =
  "mybee_w80_ca00l8_playwright_closure.v1";

const APP_ROOT = fileURLToPath(new URL("..", import.meta.url));
const DEFAULT_EVIDENCE_DIR = resolve(
  APP_ROOT,
  "../../reports/mybee/w80-ca00l8-playwright",
);
const PROJECT_ID = "d1d9c8c9-4d39-44f1-bfca-e6d8982b923c";
const PROJECT_CODE = "VO00D260001";
const PROPOSAL_NO = "VO00-NVT0-BP-2026-000001";
const EXECUTION_NO = "VO00-NVT0-SE-2026-000001";
const VOUCHER_NO = "VO00-NVT0-VC-2026-000001";
const JOURNAL_NO = "VO00-NVT0-JE-2026-000001";

export function protectedClosureChecks(observation) {
  return Object.freeze({
    authenticated_session_used: observation.login_count === 1,
    browser_used_ae_facade_only:
      observation.request_paths.length >= 3
      && observation.request_paths.every(path => path.startsWith("/ae-api/")),
    owner_project_facade_used:
      observation.request_paths.includes("/ae-api/api/v1/projects"),
    expense_lineage_facade_used:
      observation.request_paths.some(path => path.includes("/expense-lineage")),
    exact_business_number_filter_used:
      observation.request_urls.some(url => url.includes(`business_number=${PROPOSAL_NO}`)),
    project_code_is_primary: observation.project_code_rendered === true,
    project_uuid_is_opaque: observation.project_uuid_rendered === false,
    operational_measures_separated: observation.operational_measure_count === 3,
    accounting_measures_separated: observation.accounting_measure_count === 3,
    complete_business_number_lineage: observation.business_number_count === 4,
    two_screen_receipts_written: observation.screenshot_count === 2,
  });
}

export async function runMyBeeW80Ca00L8ProtectedClosure({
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
    const requestUrls = [];
    const counters = { login: 0 };
    await mkdir(evidenceDir, { recursive: true, mode: 0o700 });
    await chmod(evidenceDir, 0o700);
    browser = await chromium.launch({ headless: true });

    const context = await browser.newContext({ viewport: { width: 1440, height: 1100 } });
    context.on("request", request => {
      const url = new URL(request.url());
      if (url.pathname.startsWith("/ae-api/")) {
        requests.push(url.pathname);
        requestUrls.push(`${url.pathname}${url.search}`);
      }
    });
    await context.route("**/ae-api/**", route => handleRoute(route, counters));
    const page = await context.newPage();
    await login(page, origin);
    await page.getByRole("button", { name: "Project" }).click();
    await page.getByRole("link", { name: "내 Project" }).click();
    await page.getByRole("heading", { name: "내 Project" }).waitFor();
    await page.getByText(PROJECT_CODE).waitFor();
    await page.getByRole("button", { name: "현황" }).click();
    await page.getByRole("heading", { name: `${PROJECT_CODE} 제품 개발` }).waitFor();
    await page.getByText(PROPOSAL_NO).waitFor();
    await capture(page, evidenceDir, "01-project-expense-lineage.png");
    const body = await page.locator("body").innerText();

    const search = page.getByLabel("업무번호 검색");
    await Promise.all([
      page.waitForRequest(request =>
        request.url().includes("/expense-lineage")
        && request.url().includes(`business_number=${PROPOSAL_NO}`),
      ),
      search.fill(PROPOSAL_NO),
    ]);
    await page.getByText(JOURNAL_NO).waitFor();
    await capture(page, evidenceDir, "02-business-number-search.png");

    const observation = Object.freeze({
      login_count: counters.login,
      request_paths: requests,
      request_urls: requestUrls,
      project_code_rendered: body.includes(PROJECT_CODE),
      project_uuid_rendered: body.includes(PROJECT_ID),
      operational_measure_count: ["승인 ₩10,000", "사용 가능 ₩4,000", "집행·미전기 ₩6,000"]
        .filter(value => body.includes(value)).length,
      accounting_measure_count: ["직접 전기 ₩5,000", "배부 ₩1,000", "미배부 ₩500"]
        .filter(value => body.includes(value)).length,
      business_number_count: [PROPOSAL_NO, EXECUTION_NO, VOUCHER_NO, JOURNAL_NO]
        .filter(value => body.includes(value)).length,
      screenshot_count: 2,
    });
    const checks = protectedClosureChecks(observation);
    await context.close();
    return Object.freeze({
      smoke_schema_version: W80_CA00L8_PLAYWRIGHT_SCHEMA_VERSION,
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

async function login(page, origin) {
  await page.goto(`${origin}/modern.html`, { waitUntil: "networkidle", timeout: 30_000 });
  await page.getByLabel(/^사번\s*\*?$/).fill("EMP-W80-L8");
  await page.getByLabel(/^비밀번호\s*\*?$/).fill("protected-smoke-password");
  await page.getByRole("button", { name: "로그인" }).click();
  await page.getByRole("heading", { name: "작업 공간" }).waitFor();
}

async function handleRoute(route, counters) {
  const request = route.request();
  const url = new URL(request.url());
  const path = url.pathname.slice("/ae-api".length);
  if (path.endsWith("/session") && request.method() === "GET") return json(route, 401, {});
  if (path.endsWith("/session/login") && request.method() === "POST") {
    counters.login += 1;
    return json(route, 200, activeSession(request.postDataJSON()));
  }
  if (path === "/api/v1/projects" && request.method() === "GET") {
    return json(route, 200, {
      schema_version: "ae_owner_project_list.v1",
      items: [ownerProject()],
      limit: 100,
      offset: 0,
    });
  }
  if (path === `/api/v1/projects/${PROJECT_CODE}/expense-lineage` && request.method() === "GET") {
    return json(route, 200, expenseProjection(url.searchParams.get("business_number")));
  }
  return json(route, 404, { error_code: "NOT_FOUND", detail: "Not found" });
}

function ownerProject() {
  return {
    project_id: PROJECT_ID,
    project_code: PROJECT_CODE,
    name: "제품 개발",
    purpose_type: "D",
    status: "ACTIVE",
    start_date: "2026-11-01",
    end_date: null,
    currency: "KRW",
    membership_role: "MANAGER",
  };
}

function expenseProjection(businessNumber) {
  return {
    schema_version: "ae_project_expense_query.v1",
    project_code: PROJECT_CODE,
    project_name: "제품 개발",
    period: { fiscal_year: 2026, period_no: 11 },
    operational_amounts: [{
      currency: "KRW",
      approved_amount: "10000.0000",
      available_approval_amount: "4000.0000",
      executed_unposted_amount: "6000.0000",
    }],
    accounting_actuals: {
      currency: "KRW",
      posted_direct_amount: "5000.0000",
      allocated_amount: "1000.0000",
      unallocated_amount: "500.0000",
    },
    lineage: [{
      proposal_no: PROPOSAL_NO,
      spend_execution_no: EXECUTION_NO,
      voucher_no: VOUCHER_NO,
      journal_no: JOURNAL_NO,
      state: "POSTED",
      amount: "6000.0000",
      currency: "KRW",
    }],
    search: { business_number: businessNumber },
  };
}

function activeSession(input) {
  return {
    browser_session_schema_version: "oa_browser_session.v1",
    session_id: "session-w80-ca00l8",
    status: "ACTIVE",
    issuer: "nex-oa",
    audience: "nex-ae-api",
    token_use: "user",
    tenant_ref: { type: "oa.tenant", id: input.tenant_id },
    subject_ref: { type: "oa.user", id: "employee-w80-ca00l8" },
    scopes: input.requested_scopes,
    roles: ["employee"],
    issued_at: "2026-11-30T00:00:00Z",
    expires_at: "2026-11-30T01:00:00Z",
    auth_time: "2026-11-30T00:00:00Z",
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
    ? `mybee_w80_ca00l8_playwright=pass checks=${Object.keys(evidence.checks).length} screenshots=${evidence.observations.screenshot_count}`
    : "mybee_w80_ca00l8_playwright=fail reason=checks_failed";
}

export async function main(argv = process.argv.slice(2), output = console.log) {
  try {
    const evidence = await runMyBeeW80Ca00L8ProtectedClosure();
    output(argv.includes("--summary") ? formatSummary(evidence) : JSON.stringify(evidence, null, 2));
    return evidence.status === "PASS" ? 0 : 1;
  } catch (error) {
    output(`mybee_w80_ca00l8_playwright=fail error=${error?.constructor?.name ?? "Error"}`);
    return 1;
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  process.exitCode = await main();
}
