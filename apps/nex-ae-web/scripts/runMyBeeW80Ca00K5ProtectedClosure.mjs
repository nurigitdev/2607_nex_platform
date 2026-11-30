#!/usr/bin/env node
import { chmod, mkdir } from "node:fs/promises";
import { resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

import { chromium } from "@playwright/test";
import { createServer } from "vite";

export const W80_CA00K5_PLAYWRIGHT_SCHEMA_VERSION =
  "mybee_w80_ca00k5_playwright_closure.v1";

const APP_ROOT = fileURLToPath(new URL("..", import.meta.url));
const DEFAULT_EVIDENCE_DIR = resolve(
  APP_ROOT,
  "../../reports/mybee/w80-ca00k5-playwright",
);
const PROJECT_ID = "d1d9c8c9-4d39-44f1-bfca-e6d8982b923c";

export function protectedClosureChecks(observation) {
  return Object.freeze({
    authenticated_sessions_used: observation.login_count === 2,
    browser_used_ae_facade_only:
      observation.request_paths.length > 0 &&
      observation.request_paths.every(path => path.startsWith("/ae-api/")),
    owner_project_facade_used:
      observation.request_paths.filter(path => path === "/ae-api/api/v1/projects").length >= 2,
    project_code_is_primary: observation.project_code_rendered === true,
    project_uuid_is_opaque: observation.project_uuid_rendered === false,
    electronic_approval_children_grouped: observation.electronic_approval_children === 3,
    operations_hidden_for_employee: observation.operations_visible === false,
    direct_links_remain_compatible: observation.direct_link_compatible === true,
    compact_drawer_rendered: observation.compact_drawer_rendered === true,
    drawer_escape_restores_focus: observation.drawer_escape_restores_focus === true,
    route_navigation_closes_drawer: observation.route_navigation_closes_drawer === true,
    five_screen_receipts_written: observation.screenshot_count === 5,
  });
}

export async function runMyBeeW80Ca00K5ProtectedClosure({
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

    const desktop = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
    collectRequests(desktop, requests);
    await desktop.route("**/ae-api/**", route => handleRoute(route, counters));
    const desktopPage = await desktop.newPage();
    await login(desktopPage, origin, "EMP-W80-K5-DESKTOP");
    await desktopPage.getByRole("button", { name: "Project" }).click();
    await desktopPage.getByRole("link", { name: "내 Project" }).click();
    await desktopPage.getByRole("heading", { name: "내 Project" }).waitFor();
    await desktopPage.getByText("VO00D260001").waitFor();
    await capture(desktopPage, evidenceDir, "01-desktop-my-projects.png");
    const desktopBody = await desktopPage.locator("body").innerText();

    await desktopPage.getByRole("button", { name: "전자결재" }).click();
    const electronicApprovalChildren = await Promise.all([
      desktopPage.getByRole("link", { name: "품의서" }).isVisible(),
      desktopPage.getByRole("link", { name: "전자결재" }).isVisible(),
      desktopPage.getByRole("link", { name: "승인함" }).isVisible(),
    ]).then(values => values.filter(Boolean).length);
    await capture(desktopPage, evidenceDir, "02-desktop-electronic-approval-group.png");
    const operationsVisible = await desktopPage.getByText("운영/진단", { exact: true }).count() > 0;
    await desktopPage.getByRole("link", { name: "품의서" }).click();
    await desktopPage.getByRole("heading", { name: "품의서", exact: true }).waitFor();
    const directLinkCompatible = desktopPage.url().endsWith("/proposals");
    await capture(desktopPage, evidenceDir, "03-desktop-direct-link.png");

    const compact = await browser.newContext({ viewport: { width: 390, height: 844 } });
    collectRequests(compact, requests);
    await compact.route("**/ae-api/**", route => handleRoute(route, counters));
    const compactPage = await compact.newPage();
    await login(compactPage, origin, "EMP-W80-K5-MOBILE");
    const menuButton = compactPage.getByRole("button", { name: "메뉴 열기" });
    await menuButton.click();
    await compactPage.getByRole("dialog", { name: "NeX AE 메뉴" }).waitFor();
    const compactDrawerRendered = await compactPage
      .getByRole("navigation", { name: "주요 탐색" })
      .isVisible();
    await compactPage.getByRole("button", { name: "Project" }).click();
    await capture(compactPage, evidenceDir, "04-mobile-project-drawer.png");
    await compactPage.keyboard.press("Escape");
    await menuButton.waitFor();
    const drawerEscapeRestoresFocus = await menuButton.evaluate(
      element => element === document.activeElement,
    );

    await menuButton.click();
    await compactPage.getByRole("link", { name: "내 Project" }).click();
    await compactPage.getByRole("heading", { name: "내 Project" }).waitFor();
    await compactPage.getByText("VO00D260001").waitFor();
    const routeNavigationClosesDrawer = await compactPage
      .getByRole("dialog", { name: "NeX AE 메뉴" })
      .count() === 0;
    await capture(compactPage, evidenceDir, "05-mobile-my-projects.png");

    const observation = Object.freeze({
      login_count: counters.login,
      request_paths: requests,
      project_code_rendered: desktopBody.includes("VO00D260001"),
      project_uuid_rendered: desktopBody.includes(PROJECT_ID),
      electronic_approval_children: electronicApprovalChildren,
      operations_visible: operationsVisible,
      direct_link_compatible: directLinkCompatible,
      compact_drawer_rendered: compactDrawerRendered,
      drawer_escape_restores_focus: drawerEscapeRestoresFocus,
      route_navigation_closes_drawer: routeNavigationClosesDrawer,
      screenshot_count: 5,
    });
    const checks = protectedClosureChecks(observation);
    await desktop.close();
    await compact.close();
    return Object.freeze({
      smoke_schema_version: W80_CA00K5_PLAYWRIGHT_SCHEMA_VERSION,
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
    const url = new URL(request.url());
    if (url.pathname.startsWith("/ae-api/")) requests.push(url.pathname);
  });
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
  if (path.endsWith("/session/login") && request.method() === "POST") {
    counters.login += 1;
    return json(route, 200, activeSession(request.postDataJSON(), counters.login));
  }
  if (path === "/api/v1/projects" && request.method() === "GET") {
    return json(route, 200, {
      schema_version: "ae_owner_project_list.v1",
      items: [ownerProject()],
      limit: 100,
      offset: 0,
    });
  }
  if (path === "/api/v1/business-proposals" && request.method() === "GET") {
    return json(route, 200, { items: [] });
  }
  return json(route, 404, { error_code: "NOT_FOUND", detail: "Not found" });
}

function ownerProject() {
  return {
    project_id: PROJECT_ID,
    project_code: "VO00D260001",
    name: "차세대 제품 개발",
    purpose_type: "D",
    status: "ACTIVE",
    start_date: "2026-11-01",
    end_date: null,
    currency: "KRW",
    membership_role: "MANAGER",
  };
}

function activeSession(input, sequence) {
  return {
    browser_session_schema_version: "oa_browser_session.v1",
    session_id: `session-w80-ca00k5-${sequence}`,
    status: "ACTIVE",
    issuer: "nex-oa",
    audience: "nex-ae-api",
    token_use: "user",
    tenant_ref: { type: "oa.tenant", id: input.tenant_id },
    subject_ref: { type: "oa.user", id: `employee-w80-k5-${sequence}` },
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
    ? `mybee_w80_ca00k5_playwright=pass checks=${Object.keys(evidence.checks).length} screenshots=${evidence.observations.screenshot_count}`
    : "mybee_w80_ca00k5_playwright=fail reason=checks_failed";
}

export async function main(argv = process.argv.slice(2), output = console.log) {
  try {
    const evidence = await runMyBeeW80Ca00K5ProtectedClosure();
    output(argv.includes("--summary") ? formatSummary(evidence) : JSON.stringify(evidence, null, 2));
    return evidence.status === "PASS" ? 0 : 1;
  } catch (error) {
    output(`mybee_w80_ca00k5_playwright=fail error=${error?.constructor?.name ?? "Error"}`);
    return 1;
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  process.exitCode = await main();
}
