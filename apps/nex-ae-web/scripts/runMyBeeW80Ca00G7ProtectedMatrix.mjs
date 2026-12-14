#!/usr/bin/env node
import fs from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";

import {
  browserJson,
  configuredPage,
  contextOptions,
  launchBrowser,
  login,
  logout,
  myBeeM1RuntimeTimeouts,
  observeResponses,
  pendingApprovalGates,
  playwrightObservationProfile,
  prepareApprovalInbox,
  readResult,
  screenCapture,
  submitPrompt
} from "./runMyBeeW70CpM1ProductGoldenJourney.mjs";

export const W80_CA00G7_SCHEMA_VERSION =
  "mybee_w80_ca00g7_protected_live_matrix.v1";

const ENV = Object.freeze({
  webUrl: "NEX_MYBEE_W80_CA00G7_WEB_URL",
  tenantId: "NEX_MYBEE_W80_CA00G7_TENANT_ID",
  scenarios: "NEX_MYBEE_W80_CA00G7_SCENARIOS_JSON",
  requesterEmployeeId: "NEX_MYBEE_W80_CA00G7_REQUESTER_EMPLOYEE_ID",
  requesterDisplayName: "NEX_MYBEE_W80_CA00G7_REQUESTER_DISPLAY_NAME",
  requesterPassword: "NEX_MYBEE_W80_CA00G7_REQUESTER_PASSWORD",
  requesterSubjectId: "NEX_MYBEE_W80_CA00G7_REQUESTER_SUBJECT_ID",
  businessEmployeeId: "NEX_MYBEE_W80_CA00G7_BUSINESS_EMPLOYEE_ID",
  businessPassword: "NEX_MYBEE_W80_CA00G7_BUSINESS_PASSWORD",
  businessSubjectId: "NEX_MYBEE_W80_CA00G7_BUSINESS_SUBJECT_ID",
  accountingEmployeeId: "NEX_MYBEE_W80_CA00G7_ACCOUNTING_EMPLOYEE_ID",
  accountingPassword: "NEX_MYBEE_W80_CA00G7_ACCOUNTING_PASSWORD",
  screenshotDir: "NEX_MYBEE_W80_CA00G7_SCREENSHOT_DIR"
});

const BUSINESS_APPROVERS_ENV =
  "NEX_MYBEE_W80_CA00G7_BUSINESS_APPROVERS_JSON";

const pageCredentials = new WeakMap();

export function parseProtectedScenarios(raw, expectedCount = 6) {
  let values;
  try {
    values = JSON.parse(raw || "");
  } catch {
    throw new Error("ProtectedMatrixScenariosInvalid");
  }
  if (!Number.isInteger(expectedCount) || expectedCount < 1 ||
      !Array.isArray(values) || values.length !== expectedCount) {
    throw new Error("ProtectedMatrixScenarioCountInvalid");
  }
  const ids = new Set();
  return values.map((item, index) => {
    if (!item || typeof item !== "object" || Array.isArray(item)) {
      throw new Error("ProtectedMatrixScenarioInvalid");
    }
    const scenarioId = String(item.scenario_id || "");
    const prompt = String(item.prompt || "");
    const expectedStages = Number(item.expected_business_stages);
    const outcome = String(item.outcome || "");
    if (
      !/^[a-z][a-z0-9-]{2,63}$/.test(scenarioId) ||
      ids.has(scenarioId) ||
      prompt.length < 20 ||
      ![1, 2, 3].includes(expectedStages) ||
      ![
        "ENVELOPE_ONLY",
        "JOURNAL_SUCCESS",
        "MIDDLE_REJECTION",
        "FINAL_REJECTION",
        "ACCOUNTING_CORRECTION"
      ].includes(outcome)
    ) {
      throw new Error(`ProtectedMatrixScenarioInvalid${index + 1}`);
    }
    ids.add(scenarioId);
    return Object.freeze({
      scenarioId,
      prompt,
      expectedStages,
      outcome
    });
  });
}

export function parseBusinessApprovers(raw, fallback) {
  if (!raw) return [Object.freeze({ ...fallback })];
  let values;
  try {
    values = JSON.parse(raw);
  } catch {
    throw new Error("ProtectedMatrixBusinessApproversInvalid");
  }
  if (!Array.isArray(values) || values.length < 1 || values.length > 3) {
    throw new Error("ProtectedMatrixBusinessApproversInvalid");
  }
  const employees = new Set();
  const subjects = new Set();
  return values.map(item => {
    const employeeId = String(item?.employee_id || "").trim();
    const subjectId = String(item?.subject_id || "").trim();
    const password = String(item?.password || "");
    if (!employeeId || !subjectId || !password || employees.has(employeeId) ||
        subjects.has(subjectId)) {
      throw new Error("ProtectedMatrixBusinessApproversInvalid");
    }
    employees.add(employeeId);
    subjects.add(subjectId);
    return Object.freeze({ employeeId, subjectId, password });
  });
}

export function protectedMatrixChecks(results) {
  const byOutcome = new Map(results.map(item => [item.outcome, item]));
  const successes = results.filter(item =>
    ["ENVELOPE_ONLY", "JOURNAL_SUCCESS", "ACCOUNTING_CORRECTION"].includes(item.outcome)
  );
  const rejections = results.filter(item => item.outcome.endsWith("REJECTION"));
  return {
    six_independent_journeys: results.length === 6 &&
      new Set(results.map(item => item.scenario_id)).size === 6,
    one_two_three_stage_routes_observed:
      [1, 2, 3].every(count => results.some(item => item.business_stage_count === count)),
    successful_routes_materialized_exact_envelopes:
      successes.every(item => item.approved_envelope_present === true),
    successful_routes_recorded_spend_evidence:
      successes.every(item => item.spend_evidence_ready === true),
    middle_rejection_is_terminal:
      byOutcome.get("MIDDLE_REJECTION")?.rejected_stage === 2,
    final_rejection_is_terminal:
      byOutcome.get("FINAL_REJECTION")?.rejected_stage === 3,
    rejected_routes_created_no_voucher:
      rejections.every(item => item.voucher_created === false),
    journal_route_completed:
      byOutcome.get("JOURNAL_SUCCESS")?.terminal_status === "SUCCEEDED",
    correction_used_latest_revision:
      byOutcome.get("ACCOUNTING_CORRECTION")?.correction_cycle === 1 &&
      byOutcome.get("ACCOUNTING_CORRECTION")?.terminal_status === "SUCCEEDED",
    all_decision_replays_idempotent:
      results.every(item => item.decision_replay_statuses.every(status => status === 200)),
    voucher_shaped_accounting_projection_visible:
      successes
        .filter(item => ["JOURNAL_SUCCESS", "ACCOUNTING_CORRECTION"].includes(item.outcome))
        .every(item => {
          const documents = item.accounting_documents || [];
          const finalPair = documents.slice(-2);
          return documents.length >= 2 &&
            documents.every(document =>
              document.balanced === true &&
              document.line_count >= 2 &&
              document.project_code.length > 0 &&
              document.evidence_count >= 1 &&
              Array.isArray(document.evidence_names) &&
              document.evidence_names.length === document.evidence_count &&
              document.evidence_names.every(name =>
                typeof name === "string" && name.trim().length > 0
              ) &&
              document.protected_evidence_verified === true
            ) &&
            finalPair.map(document => document.approval_domain).join(",") ===
              "BUSINESS_FORMAL,NSL_WRITE" &&
            new Set(finalPair.map(document => document.document_identity)).size === 1;
        }),
    all_screen_evidence_present:
      results.every(item => item.screen_capture_count > 0)
  };
}

export async function runProtectedMatrix({
  environ = process.env,
  importPlaywright = () => import("playwright"),
  expectedScenarioCount = 6,
  checkResults = protectedMatrixChecks,
  schemaVersion = W80_CA00G7_SCHEMA_VERSION,
  screenPrefix = "w80-ca00g7",
  beforeScenarios = null
} = {}) {
  const required = Object.values(ENV);
  const missing = required.filter(name => !environ[name]);
  if (missing.length) return failure("ProtectedMatrixRequiredEnvMissing", { missing_count: missing.length });

  let scenarios;
  let businessApproverSpecs;
  let browserProfile;
  try {
    scenarios = parseProtectedScenarios(
      environ[ENV.scenarios],
      expectedScenarioCount
    );
    businessApproverSpecs = parseBusinessApprovers(
      environ[BUSINESS_APPROVERS_ENV],
      {
        employeeId: environ[ENV.businessEmployeeId],
        subjectId: environ[ENV.businessSubjectId],
        password: environ[ENV.businessPassword]
      }
    );
    browserProfile = playwrightObservationProfile(environ);
  } catch (error) {
    return failure(safeCode(error));
  }
  const { actionTimeout, semanticSubmitTimeout, resultTimeout } =
    myBeeM1RuntimeTimeouts(environ);
  const responses = [];
  const contexts = [];
  let browser;
  let requester;
  let stage = "launch";
  let currentScenario = null;
  try {
    const playwright = await importPlaywright();
    browser = await launchBrowser(playwright, environ);
    let preparation = null;
    if (beforeScenarios !== null) {
      if (typeof beforeScenarios !== "function") {
        throw new Error("ProtectedMatrixPreparationHookInvalid");
      }
      stage = "preparation";
      preparation = await beforeScenarios({ browser, environ, actionTimeout });
      if (preparation?.status !== "PASS") {
        throw new Error("ProtectedMatrixPreparationFailed");
      }
    }
    requester = await newAuthenticatedPage(
      browser,
      contexts,
      responses,
      environ,
      environ[ENV.requesterEmployeeId],
      environ[ENV.requesterPassword],
      actionTimeout
    );
    const requesterDisplayName = String(
      environ[ENV.requesterDisplayName] ?? ""
    ).trim();
    const requesterDisplayNameVerified = requesterDisplayName
      ? await assertSessionIdentity(
        requester,
        environ[ENV.requesterEmployeeId],
        requesterDisplayName,
        actionTimeout
      )
      : false;
    const businessApprovers = [];
    for (const spec of businessApproverSpecs) {
      businessApprovers.push({
        ...spec,
        page: await newAuthenticatedPage(
          browser,
          contexts,
          responses,
          environ,
          spec.employeeId,
          spec.password,
          actionTimeout
        )
      });
    }
    const accounting = await newAuthenticatedPage(
      browser,
      contexts,
      responses,
      environ,
      environ[ENV.accountingEmployeeId],
      environ[ENV.accountingPassword],
      actionTimeout
    );

    const results = [];
    for (const scenario of scenarios) {
      currentScenario = scenario.scenarioId;
      stage = `${currentScenario}-execute`;
      results.push(await executeScenario({
        scenario,
        requester,
        businessApprovers,
        accounting,
        environ,
        actionTimeout,
        semanticSubmitTimeout,
        resultTimeout,
        screenPrefix
      }));
    }
    const checks = checkResults(results);
    checks.requester_display_name_verified = requesterDisplayName
      ? requesterDisplayNameVerified
      : true;
    await logout(requester, actionTimeout);
    const evidence = {
      smoke_schema_version: schemaVersion,
      status: Object.values(checks).every(Boolean) ? "PASS" : "FAIL",
      scenario_count: results.length,
      scenarios: results,
      checks,
      preparation,
      browser_profile: browserProfile,
      requester_display_name_verified: requesterDisplayNameVerified,
      observations: { authenticated_http_response_count: responses.length },
      raw_prompt_included: false,
      private_payload_included: false
    };
    assertRedacted(evidence, environ, scenarios, businessApproverSpecs);
    return evidence;
  } catch (error) {
    let failurePageText = "";
    let failureScreenshotWritten = false;
    if (requester) {
      try {
        failurePageText = await requester.locator("body").innerText();
        const failureScreenshot = path.join(
          environ[ENV.screenshotDir],
          "protected-matrix-failure.png"
        );
        await requester.screenshot({ path: failureScreenshot, fullPage: true });
        fs.chmodSync(failureScreenshot, 0o600);
        failureScreenshotWritten = true;
      } catch {
        failurePageText = "failure page unavailable";
      }
    }
    const failureLogWritten = writeRestrictedFailureLog(
      error,
      environ,
      scenarios,
      businessApproverSpecs,
      failurePageText
    );
    const evidence = failure(safeCode(error), {
      stage,
      scenario_id: currentScenario,
      failure_log_written: failureLogWritten,
      failure_screenshot_written: failureScreenshotWritten,
      browser_profile: browserProfile,
      recent_api_responses: responses.slice(-10)
    });
    assertRedacted(evidence, environ, scenarios, businessApproverSpecs);
    return evidence;
  } finally {
    for (const context of contexts.reverse()) await context.close();
    if (browser) await browser.close();
  }
}

function writeRestrictedFailureLog(
  error,
  environ,
  scenarios,
  businessApproverSpecs = [],
  pageText = ""
) {
  try {
    const directory = environ[ENV.screenshotDir];
    if (!directory) return false;
    fs.mkdirSync(directory, { recursive: true, mode: 0o700 });
    fs.chmodSync(directory, 0o700);
    let detail = `${String(error?.stack || error?.message || error)}\n\nPAGE\n${pageText}`;
    for (const name of [
      ENV.requesterPassword,
      ENV.businessPassword,
      ENV.accountingPassword
    ]) {
      const value = environ[name];
      if (value) detail = detail.replaceAll(value, "[REDACTED]");
    }
    for (const spec of businessApproverSpecs) {
      if (spec.password) detail = detail.replaceAll(spec.password, "[REDACTED]");
    }
    for (const scenario of scenarios) {
      if (scenario.prompt) detail = detail.replaceAll(scenario.prompt, "[PROMPT]");
    }
    const target = path.join(directory, "protected-matrix-failure.log");
    fs.writeFileSync(target, `${detail}\n`, { encoding: "utf8", mode: 0o600 });
    fs.chmodSync(target, 0o600);
    return true;
  } catch {
    return false;
  }
}

async function executeScenario({
  scenario,
  requester,
  businessApprovers,
  accounting,
  environ,
  actionTimeout,
  semanticSubmitTimeout,
  resultTimeout,
  screenPrefix
}) {
  if (businessApprovers.length < scenario.expectedStages) {
    throw new Error("ApprovalStagePrincipalCountMismatch");
  }
  const captures = screenCapture(
    environ[ENV.screenshotDir],
    `${screenPrefix}-${scenario.scenarioId}`
  );
  const knownProposals = new Set((await proposalItems(requester)).map(item => item.proposal_id));
  const knownVouchers = new Set((await voucherItems(requester)).map(item => item.candidate_id));
  await gotoRoute(requester, environ[ENV.webUrl], "/workspace", actionTimeout);
  const admitted = await submitPrompt(requester, scenario.prompt, semanticSubmitTimeout, {
    observeWorkspace: true
  });
  if (admitted.status !== 202 || !admitted.payload?.interaction_id) {
    const errorCode = String(
      admitted.payload?.error_code ?? admitted.payload?.code ?? "unknown"
    ).replace(/[^A-Za-z0-9_.:-]/g, "_").slice(0, 96);
    throw new Error(`ProtectedMatrixAdmissionFailed-${admitted.status}-${errorCode}`);
  }
  const interactionId = admitted.payload.interaction_id;
  const proposal = await waitForNewItem(
    requester,
    proposalItems,
    knownProposals,
    resultTimeout,
    "proposal_id",
    "ProposalDraftTimeout"
  );
  const proposalReview = await reviewAndSubmitProposal({
    page: requester,
    webUrl: environ[ENV.webUrl],
    proposal,
    scenario,
    businessSubjectIds: businessApprovers
      .slice(0, scenario.expectedStages)
      .map(item => item.subjectId),
    captures,
    actionTimeout
  });

  const decisionReplayStatuses = [proposalReview.replay_status];
  const businessDecisions = [];
  const consentDecisions = [];
  const accountingDecisions = [];
  const rejectAt = scenario.outcome === "MIDDLE_REJECTION"
    ? 2
    : scenario.outcome === "FINAL_REJECTION" ? 3 : null;
  for (let stageOrder = 1; stageOrder <= scenario.expectedStages; stageOrder += 1) {
    const decision = rejectAt === stageOrder ? "REJECT" : "APPROVE";
    const decided = await decideNextGate({
      page: businessApprovers[stageOrder - 1].page,
      role: "BUSINESS_APPROVER",
      decision,
      captures,
      actionTimeout,
      interactionId,
      label: `business-${stageOrder}`,
      expectedDomain: "BUSINESS_FORMAL"
    });
    businessDecisions.push(decided);
    decisionReplayStatuses.push(decided.replay_status);
    if (decision === "REJECT") break;
  }

  if (rejectAt !== null) {
    const rejected = await waitForProposalState(
      requester,
      proposal.proposal_id,
      "REJECTED",
      resultTimeout
    );
    const afterVouchers = await voucherItems(requester);
    await gotoRoute(requester, environ[ENV.webUrl], "/proposals", actionTimeout);
    await captures.capture(requester, "business-rejected", {
      expectedState: "BUSINESS_PROPOSAL_REJECTED",
      assertion: "rejected-proposal-visible",
      interactionId
    });
    return publicScenario({
      scenario,
      interactionId,
      proposalId: proposal.proposal_id,
      businessDecisions,
      accountingDecisions,
      decisionReplayStatuses,
      captures,
      approvedEnvelopePresent: false,
      spendEvidenceReady: false,
      voucherCreated: afterVouchers.some(item => !knownVouchers.has(item.candidate_id)),
      rejectedStage: rejectAt,
      proposalRevision: rejected.current_revision_no,
      terminalStatus: "REJECTED",
      correctionCycle: 0,
      approvedEnvelopeId: null,
      spendExecutionId: null,
      candidateId: null
    });
  }

  const consentDecision = await decideNextGate({
    page: accounting,
    role: "CONSENT_APPROVER",
    decision: "APPROVE",
    captures,
    actionTimeout,
    interactionId,
    label: "business-consent",
    expectedDomain: "BUSINESS_FORMAL"
  });
  consentDecisions.push(consentDecision);
  decisionReplayStatuses.push(consentDecision.replay_status);

  const approved = await waitForProposalState(
    requester,
    proposal.proposal_id,
    "APPROVED",
    resultTimeout
  );
  const spendReview = await reviewSpendEvidence({
    page: requester,
    webUrl: environ[ENV.webUrl],
    proposal: approved,
    scenario,
    captures,
    actionTimeout,
    resultTimeout,
    interactionId
  });
  const voucher = await waitForNewItem(
    requester,
    voucherItems,
    knownVouchers,
    resultTimeout,
    "candidate_id",
    "VoucherDraftTimeout"
  );
  if (scenario.outcome === "ENVELOPE_ONLY") {
    await gotoRoute(requester, environ[ENV.webUrl], "/proposals", actionTimeout);
    await captures.capture(requester, "business-approved", {
      expectedState: "BUSINESS_PROPOSAL_APPROVED",
      assertion: "approved-envelope-visible",
      interactionId
    });
    return publicScenario({
      scenario,
      interactionId,
      proposalId: proposal.proposal_id,
      businessDecisions,
      consentDecisions,
      accountingDecisions,
      decisionReplayStatuses,
      captures,
      approvedEnvelopePresent: Boolean(approved.approved_envelope_id),
      spendEvidenceReady: spendReview.state === "EVIDENCE_READY",
      voucherCreated: true,
      rejectedStage: null,
      proposalRevision: approved.current_revision_no,
      terminalStatus: "WAITING_VOUCHER_REVIEW",
      correctionCycle: 0,
      approvedEnvelopeId: approved.approved_envelope_id,
      spendExecutionId: spendReview.execution_id,
      candidateId: voucher.candidate_id
    });
  }

  const voucherReview = await reviewAndSubmitVoucher({
    page: requester,
    webUrl: environ[ENV.webUrl],
    voucher,
    scenario,
    captures,
    actionTimeout
  });
  decisionReplayStatuses.push(voucherReview.replay_status);
  let correctionCycle = 0;
  if (scenario.outcome === "ACCOUNTING_CORRECTION") {
    const rejected = await decideNextGate({
      page: accounting,
      role: "ACCOUNTING_APPROVER",
      decision: "REJECT",
      captures,
      actionTimeout,
      interactionId,
      label: "accounting-return",
      expectedDomain: "BUSINESS_FORMAL"
    });
    decisionReplayStatuses.push(rejected.replay_status);
    accountingDecisions.push(rejected);
    const returned = await waitForVoucherState(
      requester,
      voucher.candidate_id,
      "RETURNED_FOR_CORRECTION",
      resultTimeout
    );
    const correction = await reviewAndSubmitVoucher({
      page: requester,
      webUrl: environ[ENV.webUrl],
      voucher: returned,
      scenario,
      captures,
      actionTimeout,
      correction: true
    });
    decisionReplayStatuses.push(correction.replay_status);
    correctionCycle = 1;
  }

  const accountingFormal = await decideNextGate({
    page: accounting,
    role: "ACCOUNTING_APPROVER",
    decision: "APPROVE",
    captures,
    actionTimeout,
    interactionId,
    label: "accounting-formal",
    expectedDomain: "BUSINESS_FORMAL"
  });
  decisionReplayStatuses.push(accountingFormal.replay_status);
  accountingDecisions.push(accountingFormal);
  const writeApproval = await decideNextGate({
    page: accounting,
    role: "ACCOUNTING_APPROVER",
    decision: "APPROVE",
    captures,
    actionTimeout,
    interactionId,
    label: "nsl-write",
    expectedDomain: "NSL_WRITE"
  });
  decisionReplayStatuses.push(writeApproval.replay_status);
  accountingDecisions.push(writeApproval);
  const result = await waitForTerminalResult(requester, interactionId, resultTimeout);
  await gotoRoute(requester, environ[ENV.webUrl], `/workspace?interaction_id=${encodeURIComponent(interactionId)}`, actionTimeout);
  await captures.capture(requester, "terminal-result", {
    expectedState: "RESULT_RENDERED",
    assertion: "journal-result-visible",
    interactionId
  });
  return publicScenario({
    scenario,
    interactionId,
    proposalId: proposal.proposal_id,
    businessDecisions,
    consentDecisions,
    accountingDecisions,
    decisionReplayStatuses,
    captures,
    approvedEnvelopePresent: Boolean(approved.approved_envelope_id),
    spendEvidenceReady: spendReview.state === "EVIDENCE_READY",
    voucherCreated: true,
    rejectedStage: null,
    proposalRevision: approved.current_revision_no,
    terminalStatus: result.result?.status || "UNKNOWN",
    terminalExecutionState: result.execution_state || "UNKNOWN",
    terminalExecutionPhase: result.execution_phase || "UNKNOWN",
    terminalWarnings: Array.isArray(result.result?.warnings)
      ? result.result.warnings
      : [],
    correctionCycle,
    approvedEnvelopeId: approved.approved_envelope_id,
    spendExecutionId: spendReview.execution_id,
    candidateId: voucher.candidate_id
  });
}

async function reviewSpendEvidence({
  page,
  webUrl,
  proposal,
  scenario,
  captures,
  actionTimeout,
  resultTimeout,
  interactionId
}) {
  await gotoRoute(page, webUrl, "/proposals", actionTimeout);
  const revision = proposal.current_revision;
  const list = page.getByLabel("품의서 목록");
  await list.getByRole("button").filter({ hasText: revision.title }).click();
  await page.getByRole("heading", { name: "비용 집행 및 증빙 검토", exact: true })
    .waitFor({ timeout: actionTimeout });

  const allocations = splitSpendAmount(
    revision.requested_amount,
    revision.original_currency,
    revision.project_codes.length
  );
  for (let index = 0; index < revision.project_codes.length; index += 1) {
    const allocationInput = page.getByRole("textbox", {
      name: revision.project_codes[index],
      exact: true
    });
    if (!moneyInputMatches(await allocationInput.inputValue(), allocations[index])) {
      await allocationInput.fill(allocations[index]);
    }
  }
  await page.getByLabel("집행 참조", { exact: true })
    .fill(`protected-${scenario.scenarioId}`);
  await page.getByLabel("증빙 문서번호", { exact: true })
    .fill(`receipt-${scenario.scenarioId}`);
  await page.getByLabel("증빙 파일", { exact: true })
    .setInputFiles(protectedSpendEvidenceFile(scenario.scenarioId));

  const responsePromise = page.waitForResponse(response =>
    response.request().method() === "POST" &&
    new URL(response.url()).pathname.endsWith("/spend-executions:record-evidence"),
  { timeout: resultTimeout });
  await page.getByRole("button", { name: "비용 집행 및 증빙 제출", exact: true }).click();
  const response = await responsePromise;
  const payload = await response.json();
  if (
    response.status() !== 200 ||
    payload?.spend_execution?.state !== "EVIDENCE_READY" ||
    payload?.product_resume?.matched !== true
  ) {
    throw new Error(
      `SpendEvidenceAdmissionFailed:${response.status()}:`
      + `${payload?.spend_execution?.state ?? "UNKNOWN"}:`
      + `${String(payload?.product_resume?.matched ?? "UNKNOWN")}:`
      + `${payload?.error_code ?? "NO_ERROR_CODE"}`,
    );
  }
  await page.getByText(/비용 집행과 증빙 검토를 완료했습니다/)
    .waitFor({ timeout: actionTimeout });
  await captures.capture(page, "spend-evidence-ready", {
    expectedState: "SPEND_EXECUTION_EVIDENCE_READY",
    assertion: "approved-proposal-spend-and-evidence-visible",
    interactionId
  });
  return { state: "EVIDENCE_READY", execution_id: payload.spend_execution.execution_id };
}

export function moneyInputMatches(observed, expected) {
  const normalizedObserved = String(observed ?? "").replaceAll(",", "").trim();
  const normalizedExpected = String(expected ?? "").replaceAll(",", "").trim();
  if (!normalizedObserved || !normalizedExpected) return false;
  const observedNumber = Number(normalizedObserved);
  const expectedNumber = Number(normalizedExpected);
  return Number.isFinite(observedNumber) &&
    Number.isFinite(expectedNumber) &&
    observedNumber === expectedNumber;
}

export function protectedSpendEvidenceFile(scenarioId) {
  return {
    name: `receipt-${scenarioId}.pdf`,
    mimeType: "application/pdf",
    buffer: Buffer.from(
      `%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\n% protected ${scenarioId}\n%%EOF\n`,
      "utf8"
    )
  };
}

export function protectedCorrectionEvidenceFile(scenarioId) {
  return {
    name: `corrected-receipt-${scenarioId}.pdf`,
    mimeType: "application/pdf",
    buffer: Buffer.from(
      `%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\n% corrected ${scenarioId}\n%%EOF\n`,
      "utf8"
    )
  };
}

export function splitSpendAmount(value, currency, count) {
  if (!Number.isInteger(count) || count < 1) throw new Error("SpendAllocationCountInvalid");
  const precision = ["KRW", "JPY", "VND"].includes(String(currency).toUpperCase()) ? 0 : 2;
  const match = String(value).trim().match(/^(\d+)(?:\.(\d+))?$/);
  if (!match) throw new Error("SpendAllocationAmountInvalid");
  const fraction = match[2] ?? "";
  if (fraction.slice(precision).replaceAll("0", "")) {
    throw new Error("SpendAllocationPrecisionInvalid");
  }
  const units = BigInt(match[1]) * (10n ** BigInt(precision)) +
    BigInt((fraction.slice(0, precision) || "").padEnd(precision, "0") || "0");
  const divisor = BigInt(count);
  const base = units / divisor;
  const remainder = units % divisor;
  if (base < 1n) throw new Error("SpendAllocationAmountTooSmall");
  return Array.from({ length: count }, (_, index) =>
    moneyFromMinorUnits(base + (BigInt(index) < remainder ? 1n : 0n), precision)
  );
}

function moneyFromMinorUnits(value, precision) {
  if (precision === 0) return value.toString();
  const digits = value.toString().padStart(precision + 1, "0");
  return `${digits.slice(0, -precision)}.${digits.slice(-precision)}`;
}

async function reviewAndSubmitProposal({
  page,
  webUrl,
  proposal,
  scenario,
  businessSubjectIds,
  captures,
  actionTimeout
}) {
  await gotoRoute(page, webUrl, "/proposals", actionTimeout);
  const list = page.getByLabel("품의서 목록");
  await list.getByRole("button").filter({ hasText: proposal.current_revision.title }).click();
  const validUntil = page.getByLabel("유효 종료일", { exact: true });
  if (!(await validUntil.inputValue()).trim()) {
    await validUntil.fill(futureKoreanDate(30));
  }
  const content = page.getByLabel(/^내용/);
  await content.fill(`${await content.inputValue()} · ${scenario.scenarioId}`);
  const attachmentInput = page.getByLabel("품의서 첨부파일", { exact: true });
  await attachmentInput.setInputFiles({
    name: `${scenario.scenarioId}-견적서.pdf`,
    mimeType: "application/pdf",
    buffer: Buffer.from(`%PDF-1.4\nproposal evidence for ${scenario.scenarioId}\n`, "utf8")
  });
  await page.getByText(`${scenario.scenarioId}-견적서.pdf`, { exact: true })
    .waitFor({ timeout: actionTimeout });
  const saveRequest = await clickAndCaptureRequest(
    page,
    () => page.getByRole("button", { name: "revision 저장", exact: true }).click(),
    request => request.method() === "PATCH" && new URL(request.url()).pathname.includes("/business-proposals/")
  );
  await page.getByText("새 revision으로 저장했습니다.", { exact: true }).waitFor({ timeout: actionTimeout });
  await page.getByRole("button", { name: "세 줄 미리보기", exact: true }).click();
  await page.getByRole("heading", { name: "결재선", exact: true }).waitFor({ timeout: actionTimeout });
  const approvalLine = page.locator('section[aria-labelledby="approval-line-title"]');
  const selects = approvalLine.getByRole("combobox", { name: /단계/ });
  await selects.nth(scenario.expectedStages - 1).waitFor({ timeout: actionTimeout });
  if (await selects.count() !== scenario.expectedStages) throw new Error("ApprovalStageCountMismatch");
  for (let index = 0; index < scenario.expectedStages; index += 1) {
    await selects.nth(index).selectOption(businessSubjectIds[index]);
  }
  await page.getByRole("button", { name: "상신", exact: true }).click();
  const submitRequest = await clickAndCaptureRequest(
    page,
    () => page.getByRole("button", { name: "상신 확인", exact: true }).click(),
    request => request.method() === "POST" && new URL(request.url()).pathname.endsWith(":submit")
  );
  await page.getByText("품의서를 상신했습니다.", { exact: true }).waitFor({ timeout: actionTimeout });
  const replay = await browserJson(page, submitRequest.route, {
    method: "POST",
    body: submitRequest.payload
  });
  const stale = await browserJson(page, saveRequest.route, {
    method: "PATCH",
    body: saveRequest.payload
  });
  if (stale.status !== 409) throw new Error("ProposalStaleRevisionAccepted");
  await assertProposalPresentation(page);
  await captures.capture(page, "proposal-submitted", {
    expectedState: "PROPOSAL_SUBMITTED",
    assertion: "reviewed-proposal-and-line-visible"
  });
  return { replay_status: replay.status };
}

export function futureKoreanDate(days, now = new Date()) {
  const target = new Date(now.getTime());
  target.setUTCDate(target.getUTCDate() + days);
  const year = String(target.getUTCFullYear()).padStart(4, "0");
  const month = String(target.getUTCMonth() + 1).padStart(2, "0");
  const day = String(target.getUTCDate()).padStart(2, "0");
  return `${year}/${month}/${day}`;
}

async function reviewAndSubmitVoucher({
  page,
  webUrl,
  voucher,
  scenario,
  captures,
  actionTimeout,
  correction = false
}) {
  await gotoRoute(page, webUrl, "/vouchers", actionTimeout);
  const list = page.getByLabel("전표 초안 목록");
  const buttons = list.getByRole("button");
  let candidateButton = null;
  const candidateDeadline = Date.now() + actionTimeout;
  while (!candidateButton && Date.now() < candidateDeadline) {
    for (let index = 0; index < await buttons.count(); index += 1) {
      const button = buttons.nth(index);
      if (await button.getAttribute("data-candidate-id") === voucher.candidate_id) {
        candidateButton = button;
        break;
      }
    }
    if (!candidateButton) await page.waitForTimeout(250);
  }
  if (!candidateButton) throw new Error("VoucherCandidateListItemMissing");
  await candidateButton.click();
  const evidenceName = protectedSpendEvidenceFile(scenario.scenarioId).name;
  const evidenceSection = page.locator('section[aria-labelledby="voucher-evidence-title"]');
  await evidenceSection.getByRole("heading", { name: "지출 증빙", exact: true })
    .waitFor({ timeout: actionTimeout });
  await evidenceSection.getByText(evidenceName, { exact: true })
    .waitFor({ timeout: actionTimeout });
  const evidenceLink = evidenceSection.getByRole("link", {
    name: `${evidenceName} 열기`,
    exact: true
  });
  await evidenceLink.waitFor({ timeout: actionTimeout });
  await evidenceSection.getByRole("link", { name: `${evidenceName} 다운로드`, exact: true })
    .waitFor({ timeout: actionTimeout });
  await assertProtectedEvidenceResource(page, evidenceLink);
  const description = page.getByLabel(/^1번 적요/);
  await description.fill(`${await description.inputValue()} · ${scenario.scenarioId}${correction ? " · correction" : ""}`);
  if (correction) {
    const correctionFile = protectedCorrectionEvidenceFile(scenario.scenarioId);
    await page.getByLabel("보완 증빙 파일", { exact: true })
      .setInputFiles(correctionFile);
    await page.getByText(
      `${correctionFile.name} · revision 저장 시 함께 반영`,
      { exact: true }
    ).waitFor({ timeout: actionTimeout });
  }
  const saveRequest = await clickAndCaptureRequest(
    page,
    () => page.getByRole("button", { name: "revision 저장", exact: true }).click(),
    request => request.method() === "PATCH" && new URL(request.url()).pathname.includes("/business-voucher-drafts/")
  );
  await page.getByText("새 revision으로 저장했습니다.", { exact: true }).waitFor({ timeout: actionTimeout });
  await page.getByRole("button", { name: "검증", exact: true }).click();
  await page.getByText("현재 revision 검증을 통과했습니다.", { exact: true }).waitFor({ timeout: actionTimeout });
  await page.getByRole("button", { name: "회계 상신", exact: true }).click();
  const submitRequest = await clickAndCaptureRequest(
    page,
    () => page.getByRole("button", { name: "상신 확인", exact: true }).click(),
    request => request.method() === "POST" && new URL(request.url()).pathname.endsWith(":submit-for-accounting")
  );
  await page.getByText("회계 검토를 요청했습니다.", { exact: true }).waitFor({ timeout: actionTimeout });
  const replay = await browserJson(page, submitRequest.route, {
    method: "POST",
    body: submitRequest.payload
  });
  const stale = await browserJson(page, saveRequest.route, {
    method: "PATCH",
    body: saveRequest.payload
  });
  if (stale.status !== 409) throw new Error("VoucherStaleRevisionAccepted");
  await captures.capture(page, correction ? "voucher-correction-submitted" : "voucher-submitted", {
    expectedState: correction ? "VOUCHER_CORRECTION_SUBMITTED" : "VOUCHER_SUBMITTED",
    assertion: "reviewed-voucher-visible"
  });
  return { replay_status: replay.status };
}

async function decideNextGate({
  page,
  role,
  decision,
  captures,
  actionTimeout,
  interactionId,
  label,
  expectedDomain
}) {
  const deadline = Date.now() + actionTimeout * 6;
  let found = null;
  while (Date.now() < deadline && !found) {
    const pending = await readPendingApprovalGatesOrNull(
      () => pendingApprovalGates([{ role, page }]),
      () => page.waitForTimeout(500)
    );
    if (pending === null) continue;
    if (pending.length > 1) throw new Error("ApprovalGateAmbiguous");
    found = pending[0] || null;
    if (!found) await page.waitForTimeout(500);
  }
  if (!found) throw new Error("ApprovalGateTimeout");
  if (found.gate.approval_domain !== expectedDomain) {
    throw new Error("ApprovalDomainMismatch");
  }
  let observed = null;
  const observer = request => {
    const route = new URL(request.url()).pathname;
    if (request.method() === "POST" && route.endsWith("/decisions")) {
      observed = { route, payload: request.postDataJSON() };
    }
  };
  page.on("request", observer);
  try {
    await prepareApprovalInbox(page, actionTimeout);
    const gateButton = page.getByLabel("대기 중인 승인 요청")
      .getByRole("button").first();
    await gateButton.waitFor({ timeout: actionTimeout });
    await gateButton.click();
    await assertUserFacingApprovalProjection({
      page,
      gate: found.gate,
      expectedDomain,
      actionTimeout
    });
    const claim = page.getByRole("button", { name: "담당하기", exact: true });
    if (await claim.isVisible().catch(() => false)) {
      await claim.click();
      await page.getByText(
        "이 요청은 현재 계정에 배정되었습니다. 승인 또는 반려를 결정해 주세요.",
        { exact: true }
      ).waitFor({ timeout: actionTimeout });
    }
    await page.getByRole("heading", { name: "승인 결정", exact: true })
      .waitFor({ timeout: actionTimeout });
    const accountingDocument = role === "ACCOUNTING_APPROVER"
      ? await inspectAccountingDocument({
        page,
        gate: found.gate,
        captures,
        label,
        interactionId,
        actionTimeout,
        approvalDomain: found.gate.approval_domain
      })
      : null;
    if (decision === "REJECT") {
      await page.getByLabel(/^반려 사유/).fill(`Protected acceptance ${label}`);
      await page.getByRole("button", { name: "반려", exact: true }).click();
      await page.getByRole("button", { name: "반려 확정", exact: true }).click();
    } else {
      await page.getByRole("button", { name: "승인", exact: true }).click();
      await page.getByRole("button", { name: "승인 확정", exact: true }).click();
    }
    await page.getByRole("heading", { name: "결정이 기록되었습니다", exact: true }).waitFor({ timeout: actionTimeout });
    if (!observed) throw new Error("ApprovalDecisionRequestMissing");
    const replay = await browserJson(page, observed.route, {
      method: "POST",
      body: observed.payload
    });
    await captures.capture(page, label, {
      expectedState: decision === "REJECT" ? "APPROVAL_REJECTED" : "APPROVAL_RECORDED",
      assertion: "decision-recorded-heading-visible",
      interactionId,
      approvalDomain: found.gate.approval_domain
    });
    return {
      gate_id: found.gate.gate_id,
      approval_domain: found.gate.approval_domain,
      decision,
      replay_status: replay.status,
      accounting_document: accountingDocument
    };
  } finally {
    page.off("request", observer);
  }
}

async function assertProposalPresentation(page) {
  const dateInput = page.getByLabel("유효 종료일", { exact: true });
  const dateValue = await dateInput.inputValue();
  if (!/^\d{4}\/\d{2}\/\d{2}$/.test(dateValue)) {
    throw new Error("ProposalDatePresentationInvalid");
  }
  const controls = [
    page.getByLabel("금액", { exact: true }),
    page.getByLabel(/^통화/),
    dateInput
  ];
  const boxes = [];
  for (const control of controls) {
    const box = await control.boundingBox();
    if (!box || box.width < 80) throw new Error("ProposalTermsLayoutCollapsed");
    boxes.push(box);
  }
  const ordered = [...boxes].sort((left, right) => left.x - right.x);
  for (let index = 1; index < ordered.length; index += 1) {
    if (ordered[index - 1].x + ordered[index - 1].width > ordered[index].x) {
      throw new Error("ProposalTermsLayoutOverlapped");
    }
  }
}

async function assertUserFacingApprovalProjection({
  page,
  gate,
  expectedDomain,
  actionTimeout
}) {
  const response = await browserJson(
    page,
    `/ae-api/api/v1/approval-gates/${encodeURIComponent(gate.gate_id)}/user-projection`
  );
  if (response.status !== 200) {
    throw new Error(`ApprovalProjectionStatus${response.status}`);
  }
  const projection = response.payload;
  const article = page.locator('article[aria-labelledby="approval-detail-title"]');
  const title = String(projection?.title || "");
  await article.getByRole("heading", { name: title, exact: true })
    .waitFor({ timeout: actionTimeout });
  const text = await article.innerText();
  if (!title || /Approve|DOCUMENT_SIGNOFF|ACCOUNTING_POSTING|\{\s*"/.test(`${title}\n${text}`)) {
    throw new Error("ApprovalInternalProjectionVisible");
  }
  if (expectedDomain === "BUSINESS_FORMAL") {
    if (
      projection?.requester?.status !== "AVAILABLE" ||
      projection?.project?.display_status !== "AVAILABLE" ||
      projection?.amount?.status !== "AVAILABLE"
    ) {
      throw new Error("BusinessApprovalAuthorityProjectionIncomplete");
    }
  }
  const requestedAt = article.locator("dt", { hasText: "요청 시각" })
    .locator("xpath=following-sibling::dd");
  await requestedAt.waitFor({ timeout: actionTimeout });
  if (!/^\d{4}\/\d{2}\/\d{2} \d{2}:\d{2}$/.test((await requestedAt.innerText()).trim())) {
    throw new Error("ApprovalRequestedAtPresentationInvalid");
  }
  const businessDate = article.locator("dt", { hasText: "업무일" })
    .locator("xpath=following-sibling::dd");
  const businessDateText = (await businessDate.innerText()).trim();
  if (businessDateText !== "정보 미제공" && !/^\d{4}\/\d{2}\/\d{2}$/.test(businessDateText)) {
    throw new Error("ApprovalBusinessDatePresentationInvalid");
  }
}

async function inspectAccountingDocument({
  page,
  gate,
  captures,
  label,
  interactionId,
  actionTimeout,
  approvalDomain
}) {
  const projection = await browserJson(
    page,
    `/ae-api/api/v1/approval-gates/${encodeURIComponent(gate.gate_id)}/user-projection`
  );
  if (projection.status !== 200) {
    throw new Error(`AccountingDocumentProjectionStatus${projection.status}`);
  }
  const projectedDocument = projection.payload?.accounting_document;
  if (!projectedDocument) {
    const provider = String(gate.approval_provider_type || "UNKNOWN")
      .replace(/[^A-Za-z0-9_.-]/g, "_");
    const targetKind = String(gate.approval_target_ref || "UNKNOWN")
      .split(":", 2)
      .join("_")
      .replace(/[^A-Za-z0-9_.-]/g, "_");
    throw new Error(
      `AccountingDocumentProjectionMissing.${approvalDomain}.${provider}.${targetKind}`
    );
  }
  if (projectedDocument.status !== "AVAILABLE") {
    const diagnostic = String(projectedDocument.diagnostic_code || "UNKNOWN")
      .replace(/[^A-Za-z0-9_.-]/g, "_");
    throw new Error(`AccountingDocumentProjectionUnavailable.${diagnostic}`);
  }
  const section = page.locator('section[aria-labelledby="canonical-voucher-title"]');
  await section.getByRole("heading", { name: "전표 검토", exact: true })
    .waitFor({ timeout: actionTimeout });
  if (await section.getByText(/권위 있는 전표 원문을 확인할 수 없습니다/).isVisible()) {
    throw new Error("AccountingDocumentAuthorityUnavailable");
  }
  const revisionLabel = (await section.getByText(/Candidate rev\./).innerText()).trim();
  if (!revisionLabel.includes("차대변 일치")) {
    throw new Error("AccountingDocumentUnbalanced");
  }
  const projectCode = (await section.locator("dt", { hasText: "Project" })
    .locator("xpath=following-sibling::dd").innerText()).trim();
  if (!projectCode) throw new Error("AccountingDocumentProjectMissing");
  const table = section.getByRole("table");
  for (const heading of ["계정과목", "적요", "차변", "대변"]) {
    await table.getByRole("columnheader", { name: heading, exact: true })
      .waitFor({ timeout: actionTimeout });
  }
  const rows = table.locator("tbody tr");
  const lineCount = await rows.count();
  if (lineCount < 2) throw new Error("AccountingDocumentLinesMissing");
  for (let index = 0; index < lineCount; index += 1) {
    const accountName = (await rows.nth(index).locator("strong").innerText()).trim();
    const accountCode = (await rows.nth(index).locator("small").innerText()).trim();
    if (!accountName || !accountCode) throw new Error("AccountingDocumentAccountMissing");
  }
  const evidenceSection = page.locator('section[aria-labelledby="attachment-summary-title"]');
  await evidenceSection.getByRole("heading", { name: "첨부 근거", exact: true })
    .waitFor({ timeout: actionTimeout });
  const evidenceNames = (await evidenceSection.locator("strong").allInnerTexts())
    .map(name => name.trim())
    .filter(Boolean);
  if (evidenceNames.length === 0) {
    throw new Error("AccountingEvidenceAttachmentMissing");
  }
  for (const evidenceName of evidenceNames) {
    const evidenceLink = evidenceSection.getByRole("link", {
      name: `${evidenceName} 열기`,
      exact: true
    });
    await evidenceLink.waitFor({ timeout: actionTimeout });
    await evidenceSection.getByRole("link", {
      name: `${evidenceName} 다운로드`,
      exact: true
    }).waitFor({ timeout: actionTimeout });
    await assertProtectedEvidenceResource(page, evidenceLink);
  }
  await captures.capture(page, `${label}-accounting-document`, {
    expectedState: "ACCOUNTING_DOCUMENT_REVIEW",
    assertion: "voucher-shaped-authoritative-document-visible",
    interactionId,
    approvalDomain
  });
  return {
    approval_domain: approvalDomain,
    project_code: projectCode,
    line_count: lineCount,
    evidence_name: evidenceNames[0],
    evidence_names: evidenceNames,
    evidence_count: evidenceNames.length,
    protected_evidence_verified: true,
    balanced: true,
    document_identity: `${projectCode}:${revisionLabel.split("·")[0].trim()}`
  };
}

async function assertProtectedEvidenceResource(page, link) {
  const href = await link.getAttribute("href");
  if (!href || href.includes("object_ref")) {
    throw new Error("EvidenceResourceRouteUnsafe");
  }
  const response = await page.evaluate(async resourceHref => {
    const result = await fetch(resourceHref, { credentials: "same-origin" });
    const body = new Uint8Array(await result.arrayBuffer());
    return {
      status: result.status,
      contentType: result.headers.get("content-type") ?? "",
      prefix: Array.from(body.subarray(0, 8))
    };
  }, href);
  if (
    response.status !== 200 ||
    !response.contentType.startsWith("application/pdf") ||
    String.fromCharCode(...response.prefix) !== "%PDF-1.4"
  ) {
    throw new Error("EvidenceResourceReadFailed");
  }
}

async function clickAndCaptureRequest(page, action, predicate) {
  const requestPromise = page.waitForRequest(predicate);
  await action();
  const request = await requestPromise;
  return {
    route: new URL(request.url()).pathname,
    payload: request.postDataJSON()
  };
}

async function proposalItems(page) {
  const response = await browserJson(page, "/ae-api/api/v1/business-proposals");
  if (response.status !== 200 || !Array.isArray(response.payload?.items)) {
    throw new Error("ProposalListUnavailable");
  }
  return response.payload.items;
}

async function voucherItems(page) {
  const response = await browserJson(page, "/ae-api/api/v1/business-voucher-drafts");
  if (response.status !== 200 || !Array.isArray(response.payload?.items)) {
    throw new Error(
      `VoucherListUnavailable: status=${response.status} payload=${JSON.stringify(response.payload)}`
    );
  }
  return response.payload.items;
}

async function waitForNewItem(page, loader, known, timeout, idField, failureCode) {
  const deadline = Date.now() + timeout;
  while (Date.now() < deadline) {
    try {
      const values = await loader(page);
      const found = values.find(item => !known.has(item[idField]));
      if (found) return found;
    } catch (error) {
      if (!isTransientBrowserFetch(error)) throw error;
    }
    await page.waitForTimeout(750);
  }
  throw new Error(failureCode);
}

async function waitForProposalState(page, proposalId, state, timeout) {
  return waitForState(page, `/ae-api/api/v1/business-proposals/${encodeURIComponent(proposalId)}`, state, timeout);
}

async function waitForVoucherState(page, candidateId, state, timeout) {
  return waitForState(page, `/ae-api/api/v1/business-voucher-drafts/${encodeURIComponent(candidateId)}`, state, timeout);
}

async function waitForState(page, route, state, timeout) {
  const deadline = Date.now() + timeout;
  while (Date.now() < deadline) {
    try {
      const response = await browserJson(page, route);
      if (response.status === 200 && response.payload?.state === state) return response.payload;
    } catch (error) {
      if (!isTransientBrowserFetch(error)) throw error;
    }
    await page.waitForTimeout(750);
  }
  throw new Error(`${state}StateTimeout`);
}

async function waitForTerminalResult(page, interactionId, timeout) {
  const deadline = Date.now() + timeout;
  while (Date.now() < deadline) {
    try {
      const result = await readResult(page, interactionId);
      if (result?.terminal === true) return result;
    } catch (error) {
      if (!isTransientBrowserFetch(error)) throw error;
    }
    await page.waitForTimeout(750);
  }
  throw new Error("ProtectedMatrixResultTimeout");
}

export function isTransientBrowserFetch(error) {
  return String(error?.message || error).includes("Failed to fetch");
}

export async function readPendingApprovalGatesOrNull(readPending, wait) {
  try {
    return await readPending();
  } catch (error) {
    if (!isTransientBrowserFetch(error)) throw error;
    await wait();
    return null;
  }
}

async function gotoRoute(page, webUrl, route, timeout) {
  const target = new URL(route, webUrl).toString();
  await page.goto(target, {
    waitUntil: "domcontentloaded",
    timeout
  });
  const authenticated = await page.getByRole("button", { name: "로그아웃", exact: true })
    .waitFor({ state: "visible", timeout: Math.min(timeout, 5000) })
    .then(() => true)
    .catch(() => false);
  if (authenticated) return;
  const loginHeading = page.getByRole("heading", { name: "사번 로그인", exact: true });
  if (await loginHeading.isVisible().catch(() => false)) {
    const credentials = pageCredentials.get(page);
    if (!credentials) throw new Error("ProtectedMatrixReauthenticationUnavailable");
    await login(page, { ...credentials, timeout });
    await page.goto(target, { waitUntil: "domcontentloaded", timeout });
    const restored = await page.getByRole("button", { name: "로그아웃", exact: true })
      .waitFor({ state: "visible", timeout: Math.min(timeout, 5000) })
      .then(() => true)
      .catch(() => false);
    if (!restored) {
      throw new Error("ProtectedMatrixReauthenticationFailed");
    }
  }
}

async function newAuthenticatedPage(browser, contexts, responses, environ, employeeId, password, timeout) {
  const context = await browser.newContext(contextOptions());
  contexts.push(context);
  const page = await configuredPage(context);
  observeResponses(page, responses);
  await page.goto(environ[ENV.webUrl], { waitUntil: "domcontentloaded", timeout });
  await login(page, {
    tenantId: environ[ENV.tenantId],
    employeeId,
    password,
    timeout
  });
  pageCredentials.set(page, {
    tenantId: environ[ENV.tenantId],
    employeeId,
    password
  });
  return page;
}

export async function assertSessionIdentity(page, account, displayName, timeout) {
  const label = `${String(account).trim()}(${String(displayName).trim()})`;
  await page.getByText(label, { exact: true }).waitFor({
    state: "visible",
    timeout
  });
  return true;
}

function publicScenario({
  scenario,
  interactionId,
  proposalId,
  businessDecisions,
  consentDecisions = [],
  accountingDecisions = [],
  decisionReplayStatuses,
  captures,
  approvedEnvelopePresent,
  spendEvidenceReady,
  voucherCreated,
  rejectedStage,
  proposalRevision,
  terminalStatus,
  terminalExecutionState = "UNKNOWN",
  terminalExecutionPhase = "UNKNOWN",
  terminalWarnings = [],
  correctionCycle,
  approvedEnvelopeId,
  spendExecutionId,
  candidateId
}) {
  return {
    scenario_id: scenario.scenarioId,
    outcome: scenario.outcome,
    interaction_id: interactionId,
    proposal_id: proposalId,
    approved_envelope_id: approvedEnvelopeId,
    spend_execution_id: spendExecutionId,
    candidate_id: candidateId,
    business_stage_count: businessDecisions.length,
    business_decisions: businessDecisions.map(item => ({
      approval_domain: item.approval_domain,
      decision: item.decision
    })),
    consent_decisions: consentDecisions.map(item => ({
      approval_domain: item.approval_domain,
      decision: item.decision
    })),
    accounting_documents: accountingDecisions
      .filter(item => item.accounting_document)
      .map(item => ({ ...item.accounting_document })),
    decision_replay_statuses: decisionReplayStatuses,
    approved_envelope_present: approvedEnvelopePresent,
    spend_evidence_ready: spendEvidenceReady,
    voucher_created: voucherCreated,
    rejected_stage: rejectedStage,
    proposal_revision: proposalRevision,
    terminal_status: terminalStatus,
    terminal_execution_state: terminalExecutionState,
    terminal_execution_phase: terminalExecutionPhase,
    terminal_warnings: terminalWarnings,
    correction_cycle: correctionCycle,
    screen_capture_count: captures.evidence().count,
    screen_capture: captures.evidence()
  };
}

function failure(code, observations = {}) {
  return {
    smoke_schema_version: W80_CA00G7_SCHEMA_VERSION,
    status: "FAIL",
    failure_code: code,
    observations,
    checks: {}
  };
}

function safeCode(error) {
  const value = String(error?.message || "ProtectedMatrixFailed");
  return /^[A-Za-z][A-Za-z0-9_.-]{0,95}$/.test(value)
    ? value
    : "ProtectedMatrixFailed";
}

function assertRedacted(
  evidence,
  environ,
  scenarios = [],
  businessApproverSpecs = []
) {
  const serialized = JSON.stringify(evidence);
  for (const name of [
    ENV.requesterPassword,
    ENV.businessPassword,
    ENV.accountingPassword
  ]) {
    const value = environ[name];
    if (value && serialized.includes(value)) throw new Error("ProtectedMatrixSecretLeak");
  }
  for (const scenario of scenarios) {
    if (scenario.prompt && serialized.includes(scenario.prompt)) {
      throw new Error("ProtectedMatrixPromptLeak");
    }
  }
  for (const spec of businessApproverSpecs) {
    if (spec.password && serialized.includes(spec.password)) {
      throw new Error("ProtectedMatrixSecretLeak");
    }
  }
}

export async function main(output = console.log) {
  const evidence = await runProtectedMatrix();
  output(JSON.stringify(evidence));
  return evidence.status === "PASS" ? 0 : 1;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  process.exitCode = await main();
}
