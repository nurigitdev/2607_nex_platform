#!/usr/bin/env node
import { chmod, mkdir, writeFile } from "node:fs/promises";
import { resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

import { chromium } from "@playwright/test";
import { createServer } from "vite";

export const W80_CA00S7_PLAYWRIGHT_SCHEMA = "mybee_w80_ca00s7_budget_playwright.v1";
const APP_ROOT = fileURLToPath(new URL("..", import.meta.url));
const DEFAULT_EVIDENCE_DIR = resolve(APP_ROOT, "../../reports/mybee/w80-ca00s7-budget");
const COMPANY_ID = "3c746864-fc1a-4df1-adab-eb7f9087b725";
const BOOK_ID = "71f0f978-11b0-4134-9a95-76b41a30ed5c";
const BUDGET_ID = "91f0f978-11b0-4134-9a95-76b41a30ed5c";
const BINDING_ID = "92f0f978-11b0-4134-9a95-76b41a30ed5c";

export function budgetPlaywrightChecks(observation) {
  return Object.freeze({
    authenticated_shell_used: observation.login_count === 2,
    ae_facade_only: observation.request_paths.length > 0 && observation.request_paths.every(path => path.startsWith("/ae-api/")),
    project_budget_route_used: observation.request_paths.some(path => path.startsWith("/ae-api/api/v1/project-budgets/overview")),
    project_and_account_codes_visible: observation.project_code_visible && observation.account_code_visible,
    authority_ids_not_rendered: !observation.authority_id_visible,
    posting_policy_visible: observation.posting_policy_visible,
    partitioned_views_visible: observation.partitioned_views_visible,
    balanced_transfer_editor_visible: observation.transfer_source_visible,
    desktop_and_mobile_no_overflow: !observation.desktop_overflow && !observation.mobile_overflow,
    numbered_screenshots_written: observation.screenshot_count === 2,
  });
}

export async function runMyBeeW80Ca00S7BudgetPlaywrightSmoke({ evidenceDir = DEFAULT_EVIDENCE_DIR } = {}) {
  const server = await createServer({ root: APP_ROOT, logLevel: "error", server: { host: "127.0.0.1", port: 0, strictPort: false } });
  let browser;
  try {
    await server.listen();
    const address = server.httpServer?.address();
    if (!address || typeof address === "string") throw new Error("Vite port is unavailable");
    const origin = `http://127.0.0.1:${address.port}`;
    await mkdir(evidenceDir, { recursive: true, mode: 0o700 });
    await chmod(evidenceDir, 0o700);
    browser = await chromium.launch({ headless: true });
    const requestPaths = [];
    const counters = { login: 0 };
    const desktop = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
    collect(desktop, requestPaths);
    await desktop.route("**/ae-api/**", route => handleRoute(route, counters));
    const page = await desktop.newPage();
    await login(page, origin, "EMP-BUDGET-OWNER");
    await page.getByRole("button", { name: "Project" }).click();
    await page.getByRole("link", { name: "Project 예산" }).click();
    await page.getByRole("heading", { name: "Project 예산" }).waitFor();
    await page.getByText("VO00G260001").waitFor();
    const desktopText = await page.locator("main").innerText();
    await page.getByRole("button", { name: "예산 변경 신청" }).click();
    await page.getByLabel("변경 유형").selectOption("TRANSFER");
    const transferSourceVisible = await page.getByLabel("감소 원천 예산").isVisible();
    const desktopOverflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
    await page.screenshot({ path: resolve(evidenceDir, "001-project-budget-desktop.png"), fullPage: true });

    const mobile = await browser.newContext({ viewport: { width: 390, height: 844 } });
    collect(mobile, requestPaths);
    await mobile.route("**/ae-api/**", route => handleRoute(route, counters));
    const mobilePage = await mobile.newPage();
    await login(mobilePage, origin, "EMP-BUDGET-MOBILE");
    await mobilePage.getByRole("button", { name: "메뉴 열기" }).click();
    await mobilePage.getByRole("button", { name: "Project" }).click();
    await mobilePage.getByRole("link", { name: "Project 예산" }).click();
    await mobilePage.getByRole("heading", { name: "Project 예산" }).waitFor();
    await mobilePage.getByText("VO00G260001").waitFor();
    const mobileOverflow = await mobilePage.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
    await mobilePage.screenshot({ path: resolve(evidenceDir, "002-project-budget-mobile.png"), fullPage: true });

    const observation = Object.freeze({
      login_count: counters.login,
      request_paths: requestPaths,
      project_code_visible: desktopText.includes("VO00D260001"),
      account_code_visible: desktopText.includes("8110"),
      authority_id_visible: desktopText.includes(BOOK_ID) || desktopText.includes(BUDGET_ID) || desktopText.includes(BINDING_ID),
      posting_policy_visible: desktopText.includes("Mother·Child 병행"),
      partitioned_views_visible: ["Mother 직접", "Child 배정", "통합"].every(value => desktopText.includes(value)),
      transfer_source_visible: transferSourceVisible,
      desktop_overflow: desktopOverflow,
      mobile_overflow: mobileOverflow,
      screenshot_count: 2,
    });
    const checks = budgetPlaywrightChecks(observation);
    const evidence = Object.freeze({ schema_version: W80_CA00S7_PLAYWRIGHT_SCHEMA, status: Object.values(checks).every(Boolean) ? "PASS" : "FAIL", runner: { tool: "Playwright", browser: "chromium", authenticated: true, client_mode: "protected-facade-boundary" }, observations: { request_count: requestPaths.length, screenshot_count: 2, evidence_dir: evidenceDir }, checks });
    await writeFile(resolve(evidenceDir, "playwright-evidence.json"), `${JSON.stringify(evidence, null, 2)}\n`, "utf8");
    await desktop.close();
    await mobile.close();
    return evidence;
  } finally {
    if (browser) await browser.close();
    await server.close();
  }
}

function collect(context, requests) {
  context.on("request", request => { const url = new URL(request.url()); if (url.pathname.startsWith("/ae-api/")) requests.push(`${url.pathname}${url.search}`); });
}
async function login(page, origin, employeeId) {
  await page.goto(`${origin}/modern.html`, { waitUntil: "networkidle", timeout: 30_000 });
  await page.getByLabel(/^사번\s*\*?$/).fill(employeeId);
  await page.getByLabel(/^비밀번호\s*\*?$/).fill("protected-smoke-password");
  await page.getByRole("button", { name: "로그인" }).click();
  await page.getByRole("heading", { name: "작업 공간" }).waitFor();
}
async function handleRoute(route, counters) {
  const request = route.request();
  const url = new URL(request.url());
  const path = url.pathname.slice("/ae-api".length);
  if (path.endsWith("/session") && request.method() === "GET") return json(route, 401, {});
  if (path.endsWith("/session/login") && request.method() === "POST") { counters.login += 1; return json(route, 200, activeSession(request.postDataJSON(), counters.login)); }
  if (path === "/api/v1/project-budgets/overview" && request.method() === "GET") return json(route, 200, overview());
  return json(route, 404, { error_code: "NOT_FOUND", detail: "Not found" });
}
function activeSession(input, sequence) {
  return { browser_session_schema_version: "oa_browser_session.v1", session_id: `session-w80-ca00s7-${sequence}`, status: "ACTIVE", issuer: "nex-oa", audience: "nex-ae-api", token_use: "user", tenant_ref: { type: "oa.tenant", id: input.tenant_id }, subject_ref: { type: "oa.user", id: `employee-budget-${sequence}` }, subject_display_name: "예산 담당자", scopes: Array.isArray(input.requested_scopes) ? input.requested_scopes : ["user:access"], roles: ["employee"], issued_at: "2026-12-11T00:00:00Z", expires_at: "2027-12-11T01:00:00Z", auth_time: "2026-12-11T00:00:00Z", metadata: { raw_token_included: false, service_token_included: false, password_included: false, browser_payload_owner_authoritative: false, claim_owner_authoritative: true } };
}
function overview() {
  return { schema_version: "ae_project_budget_overview.v1", fiscal_year: 2026, companies: [company()], selected_company: company(), budget_book: { budget_book_id: BOOK_ID, book_version: 2, mother_project_code: "VO00G260001", posting_policy: "MOTHER_AND_CHILD", state: "ACTIVE" }, execution: { lines: [{ budget_id: BUDGET_ID, budget_version: 1, binding_id: BINDING_ID, binding_version: 1, project_code: "VO00D260001", account_code: "8110", currency: "KRW", partition_kind: "CHILD_PROJECT", approved_amount: "1000000.0000", reserved_amount: "0.0000", committed_amount: "100000.0000", posted_amount: "50000.0000", available_amount: "850000.0000" }], views: { DIRECT: amounts("0.0000", "0.0000"), CHILDREN: amounts("1000000.0000", "850000.0000"), CONSOLIDATED: amounts("1000000.0000", "850000.0000") } }, owner_requests: [] };
}
function company() { return { company_id: COMPANY_ID, company_code: "VO00", name: "누리보이스", functional_currency: "KRW" }; }
function amounts(approved, available) { return { approved, reserved: "0.0000", committed: "0.0000", posted: "0.0000", available }; }
async function json(route, status, payload) { await route.fulfill({ status, contentType: "application/json", body: JSON.stringify(payload) }); }

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const evidence = await runMyBeeW80Ca00S7BudgetPlaywrightSmoke();
  process.stdout.write(`${JSON.stringify(evidence)}\n`);
  process.exitCode = evidence.status === "PASS" ? 0 : 1;
}
