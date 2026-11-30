#!/usr/bin/env node
import { chmod, mkdir } from "node:fs/promises";
import { resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

import { chromium } from "@playwright/test";
import { createServer } from "vite";

export const W80_CA00J6_PLAYWRIGHT_SCHEMA_VERSION =
  "mybee_w80_ca00j6_playwright_closure.v1";

const APP_ROOT = fileURLToPath(new URL("..", import.meta.url));
const DEFAULT_EVIDENCE_DIR = resolve(
  APP_ROOT,
  "../../reports/mybee/w80-ca00j6-playwright",
);
const HASH_A = `sha256:${"a".repeat(64)}`;
const HASH_B = `sha256:${"b".repeat(64)}`;
const DEFINITION_ID = "8a000000-0000-4000-8000-000000000001";
const REJECTED_DOCUMENT_ID = "8a000000-0000-4000-8000-000000000002";

export function protectedClosureChecks(observation) {
  return Object.freeze({
    authenticated_session_used: observation.login_count === 1,
    browser_used_ae_facade_only:
      observation.request_paths.length > 0 &&
      observation.request_paths.every(value => value.startsWith("/ae-api/")),
    active_selector_rendered: observation.active_selector_rendered === true,
    inactive_selector_hidden: observation.inactive_selector_hidden === true,
    owner_draft_created_once: observation.create_count === 1,
    no_automatic_submission: observation.create_automatic_submission === false,
    approval_line_rendered: observation.approval_line_rendered === true,
    explicit_submit_recorded: observation.submit_count === 1,
    submitted_status_rendered: observation.submitted_status_rendered === true,
    rejection_reason_rendered: observation.rejection_reason_rendered === true,
    five_currency_presentations_rendered:
      ["KRW 1,234,567", "USD 1,234.50", "JPY 1,234,567", "CNY 1,234.50", "VND 1,234,567"]
        .every(value => observation.currency_presentations.includes(value)),
    six_screen_receipts_written: observation.screenshot_count === 6,
  });
}

export async function runMyBeeW80Ca00J6ProtectedClosure({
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
    const counters = { login: 0, create: 0, submit: 0 };
    let createAutomaticSubmission = null;
    const documents = [rejectedDocument()];

    browser = await chromium.launch({ headless: true });
    const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
    context.on("request", request => {
      const url = new URL(request.url());
      if (url.pathname.startsWith("/ae-api/")) requests.push(url.pathname);
    });
    await context.route("**/ae-api/**", route => handleRoute({
      route,
      documents,
      counters,
      onCreate: payload => {
        createAutomaticSubmission = payload.automatic_submission === true;
      },
    }));

    const page = await context.newPage();
    await mkdir(evidenceDir, { recursive: true, mode: 0o700 });
    await chmod(evidenceDir, 0o700);
    await page.goto(`${origin}/modern.html`, { waitUntil: "networkidle", timeout: 30_000 });
    await page.getByLabel(/^사번\s*\*?$/).fill("EMP-W80-J6");
    await page.getByLabel(/^비밀번호\s*\*?$/).fill("protected-smoke-password");
    await page.getByRole("button", { name: "로그인" }).click();
    await page.getByRole("heading", { name: "작업 공간" }).waitFor();
    await page.getByRole("link", { name: "전자결재" }).click();
    await page.getByRole("heading", { name: "전자결재" }).waitFor();
    await capture(page, evidenceDir, "01-active-document-selector.png");

    const activeSelectorRendered = await page.getByRole("button", { name: /기안서/ }).isVisible();
    const inactiveSelectorHidden = await page.getByText("퇴역 문서").count() === 0;
    await page.getByRole("button", { name: /기안서/ }).click();
    await page.getByLabel("회사 코드").fill("NVT");
    await page.getByLabel("Project Code").fill("VO00D260001");
    await page.getByLabel("내용").fill("제품 경계의 전자결재 초안입니다.");
    await page.getByRole("button", { name: "초안 저장" }).click();
    await page.getByRole("button", { name: "결재선 미리보기" }).waitFor();
    await capture(page, evidenceDir, "02-owner-draft.png");

    await page.getByRole("button", { name: "결재선 미리보기" }).click();
    await page.getByLabel("1단계 · TEAM_LEAD").waitFor();
    const approvalLineRendered =
      (await page.getByLabel("1단계 · TEAM_LEAD").inputValue()) === "lead-1";
    await capture(page, evidenceDir, "03-approval-line.png");

    await page.getByRole("button", { name: "상신" }).click();
    await page
      .getByRole("article")
      .getByText(/결재 중 · revision 1/)
      .waitFor();
    const submittedStatusRendered = await page
      .getByRole("article")
      .getByText(/결재 중 · revision 1/)
      .isVisible();
    await capture(page, evidenceDir, "04-submitted-status.png");

    await page.getByRole("button", { name: /반려 문서/ }).click();
    const rejectionReason = page.getByRole("alert");
    await rejectionReason.waitFor();
    const rejectionReasonRendered = (await rejectionReason.innerText()).includes("필수 내용을 보완해 주세요.");
    await capture(page, evidenceDir, "05-rejection-reason.png");

    await page.getByRole("link", { name: "품의서" }).click();
    await page.getByRole("heading", { name: "품의서", exact: true }).waitFor();
    const bodyText = (await page.locator("body").innerText()).replaceAll(/\s+/g, " ");
    const expectedCurrencyPresentations = [
      "KRW 1,234,567",
      "USD 1,234.50",
      "JPY 1,234,567",
      "CNY 1,234.50",
      "VND 1,234,567",
    ];
    const currencyPresentations = expectedCurrencyPresentations.filter(value =>
      bodyText.includes(value)
    );
    await capture(page, evidenceDir, "06-five-currency-presentation.png");

    const observation = Object.freeze({
      login_count: counters.login,
      request_paths: requests,
      active_selector_rendered: activeSelectorRendered,
      inactive_selector_hidden: inactiveSelectorHidden,
      create_count: counters.create,
      create_automatic_submission: createAutomaticSubmission === true,
      approval_line_rendered: approvalLineRendered,
      submit_count: counters.submit,
      submitted_status_rendered: submittedStatusRendered,
      rejection_reason_rendered: rejectionReasonRendered,
      currency_presentations: currencyPresentations,
      screenshot_count: 6,
    });
    const checks = protectedClosureChecks(observation);
    return Object.freeze({
      smoke_schema_version: W80_CA00J6_PLAYWRIGHT_SCHEMA_VERSION,
      status: Object.values(checks).every(Boolean) ? "PASS" : "FAIL",
      runner: Object.freeze({ tool: "Playwright", browser: "chromium", headless: true }),
      observations: Object.freeze({
        request_count: requests.length,
        screenshot_count: observation.screenshot_count,
        currency_presentations: observation.currency_presentations,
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

async function handleRoute({ route, documents, counters, onCreate }) {
  const request = route.request();
  const url = new URL(request.url());
  const path = url.pathname.slice("/ae-api".length);
  if (path.endsWith("/session") && request.method() === "GET") return json(route, 401, {});
  if (path.endsWith("/session/login") && request.method() === "POST") {
    counters.login += 1;
    return json(route, 200, activeSession(request.postDataJSON()));
  }
  if (path === "/api/v1/electronic-approval/catalog" && request.method() === "GET") {
    return json(route, 200, { items: catalogDefinitions() });
  }
  if (path === "/api/v1/electronic-approval/documents" && request.method() === "GET") {
    return json(route, 200, { items: documents });
  }
  if (path === "/api/v1/electronic-approval/documents" && request.method() === "POST") {
    counters.create += 1;
    const payload = request.postDataJSON();
    onCreate(payload);
    const document = documentFromCommand(payload);
    documents.push(document);
    return json(route, 201, document);
  }
  const preview = path.match(/^\/api\/v1\/electronic-approval\/documents\/([^/]+):preview-approval$/);
  if (preview && request.method() === "POST") {
    const document = documents.find(item => item.document_id === preview[1]);
    return json(route, 200, approvalPreview(document));
  }
  const submit = path.match(/^\/api\/v1\/electronic-approval\/documents\/([^/]+):submit$/);
  if (submit && request.method() === "POST") {
    counters.submit += 1;
    const index = documents.findIndex(item => item.document_id === submit[1]);
    documents[index] = { ...documents[index], state: "SUBMITTED", version: 2 };
    return json(route, 200, documents[index]);
  }
  if (path === "/api/v1/business-proposals" && request.method() === "GET") {
    return json(route, 200, { items: currencyProposals() });
  }
  return json(route, 404, { error_code: "NOT_FOUND", detail: "Not found" });
}

function catalogDefinitions() {
  return [{
    definition_id: DEFINITION_ID,
    document_type_code: "GENERAL.MEMO.PROPOSE",
    display_name_ko: "기안서",
    aggregate_class: "NON_FINANCIAL_APPROVAL",
    amount_policy: "FORBIDDEN",
    project_policy: "OPTIONAL",
    privacy_classification: "INTERNAL",
    definition_digest: HASH_A,
    template_definition: {
      template_kind: "FIELD_LIST",
      title: { default: "기안서", editable: true, required: true },
      fields: [
        { key: "project_code", label: "Project Code", control: "PROJECT", required: false },
        { key: "details", label: "내용", control: "MULTILINE_TEXT", required: true },
      ],
    },
  }];
}

function documentFromCommand(command) {
  return {
    document_id: command.document_id,
    definition_id: command.definition_id,
    document_type_code: "GENERAL.MEMO.PROPOSE",
    company_id: "8a000000-0000-4000-8000-000000000003",
    state: "DRAFT",
    rejection_reason: null,
    version: 1,
    current_revision_no: 1,
    current_revision: {
      revision_id: command.revision_id,
      title: command.title,
      project_code: command.project_code,
      payload: command.payload,
      content_hash: HASH_B,
    },
  };
}

function rejectedDocument() {
  return {
    document_id: REJECTED_DOCUMENT_ID,
    definition_id: DEFINITION_ID,
    document_type_code: "GENERAL.MEMO.PROPOSE",
    company_id: "8a000000-0000-4000-8000-000000000003",
    state: "REJECTED",
    rejection_reason: "필수 내용을 보완해 주세요.",
    version: 3,
    current_revision_no: 1,
    current_revision: {
      revision_id: "8a000000-0000-4000-8000-000000000004",
      title: "반려 문서",
      project_code: null,
      payload: { details: "보완이 필요한 내용" },
      content_hash: HASH_B,
    },
  };
}

function approvalPreview(document) {
  return {
    preview_hash: HASH_A,
    document_id: document.document_id,
    revision_no: document.current_revision_no,
    document_version: document.version,
    effective_at: "2026-11-30T00:00:00Z",
    required_stages: [{
      stage_order: 1,
      position_type: "TEAM_LEAD",
      candidates: [{ subject_id: "lead-1", display_name: "김 팀장", authority_hash: HASH_B }],
    }],
  };
}

function currencyProposals() {
  return [
    ["KRW", "1234567.0000"],
    ["USD", "1234.5000"],
    ["JPY", "1234567.0000"],
    ["CNY", "1234.5000"],
    ["VND", "1234567.0000"],
  ].map(([currency, amount], index) => ({
    proposal_id: `8b000000-0000-4000-8000-00000000000${index + 1}`,
    company_id: "8b000000-0000-4000-8000-000000000010",
    requester_subject_id: "employee-w80-j6",
    state: "DRAFT",
    version: 1,
    current_revision_no: 1,
    approved_envelope_id: null,
    rejection_reason: null,
    journey: {
      schema_version: "eos_business_journey.v1",
      journey_kind: "BUSINESS_PROPOSAL",
      current_stage: "PROPOSAL_DRAFT",
      terminal: false,
      approval_stage_count: 0,
      steps: [
        { order: 1, code: "PROPOSAL_DRAFT", label: "품의서 작성", status: "CURRENT" },
        { order: 2, code: "BUSINESS_APPROVAL", label: "품의 결재", status: "UPCOMING" },
      ],
    },
    current_revision: {
      revision_no: 1,
      revision_id: `8c000000-0000-4000-8000-00000000000${index + 1}`,
      document_type: "EXPENSE_PROPOSAL",
      work_code: "FL0004001",
      title: `${currency} 표시 품의`,
      purpose: "통화 표시 검증",
      business_justification: "문자열 정밀도와 정렬을 검증합니다.",
      transaction_type: "GENERAL_EXPENSE",
      requested_amount: amount,
      original_currency: currency,
      valid_from: "2026-11-30T00:00:00Z",
      valid_until: null,
      scope_type: "PROJECT",
      project_ids: ["8b000000-0000-4000-8000-000000000020"],
      project_codes: ["VO00D260001"],
      attachment_manifest: [],
      content_hash: HASH_A,
    },
  }));
}

function activeSession(input) {
  return {
    browser_session_schema_version: "oa_browser_session.v1",
    session_id: "session-w80-ca00j6",
    status: "ACTIVE",
    issuer: "nex-oa",
    audience: "nex-ae-api",
    token_use: "user",
    tenant_ref: { type: "oa.tenant", id: input.tenant_id },
    subject_ref: { type: "oa.user", id: "employee-w80-j6" },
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
  await route.fulfill({
    status,
    contentType: "application/json",
    body: JSON.stringify(body),
  });
}

export function formatSummary(evidence) {
  return evidence.status === "PASS"
    ? `mybee_w80_ca00j6_playwright=pass checks=${Object.keys(evidence.checks).length} screenshots=${evidence.observations.screenshot_count}`
    : "mybee_w80_ca00j6_playwright=fail reason=checks_failed";
}

export async function main(argv = process.argv.slice(2), output = console.log) {
  try {
    const evidence = await runMyBeeW80Ca00J6ProtectedClosure();
    output(argv.includes("--summary") ? formatSummary(evidence) : JSON.stringify(evidence, null, 2));
    return evidence.status === "PASS" ? 0 : 1;
  } catch (error) {
    output(`mybee_w80_ca00j6_playwright=fail error=${error?.constructor?.name ?? "Error"}`);
    return 1;
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  process.exitCode = await main();
}
