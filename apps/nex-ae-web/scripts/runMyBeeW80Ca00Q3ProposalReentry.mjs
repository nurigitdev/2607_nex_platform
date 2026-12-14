#!/usr/bin/env node
import { createHash } from "node:crypto";
import { chmod, mkdir, readFile } from "node:fs/promises";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

import { chromium } from "@playwright/test";

import { login } from "./runMyBeeW70CpM1ProductGoldenJourney.mjs";

const PHASES = new Set(["policy", "proposal", "post-restart"]);
const STAGES = ["TEAM_LEAD", "GROUP_LEAD"];
const APPROVAL_RESPONSE_TIMEOUT_MS = 90_000;
const CONSENT_ROLE_BY_PROFILE = new Map([
  ["FINANCE_CONSENTER", "finance_approver"],
  ["ACCOUNTING_APPROVER", "finance_approver"],
]);

export function required(name) {
  const value = String(process.env[name] ?? "").trim();
  if (!value) throw new Error(`MissingEnvironment:${name}`);
  return value;
}

export async function protectedText(name) {
  return (await readFile(required(name), "utf8")).replace(/[\r\n]+$/u, "");
}

export async function profile() {
  return JSON.parse(await protectedText("NEX_MYBEE_LIVE_PROFILE_FILE"));
}

export function actorByAlias(value, alias) {
  const actor = value.actors.find(item => item.alias === alias);
  if (!actor) throw new Error(`ProfileActorMissing:${alias}`);
  return actor;
}

export function proposalParticipation(value, scenario) {
  const consentSelector = scenario.approval_expectation?.consent_selectors?.[0];
  const referenceSelectors = scenario.approval_expectation?.reference_selectors ?? [];
  if (!consentSelector || consentSelector.selector_type !== "AUTHORITY_PROFILE") {
    throw new Error("ProposalConsentSelectorInvalid");
  }
  const authorityRole = CONSENT_ROLE_BY_PROFILE.get(consentSelector.selector_value);
  if (!authorityRole) throw new Error(`ProposalConsentAuthorityUnsupported:${consentSelector.selector_value}`);
  const consentActors = value.actors
    .filter(actor => actor.authority_profiles.includes(consentSelector.selector_value))
    .sort((left, right) => left.employee_id.localeCompare(right.employee_id));
  if (consentActors.length < 1) throw new Error("ProposalConsentActorUnavailable");
  const referenceActors = referenceSelectors.map(selector => {
    if (selector.selector_type !== "ACTOR_ALIAS") throw new Error("ProposalReferenceSelectorInvalid");
    return actorByAlias(value, selector.selector_value);
  });
  return { authorityRole, consentActor: consentActors[0], referenceActors };
}

function proposalActors(value) {
  const scenario = value.scenarios.proposal_two_stage;
  const requester = actorByAlias(value, scenario.requester_alias);
  const organizations = new Map(value.organizations.map(item => [item.alias, item]));
  const ancestry = new Set();
  let alias = requester.organization_alias;
  while (alias) {
    if (ancestry.has(alias)) throw new Error("OrganizationHierarchyCycle");
    ancestry.add(alias);
    alias = organizations.get(alias)?.parent_alias ?? null;
  }
  const approvers = STAGES.map(positionType => {
    const candidates = value.actors.filter(actor =>
      actor.position_type === positionType &&
      actor.authority_profiles.includes("BUSINESS_APPROVER") &&
      ancestry.has(actor.organization_alias)
    );
    if (candidates.length !== 1) {
      throw new Error(`ProposalApproverResolutionInvalid:${positionType}`);
    }
    return candidates[0];
  });
  return { requester, approvers, ...proposalParticipation(value, scenario) };
}

export function stableUuid(domain, ...values) {
  const hex = createHash("sha256")
    .update([domain, ...values].join("\u001f"), "utf8")
    .digest("hex")
    .slice(0, 32)
    .split("");
  hex[12] = "5";
  hex[16] = ((Number.parseInt(hex[16], 16) & 0x3) | 0x8).toString(16);
  const value = hex.join("");
  return `${value.slice(0, 8)}-${value.slice(8, 12)}-${value.slice(12, 16)}-${value.slice(16, 20)}-${value.slice(20)}`;
}

export function exclusiveMoneyUpperBound(value) {
  const match = String(value).trim().match(/^(\d+)(?:\.(\d{1,2}))?$/);
  if (!match) throw new Error("ProposalAmountInvalid");
  const minor = BigInt(match[1]) * 100n + BigInt((match[2] ?? "").padEnd(2, "0"));
  const upper = minor + 1n;
  return `${upper / 100n}.${String(upper % 100n).padStart(2, "0")}`;
}

export async function capture(page, name) {
  const directory = resolve(required("NEX_MYBEE_W80_CA00Q3_SCREENSHOT_DIR"));
  await mkdir(directory, { recursive: true, mode: 0o700 });
  await chmod(directory, 0o700);
  const target = resolve(directory, name);
  await page.evaluate(() => {
    const active = document.activeElement;
    if (active instanceof HTMLElement) active.blur();
  });
  const skip = page.getByRole("link", { name: "본문으로 건너뛰기", exact: true });
  if (await skip.count() > 0 && await skip.isVisible()) {
    throw new Error("SkipLinkVisibleDuringCapture");
  }
  await page.screenshot({ path: target, fullPage: true, animations: "disabled" });
  await chmod(target, 0o600);
  return target;
}

export async function fetchJson(page, path, options = {}) {
  return page.evaluate(async ({ requestPath, requestOptions }) => {
    const response = await fetch(requestPath, {
      credentials: "same-origin",
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json",
        ...(requestOptions.headers ?? {})
      },
      ...requestOptions
    });
    let body = {};
    try { body = await response.json(); } catch { body = {}; }
    return { status: response.status, body };
  }, { requestPath: path, requestOptions: options });
}

export async function authenticatedPage(browser, employeeId, password) {
  const context = await browser.newContext({
    ignoreHTTPSErrors: true,
    viewport: { width: 1440, height: 1050 }
  });
  const page = await context.newPage();
  await page.goto(required("NEX_MYBEE_W80_CA00Q3_WEB_URL"), {
    waitUntil: "domcontentloaded",
    timeout: 60_000
  });
  await login(page, {
    tenantId: required("NEX_MYBEE_W80_CA00Q3_TENANT_ID"),
    employeeId,
    password,
    timeout: 60_000
  });
  return { context, page };
}

export async function gotoRoute(page, route) {
  await page.goto(`${required("NEX_MYBEE_W80_CA00Q3_WEB_URL")}${route}`, {
    waitUntil: "domcontentloaded",
    timeout: 60_000
  });
}

async function policyPhase(browser, value, password) {
  const tenantId = value.tenant.tenant_id;
  const admin = actorByAlias(value, "tenant_admin");
  const scenario = value.scenarios.proposal_two_stage;
  const policyId = stableUuid("ca00q3-proposal-policy", value.profile_id, tenantId);
  const payload = {
    approval_policy_id: policyId,
    policy_key: "business.proposal.project-expense.two-stage",
    version: 1,
    name: `${value.tenant.display_name} Project 비용 품의 2단 결재`,
    approval_domain: "BUSINESS_FORMAL",
    maximum_amount: exclusiveMoneyUpperBound(scenario.amount),
    transaction_type: required("NEX_MYBEE_W80_CA00Q3_TRANSACTION_TYPE"),
    status: "ACTIVE",
    effective_from: `${new Date().toISOString().slice(0, 10)}T00:00:00Z`,
    stages: [
      ...STAGES.map(positionType => ({
        position_type: positionType,
        quorum_count: 1,
        separation_policy: "REQUESTER_EXCLUDED"
      })),
      {
        line_type: "CONSENT",
        routing_mode: "AUTHORITY_ROLE",
        authority_role: proposalParticipation(value, scenario).authorityRole,
        quorum_count: 1,
        separation_policy: "REQUESTER_EXCLUDED",
      },
    ]
  };
  const { context, page } = await authenticatedPage(browser, admin.employee_id, password);
  try {
    const path = `/ae-api/api/v1/administration/tenants/${tenantId}/approval-policies`;
    const created = await fetchJson(page, path, { method: "POST", body: JSON.stringify(payload) });
    const replay = await fetchJson(page, path, { method: "POST", body: JSON.stringify(payload) });
    if (created.status !== 200 || replay.status !== 200 || created.body?.replay !== false || replay.body?.replay !== true) {
      throw new Error(`ProposalPolicyRegistrationFailed:${created.status}:${replay.status}`);
    }
    return {
      status: "PASS",
      policy_id: policyId,
      policy_hash: created.body.policy_hash,
      stage_count: STAGES.length + 1,
      approval_stage_count: STAGES.length,
      consent_stage_count: 1,
      replay: true,
      screenshots: [await capture(page, "10-proposal-policy-registered.png")]
    };
  } finally {
    await context.close();
  }
}

export async function openProposal(page, title) {
  await gotoRoute(page, "/proposals");
  await page.getByRole("heading", { name: "품의서", exact: true }).waitFor();
  const item = page.getByLabel("품의서 목록").getByRole("button").filter({ hasText: title }).first();
  await item.waitFor({ timeout: 60_000 });
  await item.click();
  await page.getByRole("heading", { name: title, exact: true }).waitFor();
}

export async function saveReviewedRevision(page, title, content, attachmentName) {
  await openProposal(page, title);
  const editor = page.getByRole("article");
  await editor.getByLabel(/^내용/).fill(content);
  await editor.getByLabel("품의서 첨부파일", { exact: true }).setInputFiles({
    name: attachmentName,
    mimeType: "application/pdf",
    buffer: Buffer.from(`%PDF-1.4\n% ${attachmentName}\n%%EOF\n`)
  });
  const responsePromise = page.waitForResponse(response =>
    response.request().method() === "PATCH" &&
    new URL(response.url()).pathname.includes("/api/v1/business-proposals/")
  );
  await editor.getByRole("button", { name: "revision 저장", exact: true }).click();
  const response = await responsePromise;
  const body = await response.json().catch(() => ({}));
  if (!response.ok()) throw new Error(`ProposalRevisionSaveFailed:${response.status()}`);
  await page.getByText("새 revision으로 저장했습니다.", { exact: true }).waitFor();
  return body;
}

export async function previewAndSubmit(page, proposal, approvers, {
  consentActor = null,
  consentMode = "ROLE_POOL",
  referenceActors = [],
} = {}) {
  await openProposal(page, proposal.current_revision.title);
  const [previewHttp] = await Promise.all([
    page.waitForResponse(
      response => response.request().method() === "POST" &&
        new URL(response.url()).pathname.endsWith(":preview-approval"),
      { timeout: APPROVAL_RESPONSE_TIMEOUT_MS },
    ),
    page.getByRole("button", { name: "세 줄 미리보기", exact: true }).click(),
  ]);
  const preview = await previewHttp.json().catch(() => ({}));
  if (!previewHttp.ok()) {
    const detail = String(preview?.detail ?? "unknown")
      .replace(/[^A-Za-z0-9_.:-]/g, "_").slice(0, 192);
    throw new Error(
      `ProposalApprovalPreviewFailed:${previewHttp.status()}:`
      + `${preview?.error_code ?? "unknown"}:${detail}`
    );
  }
  if (preview.required_stages?.length !== approvers.length) {
    throw new Error(
      `ProposalApprovalStageCountMismatch:${preview.required_stages?.length ?? 0}:`
      + `${preview.approval_policy_id ?? "unknown"}`
    );
  }
  const approvalSection = page.locator('section[aria-labelledby="approval-line-title"]');
  const selects = approvalSection.getByRole("combobox", { name: /단계/ });
  await selects.nth(approvers.length - 1).waitFor({ timeout: 60_000 });
  if (await selects.count() !== approvers.length) throw new Error("ProposalApprovalStageCountMismatch");
  for (let index = 0; index < approvers.length; index += 1) {
    await selects.nth(index).selectOption(approvers[index].employee_id);
  }
  const consentSection = page.locator('section[aria-labelledby="consent-line-title"]');
  const consentSelects = consentSection.getByRole("combobox", { name: /단계/ });
  if (await consentSelects.count() !== 1) throw new Error("ProposalConsentStageCountMismatch");
  if (consentMode === "DIRECT") {
    if (!consentActor) throw new Error("ProposalDirectConsentActorMissing");
    await consentSelects.first().selectOption(consentActor.employee_id);
    await consentSection.getByLabel(/직접 지정 사유/).fill("품의 책임 회계 검토자 직접 지정");
  } else if (consentMode !== "ROLE_POOL") {
    throw new Error(`ProposalConsentModeUnsupported:${consentMode}`);
  }
  if (referenceActors.length > 0) {
    await page.getByLabel("참조자 계정 (쉼표로 구분, 최대 5명)")
      .fill(referenceActors.map(actor => actor.employee_id).join(","));
  }
  await page.getByRole("button", { name: "상신", exact: true }).click();
  const [response] = await Promise.all([
    page.waitForResponse(
      response => response.request().method() === "POST" &&
        new URL(response.url()).pathname.endsWith(":submit"),
      { timeout: APPROVAL_RESPONSE_TIMEOUT_MS },
    ),
    page.getByRole("button", { name: "상신 확인", exact: true }).click(),
  ]);
  const responseBody = await response.json().catch(() => ({}));
  if (!response.ok() || responseBody?.state !== "SUBMITTED") {
    const errorCode = String(responseBody?.error_code ?? "unknown")
      .replace(/[^A-Za-z0-9_.:-]/g, "_").slice(0, 96);
    const detail = String(responseBody?.detail ?? "unknown")
      .replace(/[^A-Za-z0-9_.:-]/g, "_").slice(0, 192);
    throw new Error(`ProposalSubmissionFailed:${response.status()}:${errorCode}:${detail}`);
  }
  const request = response.request();
  const replay = await fetchJson(page, new URL(request.url()).pathname, {
    method: "POST",
    body: JSON.stringify(request.postDataJSON())
  });
  if (replay.status !== 200) {
    const errorCode = String(replay.body?.error_code ?? "unknown")
      .replace(/[^A-Za-z0-9_.:-]/g, "_").slice(0, 96);
    const detail = String(replay.body?.detail ?? "unknown")
      .replace(/[^A-Za-z0-9_.:-]/g, "_").slice(0, 192);
    throw new Error(`ProposalSubmissionReplayFailed:${replay.status}:${errorCode}:${detail}`);
  }
  return {
    replay_status: replay.status,
    line_revision_id: responseBody.approval_line_revision?.line_revision_id ?? null,
    reference_delivery_count:
      responseBody.reference_delivery_receipt?.references?.length ?? 0,
  };
}

export async function waitProposal(page, proposalId, state) {
  const deadline = Date.now() + 180_000;
  while (Date.now() < deadline) {
    let result;
    try {
      result = await fetchJson(page, `/ae-api/api/v1/business-proposals/${proposalId}`);
    } catch {
      await page.waitForTimeout(500);
      continue;
    }
    if (result.status === 200 && result.body?.state === state) return result.body;
    await page.waitForTimeout(500);
  }
  throw new Error(`ProposalStateTimeout:${state}`);
}

export async function decide(browser, actor, password, title, action, reason, screenshotName) {
  const { context, page } = await authenticatedPage(browser, actor.employee_id, password);
  try {
    await gotoRoute(page, "/approvals");
    await page.getByRole("heading", { name: "승인함", exact: true }).waitFor();
    const deadline = Date.now() + 180_000;
    let item = page.getByLabel("대기 중인 승인 요청").getByRole("button").filter({ hasText: title }).first();
    while (Date.now() < deadline && await item.count() === 0) {
      await page.getByRole("button", { name: "새로고침", exact: true }).click();
      await page.waitForTimeout(500);
      item = page.getByLabel("대기 중인 승인 요청").getByRole("button").filter({ hasText: title }).first();
    }
    if (await item.count() === 0) throw new Error(`ProposalDecisionGateUnavailable:${actor.alias}`);
    await item.click();
    const claim = page.getByRole("button", { name: "담당하기", exact: true });
    if (await claim.isVisible().catch(() => false)) {
      await claim.click();
      await page.getByText(
        "이 요청은 현재 계정에 배정되었습니다. 승인 또는 반려를 결정해 주세요.",
        { exact: true },
      ).waitFor();
    }
    await page.getByRole("heading", { name: "승인 결정", exact: true }).waitFor();
    let observed = null;
    const observer = request => {
      const path = new URL(request.url()).pathname;
      if (request.method() === "POST" && path.endsWith("/decisions")) {
        observed = { path, payload: request.postDataJSON() };
      }
    };
    page.on("request", observer);
    try {
      if (action === "REJECT") {
        await page.getByLabel(/^반려 사유/).fill(reason);
        const rejectButton = page.getByRole("button", { name: "반려", exact: true });
        await capture(page, "13a-proposal-rejection-ready.png");
        await rejectButton.click();
        await capture(page, "13b-proposal-rejection-triggered.png");
        const dialog = page.getByRole("alertdialog");
        try {
          await dialog.waitFor();
        } catch (error) {
          const state = await rejectButton.evaluate(element => ({
            ariaDisabled: element.getAttribute("aria-disabled"),
            disabled: element instanceof HTMLButtonElement ? element.disabled : null,
            dialogCount: document.querySelectorAll('[role="alertdialog"]').length,
          }));
          throw new Error(`ProposalRejectionDialogMissing:${JSON.stringify(state)}`, { cause: error });
        }
        await dialog.getByRole("button", { name: "반려 확정", exact: true }).click();
      } else {
        await page.getByRole("button", { name: "승인", exact: true }).click();
        const dialog = page.getByRole("alertdialog");
        await dialog.waitFor();
        await dialog.getByRole("button", { name: "승인 확정", exact: true }).click();
      }
      await page.getByRole("heading", { name: "결정이 기록되었습니다", exact: true }).waitFor({ timeout: 60_000 });
      if (!observed) throw new Error("ProposalDecisionRequestMissing");
      const replay = await fetchJson(page, observed.path, {
        method: "POST",
        body: JSON.stringify(observed.payload)
      });
      if (replay.status !== 200) throw new Error(`ProposalDecisionReplayFailed:${replay.status}`);
      return {
        action,
        actor_alias: actor.alias,
        replay_status: replay.status,
        screenshot: await capture(page, screenshotName)
      };
    } finally {
      page.off("request", observer);
    }
  } finally {
    await context.close();
  }
}

async function proposalPhase(browser, value, password) {
  const { requester, approvers, consentActor, referenceActors } = proposalActors(value);
  const scenario = value.scenarios.proposal_two_stage;
  const proposalId = stableUuid(
    "ca00q3-proposal",
    value.profile_id,
    required("NEX_MYBEE_W80_CA00Q3_PROJECT_ID")
  );
  const { context, page } = await authenticatedPage(browser, requester.employee_id, password);
  const screenshots = [];
  let firstSubmitted;
  let firstSubmissionReceipt;
  try {
    const command = {
      proposal_id: proposalId,
      revision_id: stableUuid("ca00q3-proposal-revision", proposalId, "1"),
      company_id: required("NEX_MYBEE_W80_CA00Q3_COMPANY_ID"),
      document_type: "EXPENSE_PROPOSAL",
      work_code: required("NEX_MYBEE_W80_CA00Q3_WORK_CODE"),
      title: scenario.title,
      purpose: scenario.content,
      business_justification: scenario.content,
      transaction_type: required("NEX_MYBEE_W80_CA00Q3_TRANSACTION_TYPE"),
      requested_amount: scenario.amount,
      original_currency: scenario.currency,
      valid_from: `${value.scenarios.project.start_date}T00:00:00Z`,
      valid_until: `${value.scenarios.project.end_date}T23:59:59Z`,
      scope_type: "PROJECT",
      project_ids: [required("NEX_MYBEE_W80_CA00Q3_PROJECT_ID")],
      project_codes: [required("NEX_MYBEE_W80_CA00Q3_PROJECT_CODE")],
      attachment_manifest: []
    };
    const created = await fetchJson(page, "/ae-api/api/v1/business-proposals", {
      method: "POST",
      body: JSON.stringify(command)
    });
    if (created.status !== 201 || created.body?.state !== "DRAFT") {
      const errorCode = String(created.body?.error_code ?? "unknown")
        .replace(/[^A-Za-z0-9_.:-]/g, "_").slice(0, 96);
      const detail = String(created.body?.detail ?? "unknown")
        .replace(/[^A-Za-z0-9_.:-]/g, "_").slice(0, 160);
      throw new Error(`ProposalDraftCreateFailed:${created.status}:${errorCode}:${detail}`);
    }
    const reviewed = await saveReviewedRevision(
      page,
      scenario.title,
      `${scenario.content}\n\n초안 검토를 완료하고 견적 증적을 첨부했습니다.`,
      `${scenario.attachment_fixture_aliases[0]}.pdf`
    );
    screenshots.push(await capture(page, "11-proposal-initial-reviewed.png"));
    firstSubmissionReceipt = await previewAndSubmit(page, reviewed, approvers, {
      consentActor,
      consentMode: "ROLE_POOL",
      referenceActors,
    });
    firstSubmitted = await waitProposal(page, proposalId, "SUBMITTED");
    screenshots.push(await capture(page, "12-proposal-initial-submitted.png"));
  } finally {
    await context.close();
  }

  const rejectionReason = `${scenario.title}의 금액 근거와 범위를 보완해 주세요.`;
  const rejection = await decide(
    browser,
    approvers[0],
    password,
    scenario.title,
    "REJECT",
    rejectionReason,
    "13-proposal-initial-rejected.png"
  );
  screenshots.push(rejection.screenshot);

  const correction = await authenticatedPage(browser, requester.employee_id, password);
  let correctedSubmitted;
  let correctedSubmissionReceipt;
  try {
    const rejected = await waitProposal(correction.page, proposalId, "REJECTED");
    await openProposal(correction.page, scenario.title);
    await correction.page.getByText(rejectionReason, { exact: true }).waitFor();
    const revised = await saveReviewedRevision(
      correction.page,
      scenario.title,
      `${scenario.content}\n\n반려 의견을 반영해 금액 근거와 Project 범위를 보완했습니다.`,
      "proposal-correction-evidence.pdf"
    );
    if (revised.current_revision_no !== rejected.current_revision_no + 1) {
      throw new Error("ProposalCorrectionRevisionNotAppendOnly");
    }
    screenshots.push(await capture(correction.page, "14-proposal-corrected-draft.png"));
    correctedSubmissionReceipt = await previewAndSubmit(correction.page, revised, approvers, {
      consentActor,
      consentMode: "ROLE_POOL",
      referenceActors,
    });
    correctedSubmitted = await waitProposal(correction.page, proposalId, "SUBMITTED");
    if (correctedSubmitted.current_revision_no !== firstSubmitted.current_revision_no + 1) {
      throw new Error("ProposalCorrectionSubmissionRevisionInvalid");
    }
    screenshots.push(await capture(correction.page, "15-proposal-corrected-submitted.png"));
  } finally {
    await correction.context.close();
  }

  const decisions = [];
  for (let index = 0; index < approvers.length; index += 1) {
    const decision = await decide(
      browser,
      approvers[index],
      password,
      scenario.title,
      "APPROVE",
      "",
      `16-proposal-corrected-stage-${index + 1}-approved.png`
    );
    decisions.push(decision);
    screenshots.push(decision.screenshot);
  }
  const consentDecision = await decide(
    browser,
    consentActor,
    password,
    scenario.title,
    "APPROVE",
    "",
    "16-proposal-corrected-consent-approved.png",
  );
  decisions.push(consentDecision);
  screenshots.push(consentDecision.screenshot);

  const finalSession = await authenticatedPage(browser, requester.employee_id, password);
  try {
    const approved = await waitProposal(finalSession.page, proposalId, "APPROVED");
    if (!approved.approved_envelope_id) throw new Error("ProposalApprovedEnvelopeMissing");
    await openProposal(finalSession.page, scenario.title);
    screenshots.push(await capture(finalSession.page, "17-proposal-corrected-approved.png"));
    return {
      status: "PASS",
      proposal_id: proposalId,
      title: scenario.title,
      first_submitted_revision: firstSubmitted.current_revision_no,
      corrected_revision: approved.current_revision_no,
      first_case_id: firstSubmitted.approval_case_id,
      corrected_case_id: correctedSubmitted.approval_case_id,
      approved_envelope_id: approved.approved_envelope_id,
      approval_stage_count: approvers.length,
      consent_stage_count: 1,
      first_line_revision_id: firstSubmissionReceipt.line_revision_id,
      corrected_line_revision_id: correctedSubmissionReceipt.line_revision_id,
      first_reference_delivery_count: firstSubmissionReceipt.reference_delivery_count,
      corrected_reference_delivery_count: correctedSubmissionReceipt.reference_delivery_count,
      rejection_reason: rejectionReason,
      rejection_replay_status: rejection.replay_status,
      approval_decisions: decisions.map(item => ({
        actor_alias: item.actor_alias,
        replay_status: item.replay_status
      })),
      screenshots
    };
  } finally {
    await finalSession.context.close();
  }
}

async function postRestartPhase(browser, value, password) {
  const { requester } = proposalActors(value);
  const proposalId = required("NEX_MYBEE_W80_CA00Q3_PROPOSAL_ID");
  const { context, page } = await authenticatedPage(browser, requester.employee_id, password);
  try {
    const approved = await waitProposal(page, proposalId, "APPROVED");
    await openProposal(page, approved.current_revision.title);
    return {
      status: "PASS",
      proposal_id: proposalId,
      current_revision: approved.current_revision_no,
      approved_envelope_id: approved.approved_envelope_id,
      screenshots: [await capture(page, "18-proposal-post-restart.png")]
    };
  } finally {
    await context.close();
  }
}

export async function run() {
  const phase = required("NEX_MYBEE_W80_CA00Q3_PHASE");
  if (!PHASES.has(phase)) throw new Error(`UnsupportedPhase:${phase}`);
  const value = await profile();
  const password = await protectedText("NEX_MYBEE_LIVE_INITIAL_PASSWORD_FILE");
  const executablePath = String(process.env.NEX_PLAYWRIGHT_CHROMIUM_EXECUTABLE ?? "").trim();
  const browser = await chromium.launch({
    headless: true,
    args: ["--host-resolver-rules=MAP ae.nex-staging.test 127.0.0.1"],
    ...(executablePath ? { executablePath } : {})
  });
  try {
    const result = phase === "policy"
      ? await policyPhase(browser, value, password)
      : phase === "proposal"
        ? await proposalPhase(browser, value, password)
        : await postRestartPhase(browser, value, password);
    return {
      schema_version: "mybee_w80_ca00q3_proposal_reentry_browser.v1",
      phase,
      ...result,
      secret_included: false,
      contact_values_included: false
    };
  } finally {
    await browser.close();
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  try {
    console.log(JSON.stringify(await run()));
  } catch (error) {
    const stackLocation = error instanceof Error
      ? (error.stack ?? "")
        .split("\n")
        .filter(line => line.includes(".mjs:"))
        .slice(0, 3)
        .join("|")
      : "";
    const diagnostic = error instanceof Error
      ? `${error.message}|${stackLocation}`
      : "UnknownError";
    console.log(JSON.stringify({
      schema_version: "mybee_w80_ca00q3_proposal_reentry_browser.v1",
      status: "FAIL",
      failure_code: diagnostic.replace(/[^A-Za-z0-9_./:|()-]/g, "_").slice(0, 768),
      secret_included: false,
      contact_values_included: false
    }));
    process.exitCode = 1;
  }
}
