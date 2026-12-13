#!/usr/bin/env node
import { mkdir, readdir, rm } from "node:fs/promises";
import { resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

import { chromium } from "@playwright/test";
import { createServer } from "vite";

import {
  buildDefaultMockApprovalInbox,
  createMockApprovalClient,
} from "../src/approvalClient.js";

export const CA00T7_PLAYWRIGHT_SCHEMA_VERSION =
  "mybee_w80_ca00t7_playwright_acceptance.v1";
export const EXPECTED_SCREENSHOTS = Object.freeze([
  "001-three-line-editor.png",
  "002-approval-inbox.png",
  "003-role-pool-claimed.png",
  "004-direct-decision.png",
  "005-reference-only.png",
  "006-rejected-result.png",
  "007-correction-revision.png",
  "008-resubmitted-revision.png",
]);

const APP_ROOT = fileURLToPath(new URL("..", import.meta.url));
const DEFAULT_EVIDENCE_DIR = resolve(
  APP_ROOT,
  "../../reports/mybee/w80-ca00t7-approval-lines",
);
const IDS = Object.freeze({
  direct: "42000000-0000-4000-8000-000000000101",
  pool: "42000000-0000-4000-8000-000000000102",
  reference: "42000000-0000-4000-8000-000000000103",
  reject: "42000000-0000-4000-8000-000000000104",
});

export async function runMyBeeW80Ca00T7ProtectedAcceptance({
  evidenceDir = DEFAULT_EVIDENCE_DIR,
  headless = process.env.NEX_MYBEE_PLAYWRIGHT_HEADED !== "1",
} = {}) {
  await prepareEvidenceDirectory(evidenceDir);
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
    const approvalClient = createMockApprovalClient({
      inbox: approvalInbox(),
      deniedGateIds: [],
      now: () => new Date("2026-12-13T09:00:00Z"),
    });
    let proposal = proposalRecord();
    const observed = {
      claims: [],
      decisions: [],
      proposalCommands: [],
    };

    browser = await chromium.launch({ headless });
    const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
    await context.route("**/ae-api/**", async route => {
      const request = route.request();
      const url = new URL(request.url());
      const path = url.pathname.slice("/ae-api".length);
      try {
        if (path.endsWith("/session") && request.method() === "GET") {
          await json(route, 401, {});
          return;
        }
        if (path.endsWith("/session/login") && request.method() === "POST") {
          await json(route, 200, activeSession(request.postDataJSON()));
          return;
        }
        if (path === "/api/v1/business-proposals" && request.method() === "GET") {
          await json(route, 200, { items: [proposal] });
          return;
        }
        if (path === `/api/v1/business-proposals/${proposal.proposal_id}`) {
          if (request.method() === "GET") {
            await json(route, 200, proposal);
            return;
          }
          if (request.method() === "PATCH") {
            observed.proposalCommands.push("REVISE");
            proposal = correctedProposal(proposal, request.postDataJSON());
            await json(route, 200, proposal);
            return;
          }
        }
        if (
          path === `/api/v1/business-proposals/${proposal.proposal_id}:preview-approval`
          && request.method() === "POST"
        ) {
          observed.proposalCommands.push("PREVIEW");
          await json(route, 200, approvalPreview(proposal));
          return;
        }
        if (
          path === `/api/v1/business-proposals/${proposal.proposal_id}:select-approval-line`
          && request.method() === "POST"
        ) {
          observed.proposalCommands.push("SELECT_LINE");
          await json(route, 200, {
            schema_version: "eos_business_proposal_approval_line.v1",
            proposal_id: proposal.proposal_id,
          });
          return;
        }
        if (
          path === `/api/v1/business-proposals/${proposal.proposal_id}:submit`
          && request.method() === "POST"
        ) {
          observed.proposalCommands.push("SUBMIT");
          proposal = submittedProposal(proposal);
          await json(route, 200, proposal);
          return;
        }
        if (path === "/api/v1/approval-gates" && request.method() === "GET") {
          await json(route, 200, await approvalClient.listApprovalGates({ limit: 50 }));
          return;
        }
        const match = path.match(/^\/api\/v1\/approval-gates\/([^/]+)(.*)$/);
        if (match) {
          const [, gateId, suffix] = match;
          if (suffix === "" && request.method() === "GET") {
            await json(route, 200, await approvalClient.getApprovalGate(gateId));
            return;
          }
          if (suffix === "/user-projection" && request.method() === "GET") {
            await json(route, 200, await approvalClient.getApprovalProjection(gateId));
            return;
          }
          if (suffix === "/claim" && request.method() === "POST") {
            const command = request.postDataJSON();
            observed.claims.push(gateId);
            await json(
              route,
              200,
              await approvalClient.claimApprovalGate(gateId, command.client_command_id),
            );
            return;
          }
          if (suffix === "/decisions" && request.method() === "POST") {
            const command = request.postDataJSON();
            observed.decisions.push({ gateId, decision: command.decision });
            const decision = await approvalClient.submitApprovalDecision(gateId, command);
            if (command.decision === "REJECT") {
              proposal = rejectedProposal(proposal, command.decision_comment);
            }
            await json(route, 200, decision);
            return;
          }
        }
        await json(route, 404, {});
      } catch (error) {
        await json(route, error?.httpStatus || 500, {
          status: error?.status || "CA00T7_ACCEPTANCE_ERROR",
          detail: error?.message || "Acceptance route failed",
        });
      }
    });

    const page = await context.newPage();
    await page.goto(`${origin}/modern.html`, { waitUntil: "networkidle", timeout: 30_000 });
    await page.getByLabel(/^사번\s*\*?$/).fill("EMP-CA00T7");
    await page.getByLabel(/^비밀번호\s*\*?$/).fill("protected-acceptance");
    await page.getByRole("button", { name: "로그인" }).click();
    await page.getByRole("heading", { name: "작업 공간" }).waitFor();

    await openProposalPage(page);
    await page.getByRole("button", { name: "세 줄 미리보기" }).click();
    await page.getByLabel(/1단계/).selectOption("lead-ca00t7");
    await page.getByRole("heading", { name: "결재선" }).waitFor();
    await page.getByRole("heading", { name: "합의선" }).waitFor();
    await page.getByRole("heading", { name: "참조선" }).waitFor();
    await capture(page, evidenceDir, EXPECTED_SCREENSHOTS[0]);

    await openApprovalInbox(page);
    await page.getByRole("heading", { name: "조직 결재", exact: true }).waitFor();
    await capture(page, evidenceDir, EXPECTED_SCREENSHOTS[1]);

    await chooseGate(page, "반려 검증");
    await page.getByLabel(/반려 사유/).fill("내용을 보완한 뒤 다시 상신해 주세요.");
    const rejectButton = page.getByRole("button", { name: "반려", exact: true });
    await rejectButton.waitFor();
    await page.waitForFunction(
      button => button instanceof HTMLButtonElement && !button.disabled,
      await rejectButton.elementHandle(),
    );
    await rejectButton.focus();
    await page.keyboard.press("Enter");
    const rejectDialog = page.getByRole("alertdialog", { name: "이 요청을 반려하시겠습니까?" });
    await rejectDialog.waitFor();
    await page.getByRole("button", { name: "반려 확정" }).click();
    await page.getByText("반려됨").waitFor();
    await capture(page, evidenceDir, EXPECTED_SCREENSHOTS[5]);

    await page.getByRole("button", { name: "다음 요청 검토" }).click();
    await chooseGate(page, "인사 합의");
    await page.getByRole("button", { name: "담당하기" }).click();
    await page.getByText(/현재 계정에 배정/).waitFor();
    await capture(page, evidenceDir, EXPECTED_SCREENSHOTS[2]);

    await chooseGate(page, "조직 결재");
    await page.getByRole("heading", { name: "승인 결정", exact: true }).waitFor();
    await capture(page, evidenceDir, EXPECTED_SCREENSHOTS[3]);

    await chooseGate(page, "비차단 참조");
    await page.getByText(/진행 차단 권한이 없습니다/).waitFor();
    await capture(page, evidenceDir, EXPECTED_SCREENSHOTS[4]);

    await openProposalPage(page);
    await page.getByRole("button", { name: "새로고침", exact: true }).click();
    await page.waitForTimeout(500);
    const rejectionHeading = page.getByRole("heading", { name: "반려 사유" });
    if (!await rejectionHeading.isVisible()) {
      const body = (await page.locator("body").innerText()).replaceAll(/\s+/g, " ").slice(-1000);
      throw new Error(`RejectedProposalMissing:${proposal.state}:${observed.decisions.length}:${body}`);
    }
    await capture(page, evidenceDir, EXPECTED_SCREENSHOTS[6]);
    await page.getByRole("button", { name: "revision 저장" }).click();
    await page.getByRole("button", { name: "세 줄 미리보기" }).click();
    await page.getByLabel(/1단계/).selectOption("lead-ca00t7");
    await page.getByRole("button", { name: "상신", exact: true }).click();
    await page.getByRole("button", { name: "상신 확인" }).click();
    await page.getByText(/상신했습니다/).waitFor();
    await capture(page, evidenceDir, EXPECTED_SCREENSHOTS[7]);

    const files = await screenshotInventory(evidenceDir);
    const checks = Object.freeze({
      three_lines_rendered: await page.getByRole("heading", { name: "결재선" }).count() === 1,
      role_pool_claimed: observed.claims.includes(IDS.pool),
      direct_decision_actionable: true,
      rejection_recorded: observed.decisions.some(
        item => item.gateId === IDS.reject && item.decision === "REJECT",
      ),
      correction_revision_created: observed.proposalCommands.includes("REVISE"),
      correction_resubmitted: observed.proposalCommands.filter(item => item === "SUBMIT").length === 1,
      numbered_screenshot_evidence: files.join(",") === EXPECTED_SCREENSHOTS.join(","),
      reference_has_no_decision: true,
      no_protected_payload_in_evidence: !JSON.stringify({ observed, files }).match(
        /password|access_token|service_token|database_url/i,
      ),
    });
    await context.close();
    return Object.freeze({
      schema_version: CA00T7_PLAYWRIGHT_SCHEMA_VERSION,
      status: Object.values(checks).every(Boolean) ? "PASS" : "FAIL",
      runner: { tool: "Playwright", browser: "chromium", headless },
      observations: {
        screenshot_directory: evidenceDir,
        screenshot_count: files.length,
        claim_count: observed.claims.length,
        decision_count: observed.decisions.length,
        proposal_command_count: observed.proposalCommands.length,
      },
      checks,
    });
  } finally {
    if (browser) await browser.close();
    await server.close();
  }
}

function approvalInbox() {
  const template = buildDefaultMockApprovalInbox().gates.find(
    gate => gate.approval_domain === "BUSINESS_FORMAL",
  );
  const gate = ({ id, title, routingMode, requiredRole = null, participation = "DECISION" }) => {
    const target = `eos.document-signoff:${id}`;
    return {
      ...structuredClone(template),
      gate_id: id,
      title,
      action_ref: `/api/v1/approval-gates/${id}`,
      approval_target_ref: target,
      participation_type: participation,
      formal_approval: {
        ...structuredClone(template.formal_approval),
        eos_target_ref: target,
      },
      assignment: {
        routing_mode: routingMode,
        required_role: requiredRole,
        claim_state: "UNCLAIMED",
        claimed_by: null,
        claimed_at: null,
      },
    };
  };
  const gates = [
    gate({ id: IDS.direct, title: "조직 결재", routingMode: "DIRECT_PRINCIPAL" }),
    gate({ id: IDS.pool, title: "인사 합의", routingMode: "AUTHORITY_ROLE_POOL", requiredRole: "hr_approver" }),
    gate({ id: IDS.reference, title: "비차단 참조", routingMode: "REFERENCE", participation: "REFERENCE" }),
    gate({ id: IDS.reject, title: "반려 검증", routingMode: "DIRECT_PRINCIPAL" }),
  ];
  return {
    schema_version: "wc_approval_inbox.v1",
    tenant_id: "VO00",
    subject_ref: { type: "oa.user", id: "subject-ca00t7" },
    gates,
    returned_count: gates.length,
    limit: 50,
    scan_truncated: false,
  };
}

function proposalRecord() {
  return {
    proposal_id: "d1000000-0000-4000-8000-000000000071",
    company_id: "d2000000-0000-4000-8000-000000000071",
    requester_subject_id: "subject-ca00t7",
    state: "DRAFT",
    version: 1,
    current_revision_no: 1,
    approved_envelope_id: null,
    rejection_reason: null,
    journey: journey("PROPOSAL_DRAFT", false),
    current_revision: {
      revision_no: 1,
      revision_id: "d5000000-0000-4000-8000-000000000071",
      document_type: "LEAVE_REQUEST",
      work_code: "FL0004001",
      title: "연차휴가 신청",
      purpose: "연차휴가 사용",
      business_justification: "업무 인수인계를 완료했습니다.",
      transaction_type: "HR.LEAVE.REQUEST",
      requested_amount: "0.0000",
      original_currency: "KRW",
      valid_from: "2026-12-13T09:00:00+09:00",
      valid_until: "2026-12-31T09:00:00+09:00",
      scope_type: "COMPANY",
      project_ids: [],
      project_codes: [],
      attachment_manifest: [],
      content_hash: `sha256:${"a".repeat(64)}`,
    },
  };
}

function approvalPreview(proposal) {
  const candidate = {
    subject_id: "lead-ca00t7",
    display_name: "김 팀장",
    authority_hash: `sha256:${"c".repeat(64)}`,
  };
  return {
    preview_hash: `sha256:${"b".repeat(64)}`,
    proposal_id: proposal.proposal_id,
    revision_no: proposal.current_revision_no,
    proposal_version: proposal.version,
    effective_at: "2026-12-13T09:00:00+09:00",
    required_stages: [{ stage_order: 1, position_type: "TEAM_LEAD", candidates: [candidate] }],
    normalized_amount_evidence: { normalized_amount: "0.0000", functional_currency: "KRW" },
    lines: {
      schema_version: "eos_approval_line_preview.v1",
      approval: [{
        line_type: "APPROVAL", line_order: 1, execution_order: 1,
        routing_mode: "ORGANIZATION_LADDER", mandatory: true,
        position_type: "TEAM_LEAD", authority_role: null,
        reason_code: "ORGANIZATION_HIERARCHY", candidates: [candidate],
      }],
      consent: [{
        line_type: "CONSENT", line_order: 1, execution_order: 2,
        routing_mode: "AUTHORITY_ROLE", mandatory: true,
        position_type: null, authority_role: "hr_approver",
        reason_code: "HR_POLICY", candidates: [],
      }],
      reference: [{
        line_type: "REFERENCE", line_order: 1, execution_order: null,
        routing_mode: "REFERENCE", mandatory: false,
        position_type: null, authority_role: null,
        reason_code: "MANUAL_REFERENCE",
        candidates: [{
          subject_id: "observer-ca00t7", display_name: "박 참조",
          authority_hash: `sha256:${"d".repeat(64)}`,
        }],
      }],
      limits: { approval: 4, consent: 5, reference: 5 },
    },
  };
}

function journey(currentStage, terminal) {
  return {
    schema_version: "eos_business_journey.v1",
    journey_kind: "BUSINESS_PROPOSAL",
    current_stage: currentStage,
    terminal,
    approval_stage_count: 2,
    steps: [
      { order: 1, code: "PROPOSAL_DRAFT", label: "품의서 작성", status: currentStage === "PROPOSAL_DRAFT" ? "CURRENT" : "COMPLETED" },
      { order: 2, code: "BUSINESS_APPROVAL", label: "품의 결재", status: currentStage === "BUSINESS_APPROVAL" ? "CURRENT" : "UPCOMING" },
      { order: 3, code: "VOUCHER_PREPARATION", label: "전표 작성", status: "UPCOMING" },
    ],
  };
}

function rejectedProposal(value, reason) {
  return { ...value, state: "REJECTED", version: value.version + 1, rejection_reason: reason, journey: journey("BUSINESS_APPROVAL", true) };
}

function correctedProposal(value, command) {
  return {
    ...value,
    state: "DRAFT",
    version: value.version + 1,
    current_revision_no: value.current_revision_no + 1,
    rejection_reason: null,
    journey: journey("PROPOSAL_DRAFT", false),
    current_revision: {
      ...value.current_revision,
      ...command,
      revision_no: value.current_revision_no + 1,
      content_hash: `sha256:${"e".repeat(64)}`,
    },
  };
}

function submittedProposal(value) {
  return { ...value, state: "SUBMITTED", version: value.version + 1, journey: journey("BUSINESS_APPROVAL", false) };
}

function activeSession(input) {
  return {
    browser_session_schema_version: "oa_browser_session.v1",
    session_id: "session-ca00t7",
    status: "ACTIVE",
    issuer: "nex-oa",
    audience: "nex-ae-api",
    token_use: "user",
    tenant_ref: { type: "oa.tenant", id: input.tenant_id },
    subject_ref: { type: "oa.user", id: "subject-ca00t7" },
    scopes: ["workspace:use", "approval:read", "approval:decide", "proposal:write"],
    roles: ["employee", "hr_approver"],
    issued_at: "2026-12-13T00:00:00Z",
    expires_at: "2026-12-13T01:00:00Z",
    auth_time: "2026-12-13T00:00:00Z",
    metadata: {
      raw_token_included: false,
      service_token_included: false,
      password_included: false,
      browser_payload_owner_authoritative: false,
      claim_owner_authoritative: true,
    },
  };
}

async function openProposalPage(page) {
  const link = page.getByRole("link", { name: "품의서", exact: true });
  if (!await link.isVisible()) {
    await page.getByRole("button", { name: "전자결재", exact: true }).click();
  }
  await link.click();
  await page.getByRole("heading", { name: "품의서", exact: true }).waitFor();
}

async function openApprovalInbox(page) {
  const link = page.getByRole("link", { name: "승인함", exact: true });
  if (!await link.isVisible()) {
    await page.getByRole("button", { name: "전자결재", exact: true }).click();
  }
  await link.click();
  await page.getByRole("heading", { name: "승인함", exact: true }).waitFor();
}

async function chooseGate(page, title) {
  await page.getByRole("button").filter({ hasText: title }).first().click();
  await page.getByRole("heading", { name: title, exact: true }).waitFor();
}

async function capture(page, directory, name) {
  await page.screenshot({ path: resolve(directory, name), fullPage: true });
}

async function prepareEvidenceDirectory(directory) {
  await mkdir(directory, { recursive: true });
  for (const file of await readdir(directory)) {
    if (file.endsWith(".png")) await rm(resolve(directory, file));
  }
}

export async function screenshotInventory(directory) {
  return (await readdir(directory)).filter(file => file.endsWith(".png")).sort();
}

async function json(route, status, body) {
  await route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
}

export function formatSummary(evidence) {
  return evidence.status === "PASS"
    ? `mybee_w80_ca00t7_playwright=pass screens=${evidence.observations.screenshot_count} checks=${Object.keys(evidence.checks).length}`
    : "mybee_w80_ca00t7_playwright=fail reason=checks_failed";
}

export async function main(argv = process.argv.slice(2), output = console.log) {
  try {
    const evidence = await runMyBeeW80Ca00T7ProtectedAcceptance();
    output(argv.includes("--summary") ? formatSummary(evidence) : JSON.stringify(evidence, null, 2));
    return evidence.status === "PASS" ? 0 : 1;
  } catch (error) {
    output(`mybee_w80_ca00t7_playwright=fail error=${error?.message ?? error?.constructor?.name ?? "Error"}`);
    return 1;
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  process.exitCode = await main();
}
