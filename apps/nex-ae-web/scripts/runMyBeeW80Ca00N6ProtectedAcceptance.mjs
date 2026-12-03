#!/usr/bin/env node
import { mkdir, writeFile } from "node:fs/promises";
import { resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

import { chromium } from "@playwright/test";
import { createServer } from "vite";

import { createMockApprovalClient } from "../src/approvalClient.js";

export const W80_CA00N6_PLAYWRIGHT_SCHEMA =
  "mybee_w80_ca00n6_playwright_acceptance.v1";

const APP_ROOT = fileURLToPath(new URL("..", import.meta.url));
const DEFAULT_EVIDENCE_DIR = resolve(
  APP_ROOT,
  "../../reports/mybee/w80-ca00n6",
);
const FIXED_NOW = () => new Date("2026-12-03T09:00:00Z");
const GATE_ID = "42000000-0000-4000-8000-000000000001";

export async function runMyBeeW80Ca00N6ProtectedAcceptance({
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
    if (!address || typeof address === "string") {
      throw new Error("Vite port is unavailable");
    }
    const origin = `http://127.0.0.1:${address.port}`;
    const approvalClient = createMockApprovalClient({
      now: FIXED_NOW,
      deniedGateIds: [],
    });
    const correctionRequests = [];
    const observedRequests = [];
    const browserErrors = [];
    await mkdir(evidenceDir, { recursive: true });

    browser = await chromium.launch({ headless: true });
    const context = await browser.newContext({
      viewport: { width: 1440, height: 1000 },
    });
    context.on("request", request => {
      const url = new URL(request.url());
      if (url.pathname.startsWith("/ae-api")) {
        observedRequests.push(`${request.method()} ${url.pathname}`);
      }
    });
    await context.route("**/ae-api/**", async route => {
      const request = route.request();
      const url = new URL(request.url());
      const path = url.pathname.slice("/ae-api".length);
      if (path.endsWith("/session") && request.method() === "GET") {
        await json(route, 401, {});
        return;
      }
      if (path.endsWith("/session/login") && request.method() === "POST") {
        await json(route, 200, activeSession(request.postDataJSON()));
        return;
      }
      if (path === "/api/v1/approval-gates" && request.method() === "GET") {
        const inbox = await approvalClient.listApprovalGates({ limit: 50 });
        await json(route, 200, {
          ...inbox,
          gates: inbox.gates.map(gate => gate.gate_id === GATE_ID
            ? {
                ...gate,
                summary: JSON.stringify({
                  tool_id: "FINANCE.VOUCHER.APPROVE_AND_POST",
                  accounting_document_ref: "protected-internal-reference",
                }),
              }
            : gate),
        });
        return;
      }
      const match = path.match(/^\/api\/v1\/approval-gates\/([^/]+)(.*)$/);
      if (!match) {
        await json(route, 404, {});
        return;
      }
      const [, gateId, suffix] = match;
      if (suffix === "" && request.method() === "GET") {
        await json(route, 200, await approvalClient.getApprovalGate(gateId));
        return;
      }
      if (suffix === "/user-projection" && request.method() === "GET") {
        const projection = await approvalClient.getApprovalProjection(gateId);
        await json(route, 200, gateId === GATE_ID
          ? { ...projection, summary: "외주인건비 전표 승인 검토", accounting_document: accountingDocument() }
          : projection);
        return;
      }
      if (suffix === "/account-corrections" && request.method() === "POST") {
        const payload = request.postDataJSON();
        correctionRequests.push(payload);
        await json(
          route,
          201,
          await approvalClient.correctAccountingAccounts(gateId, payload),
        );
        return;
      }
      await json(route, 404, {});
    });

    const page = await context.newPage();
    page.on("console", message => {
      if (message.type() === "error") browserErrors.push(message.text());
    });
    page.on("pageerror", error => browserErrors.push(error.message));
    await page.goto(`${origin}/modern.html`, {
      waitUntil: "networkidle",
      timeout: 30_000,
    });
    await page.getByLabel(/^사번\s*\*?$/).fill("EMP-ACCOUNTING-01");
    await page.getByLabel(/^비밀번호\s*\*?$/).fill("protected-smoke-password");
    await page.getByRole("button", { name: "로그인" }).click();
    try {
      await page.getByRole("heading", { name: "작업 공간" }).waitFor();
    } catch (error) {
      const bodyText = await page.locator("body").innerText();
      throw new Error(
        `Workspace login did not complete. requests=${JSON.stringify(observedRequests)} ` +
        `browser_errors=${JSON.stringify(browserErrors)} body=${JSON.stringify(bodyText)}`,
        { cause: error },
      );
    }
    await page.getByRole("button", { name: "전자결재" }).click();
    await page.getByRole("link", { name: "승인함" }).click();
    await page.getByRole("heading", { name: "승인함" }).waitFor();
    try {
      await page.getByRole("heading", { name: "보호된 WRITE 승인" }).waitFor();
    } catch (error) {
      const bodyText = await page.locator("body").innerText();
      throw new Error(
        `Approval detail did not render. requests=${JSON.stringify(observedRequests)} ` +
        `browser_errors=${JSON.stringify(browserErrors)} body=${JSON.stringify(bodyText)}`,
        { cause: error },
      );
    }

    const tableText = await page.getByRole("table").innerText();
    const pageText = await page.locator("main").innerText();
    const desktopOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth + 1,
    );
    await page.screenshot({
      path: resolve(evidenceDir, "01-canonical-voucher-review-desktop.png"),
      fullPage: true,
    });

    await page.getByLabel("1번 계정과목 코드").fill("520200");
    await page.getByLabel(/교정 및 반려 사유/).fill(
      "K-IFRS 외주용역비 계정으로 교정합니다.",
    );
    await page.getByRole("button", { name: "계정과목 교정" }).click();
    await page.getByRole("button", { name: "교정 후 반려" }).click();
    await page.getByText("계정과목 교정이 기록되었습니다").waitFor();
    await page.screenshot({
      path: resolve(evidenceDir, "02-account-correction-result-desktop.png"),
      fullPage: true,
    });

    await page.setViewportSize({ width: 390, height: 844 });
    await page.getByText("계정과목 교정이 기록되었습니다").scrollIntoViewIfNeeded();
    const mobileOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth + 1,
    );
    await page.screenshot({
      path: resolve(evidenceDir, "03-account-correction-result-mobile.png"),
      fullPage: true,
    });

    const correction = correctionRequests[0] ?? {};
    const serializedRequest = JSON.stringify(correction);
    const checks = {
      authenticated_approval_inbox_rendered: true,
      canonical_voucher_line_order_visible:
        tableText.indexOf("외주인건비") < tableText.indexOf("미지급금"),
      korean_recognition_date_visible: pageText.includes("2026/12/03"),
      currency_displayed_once: (pageText.match(/KRW/g) ?? []).length === 1,
      mandatory_debit_credit_totals_visible:
        tableText.includes("차변 합계") && tableText.includes("대변 합계"),
      raw_json_absent:
        !pageText.includes("raw_payload") &&
        !pageText.includes("accounting_document_ref") &&
        !pageText.includes("FINANCE.VOUCHER.APPROVE_AND_POST"),
      account_only_correction_submitted:
        correction.account_replacements?.length === 1 &&
        correction.account_replacements[0].line_no === 1 &&
        correction.account_replacements[0].account_code === "520200",
      amount_mutation_absent:
        !serializedRequest.includes("debit") &&
        !serializedRequest.includes("credit") &&
        !serializedRequest.includes("amount"),
      rejection_reason_required_and_submitted:
        correction.decision_comment === "K-IFRS 외주용역비 계정으로 교정합니다.",
      desktop_has_no_horizontal_overflow: !desktopOverflow,
      mobile_has_no_horizontal_overflow: !mobileOverflow,
      screenshots_captured: true,
    };
    const evidence = {
      schema_version: W80_CA00N6_PLAYWRIGHT_SCHEMA,
      status: Object.values(checks).every(Boolean) ? "PASS" : "FAIL",
      runner: {
        tool: "Playwright",
        browser: "chromium",
        headless: true,
        authenticated: true,
        client_mode: "protected-mock-boundary",
      },
      observations: {
        correction_request_count: correctionRequests.length,
        screenshot_count: 3,
        evidence_dir: evidenceDir,
      },
      checks,
    };
    await writeFile(
      resolve(evidenceDir, "playwright-evidence.json"),
      `${JSON.stringify(evidence, null, 2)}\n`,
      "utf8",
    );
    return evidence;
  } finally {
    if (browser) await browser.close();
    await server.close();
  }
}

function accountingDocument() {
  return {
    schema_version: "ae_accounting_document_projection.v1",
    status: "AVAILABLE",
    diagnostic_code: null,
    header: {
      project_code: "VO00D260001",
      company_id: "company-ca00n",
      approved_document_ref: "eos.approved-document-envelope:ca00n",
      recognition_date: "2026-12-03",
      currency: "KRW",
      requester_subject_id: "employee-1001",
    },
    lines: [
      { line_no: 1, account_code: "520100", account_name: "외주인건비", description: "외주 인건비", debit: "125000.0000", credit: "0.0000", currency: "KRW" },
      { line_no: 2, account_code: "210200", account_name: "미지급금", description: null, debit: "0.0000", credit: "125000.0000", currency: "KRW" },
    ],
    totals: { debit: "125000.0000", credit: "125000.0000", difference: "0.0000", balanced: true },
    lineage: {
      candidate_id: "84000000-0000-4000-8000-000000000053",
      candidate_revision: 3,
      candidate_hash: `sha256:${"b".repeat(64)}`,
      approval_case_id: "84000000-0000-4000-8000-000000000054",
    },
  };
}

function activeSession(input) {
  return {
    browser_session_schema_version: "oa_browser_session.v1",
    session_id: "session-ca00n6",
    status: "ACTIVE",
    issuer: "nex-oa",
    audience: "nex-ae-api",
    token_use: "user",
    tenant_ref: { type: "oa.tenant", id: input.tenant_id ?? "VO00" },
    subject_ref: { type: "oa.user", id: "accounting-approver" },
    scopes: input.requested_scopes ?? ["workspace:use", "finance:journal:approve"],
    roles: ["accounting_approver"],
    issued_at: "2026-12-03T00:00:00Z",
    expires_at: "2026-12-03T01:00:00Z",
    auth_time: "2026-12-03T00:00:00Z",
    metadata: {
      raw_token_included: false,
      service_token_included: false,
      password_included: false,
      browser_payload_owner_authoritative: false,
      claim_owner_authoritative: true,
    },
  };
}

async function json(route, status, body) {
  await route.fulfill({
    status,
    contentType: "application/json",
    body: JSON.stringify(body),
  });
}

export function formatSummary(evidence) {
  return evidence.status === "PASS"
    ? `mybee_w80_ca00n6_playwright=pass screenshots=${evidence.observations.screenshot_count} checks=${Object.keys(evidence.checks).length}`
    : "mybee_w80_ca00n6_playwright=fail reason=checks_failed";
}

export async function main(argv = process.argv.slice(2), output = console.log) {
  try {
    const evidence = await runMyBeeW80Ca00N6ProtectedAcceptance();
    output(argv.includes("--summary")
      ? formatSummary(evidence)
      : JSON.stringify(evidence, null, 2));
    return evidence.status === "PASS" ? 0 : 1;
  } catch (error) {
    output(`mybee_w80_ca00n6_playwright=fail error=${error?.constructor?.name ?? "Error"}`);
    return 1;
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  process.exitCode = await main();
}
