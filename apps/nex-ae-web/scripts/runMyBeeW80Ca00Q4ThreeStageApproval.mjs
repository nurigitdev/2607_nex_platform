#!/usr/bin/env node
import { pathToFileURL } from "node:url";

import { chromium } from "@playwright/test";

import {
  actorByAlias,
  authenticatedPage,
  capture,
  decide,
  exclusiveMoneyUpperBound,
  fetchJson,
  gotoRoute,
  openProposal,
  proposalParticipation,
  previewAndSubmit,
  profile,
  protectedText,
  required,
  saveReviewedRevision,
  stableUuid,
  waitProposal,
} from "./runMyBeeW80Ca00Q3ProposalReentry.mjs";

const PHASES = new Set(["policy", "approval", "post-restart"]);
const STAGES = ["TEAM_LEAD", "GROUP_LEAD", "CEO"];

function configureSharedEnvironment() {
  const aliases = {
    NEX_MYBEE_W80_CA00Q3_WEB_URL: "NEX_MYBEE_W80_CA00Q4_WEB_URL",
    NEX_MYBEE_W80_CA00Q3_SCREENSHOT_DIR: "NEX_MYBEE_W80_CA00Q4_SCREENSHOT_DIR",
    NEX_MYBEE_W80_CA00Q3_TENANT_ID: "NEX_MYBEE_W80_CA00Q4_TENANT_ID",
  };
  for (const [sharedName, q4Name] of Object.entries(aliases)) {
    process.env[sharedName] = required(q4Name);
  }
}

function proposalActors(value) {
  const scenario = value.scenarios.proposal_three_stage;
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
  const outsiders = value.actors.filter(actor =>
    actor.authority_profiles.includes("BUSINESS_APPROVER") &&
    !approvers.some(approver => approver.alias === actor.alias)
  );
  if (outsiders.length < 1) throw new Error("NonNominatedApproverMissing");
  return {
    requester,
    approvers,
    outsider: outsiders[0],
    ...proposalParticipation(value, scenario),
  };
}

async function policyPhase(browser, value, password) {
  const tenantId = value.tenant.tenant_id;
  const admin = actorByAlias(value, "tenant_admin");
  const scenario = value.scenarios.proposal_three_stage;
  const precedingTier = value.scenarios.proposal_two_stage;
  const policyId = stableUuid("ca00q4-proposal-policy", value.profile_id, tenantId);
  const payload = {
    approval_policy_id: policyId,
    policy_key: "business.proposal.project-expense.three-stage",
    version: 1,
    name: `${value.tenant.display_name} Project 비용 품의 3단 결재`,
    approval_domain: "BUSINESS_FORMAL",
    minimum_amount: exclusiveMoneyUpperBound(precedingTier.amount),
    maximum_amount: exclusiveMoneyUpperBound(scenario.amount),
    transaction_type: required("NEX_MYBEE_W80_CA00Q4_TRANSACTION_TYPE"),
    status: "ACTIVE",
    effective_from: `${new Date().toISOString().slice(0, 10)}T00:00:00Z`,
    stages: [
      ...STAGES.map(positionType => ({
        position_type: positionType,
        quorum_count: 1,
        separation_policy: "REQUESTER_EXCLUDED",
      })),
      {
        line_type: "CONSENT",
        routing_mode: "AUTHORITY_ROLE",
        authority_role: proposalParticipation(value, scenario).authorityRole,
        quorum_count: 1,
        separation_policy: "REQUESTER_EXCLUDED",
      },
    ],
  };
  const { context, page } = await authenticatedPage(browser, admin.employee_id, password);
  try {
    const path = `/ae-api/api/v1/administration/tenants/${tenantId}/approval-policies`;
    const created = await fetchJson(page, path, {
      method: "POST",
      body: JSON.stringify(payload),
    });
    const replay = await fetchJson(page, path, {
      method: "POST",
      body: JSON.stringify(payload),
    });
    if (
      created.status !== 200 || replay.status !== 200 ||
      created.body?.replay !== false || replay.body?.replay !== true
    ) {
      throw new Error(`ThreeStagePolicyRegistrationFailed:${created.status}:${replay.status}`);
    }
    return {
      status: "PASS",
      policy_id: policyId,
      policy_hash: created.body.policy_hash,
      stage_count: STAGES.length + 1,
      approval_stage_count: STAGES.length,
      consent_stage_count: 1,
      stage_types: STAGES,
      replay: true,
      screenshots: [await capture(page, "20-three-stage-policy-registered.png")],
    };
  } finally {
    await context.close();
  }
}

async function matchingGates(page, title) {
  const result = await fetchJson(page, "/ae-api/api/v1/approval-gates?limit=100");
  if (result.status !== 200 || !Array.isArray(result.body?.gates)) {
    throw new Error(`ApprovalInboxUnavailable:${result.status}`);
  }
  return result.body.gates.filter(gate => gate.title === title);
}

async function matchingGatesOrDenied(page, title) {
  const result = await fetchJson(page, "/ae-api/api/v1/approval-gates?limit=100");
  if (result.status === 403) return { status: 403, gates: [] };
  if (result.status !== 200 || !Array.isArray(result.body?.gates)) {
    throw new Error(`ApprovalInboxUnexpected:${result.status}`);
  }
  return {
    status: 200,
    gates: result.body.gates.filter(gate => gate.title === title),
  };
}

async function waitForMatchingGate(page, title, expectedCount) {
  const deadline = Date.now() + 180_000;
  while (Date.now() < deadline) {
    const gates = await matchingGates(page, title);
    if (gates.length === expectedCount) return gates;
    await page.waitForTimeout(500);
  }
  throw new Error(`ApprovalGateCountTimeout:${expectedCount}`);
}

function decisionRequest() {
  return {
    schema_version: "wc_approval_decision_request.v1",
    decision: "APPROVE",
    decision_comment: null,
    correlation_id: null,
    causation_id: null,
  };
}

async function deniedDecision(page, gateId) {
  const detail = await fetchJson(page, `/ae-api/api/v1/approval-gates/${gateId}`);
  const decision = await fetchJson(
    page,
    `/ae-api/api/v1/approval-gates/${gateId}/decisions`,
    { method: "POST", body: JSON.stringify(decisionRequest()) }
  );
  if (![403, 404].includes(detail.status) || ![403, 404].includes(decision.status)) {
    throw new Error(`UnauthorizedApprovalNotDenied:${detail.status}:${decision.status}`);
  }
  return { detail_status: detail.status, decision_status: decision.status };
}

async function negativeAuthorityMatrix(browser, value, password, title) {
  const { requester, approvers, outsider } = proposalActors(value);
  const active = await authenticatedPage(browser, approvers[0].employee_id, password);
  let gateId;
  try {
    const gates = await waitForMatchingGate(active.page, title, 1);
    gateId = gates[0].gate_id;
  } finally {
    await active.context.close();
  }

  const requesterSession = await authenticatedPage(browser, requester.employee_id, password);
  let selfApproval;
  let requesterInboxStatus;
  try {
    const requesterView = await matchingGatesOrDenied(requesterSession.page, title);
    requesterInboxStatus = requesterView.status;
    if (requesterView.gates.length !== 0) {
      throw new Error("RequesterApprovalGateVisible");
    }
    selfApproval = await deniedDecision(requesterSession.page, gateId);
    await gotoRoute(requesterSession.page, "/proposals");
    await openProposal(requesterSession.page, title);
  } finally {
    await requesterSession.context.close();
  }

  const outsiderSession = await authenticatedPage(browser, outsider.employee_id, password);
  let outsiderApproval;
  try {
    if ((await matchingGates(outsiderSession.page, title)).length !== 0) {
      throw new Error("NonNominatedApprovalGateVisible");
    }
    outsiderApproval = await deniedDecision(outsiderSession.page, gateId);
  } finally {
    await outsiderSession.context.close();
  }

  const inactiveStages = [];
  for (const approver of approvers.slice(1)) {
    const session = await authenticatedPage(browser, approver.employee_id, password);
    try {
      inactiveStages.push({
        actor_alias: approver.alias,
        visible_gate_count: (await matchingGates(session.page, title)).length,
      });
    } finally {
      await session.context.close();
    }
  }
  if (inactiveStages.some(item => item.visible_gate_count !== 0)) {
    throw new Error("LaterApprovalStageActivatedEarly");
  }
  return {
    requester_inbox_status: requesterInboxStatus,
    self_approval_denied: selfApproval,
    non_nominated_authority_denied: outsiderApproval,
    inactive_later_stages: inactiveStages,
    active_gate_id: gateId,
  };
}

async function approvalPhase(browser, value, password) {
  const { requester, approvers, consentActor, referenceActors } = proposalActors(value);
  const scenario = value.scenarios.proposal_three_stage;
  const proposalId = stableUuid(
    "ca00q4-proposal",
    value.profile_id,
    required("NEX_MYBEE_W80_CA00Q4_PROJECT_ID")
  );
  const screenshots = [];
  const requesterSession = await authenticatedPage(browser, requester.employee_id, password);
  let submitted;
  let submissionReceipt;
  try {
    const command = {
      proposal_id: proposalId,
      revision_id: stableUuid("ca00q4-proposal-revision", proposalId, "1"),
      company_id: required("NEX_MYBEE_W80_CA00Q4_COMPANY_ID"),
      document_type: "EXPENSE_PROPOSAL",
      work_code: required("NEX_MYBEE_W80_CA00Q4_WORK_CODE"),
      title: scenario.title,
      purpose: scenario.content,
      business_justification: scenario.content,
      transaction_type: required("NEX_MYBEE_W80_CA00Q4_TRANSACTION_TYPE"),
      requested_amount: scenario.amount,
      original_currency: scenario.currency,
      valid_from: `${value.scenarios.project.start_date}T00:00:00Z`,
      valid_until: `${value.scenarios.project.end_date}T23:59:59Z`,
      scope_type: "PROJECT",
      project_ids: [required("NEX_MYBEE_W80_CA00Q4_PROJECT_ID")],
      project_codes: [required("NEX_MYBEE_W80_CA00Q4_PROJECT_CODE")],
      attachment_manifest: [],
    };
    const created = await fetchJson(requesterSession.page, "/ae-api/api/v1/business-proposals", {
      method: "POST",
      body: JSON.stringify(command),
    });
    if (created.status !== 201 || created.body?.state !== "DRAFT") {
      throw new Error(`ThreeStageProposalDraftCreateFailed:${created.status}`);
    }
    const reviewed = await saveReviewedRevision(
      requesterSession.page,
      scenario.title,
      `${scenario.content}\n\n고권한 품의의 예산 근거와 Project 범위를 검토했습니다.`,
      `${scenario.attachment_fixture_aliases[0]}.pdf`
    );
    screenshots.push(await capture(requesterSession.page, "21-three-stage-proposal-reviewed.png"));
    submissionReceipt = await previewAndSubmit(requesterSession.page, reviewed, approvers, {
      consentActor,
      consentMode: "DIRECT",
      referenceActors,
    });
    submitted = await waitProposal(requesterSession.page, proposalId, "SUBMITTED");
    screenshots.push(await capture(requesterSession.page, "22-three-stage-proposal-submitted.png"));
  } finally {
    await requesterSession.context.close();
  }

  const negative = await negativeAuthorityMatrix(browser, value, password, scenario.title);
  const decisions = [];
  for (let index = 0; index < approvers.length; index += 1) {
    const activeSession = await authenticatedPage(browser, approvers[index].employee_id, password);
    try {
      await waitForMatchingGate(activeSession.page, scenario.title, 1);
    } finally {
      await activeSession.context.close();
    }
    const decision = await decide(
      browser,
      approvers[index],
      password,
      scenario.title,
      "APPROVE",
      "",
      `23-three-stage-${index + 1}-approved.png`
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
    "23-three-stage-consent-approved.png",
  );
  decisions.push(consentDecision);
  screenshots.push(consentDecision.screenshot);

  const finalSession = await authenticatedPage(browser, requester.employee_id, password);
  try {
    const approved = await waitProposal(finalSession.page, proposalId, "APPROVED");
    if (!approved.approved_envelope_id) throw new Error("ThreeStageApprovedEnvelopeMissing");
    await openProposal(finalSession.page, scenario.title);
    screenshots.push(await capture(finalSession.page, "24-three-stage-proposal-approved.png"));
    return {
      status: "PASS",
      proposal_id: proposalId,
      title: scenario.title,
      submitted_revision: submitted.current_revision_no,
      approval_case_id: submitted.approval_case_id,
      approved_envelope_id: approved.approved_envelope_id,
      stage_count: approvers.length + 1,
      approval_stage_count: approvers.length,
      consent_stage_count: 1,
      line_revision_id: submissionReceipt.line_revision_id,
      reference_delivery_count: submissionReceipt.reference_delivery_count,
      stage_types: STAGES,
      decisions: decisions.map(item => ({
        actor_alias: item.actor_alias,
        replay_status: item.replay_status,
      })),
      negative_authority_matrix: negative,
      screenshots,
    };
  } finally {
    await finalSession.context.close();
  }
}

async function postRestartPhase(browser, value, password) {
  const { requester } = proposalActors(value);
  const proposalId = required("NEX_MYBEE_W80_CA00Q4_PROPOSAL_ID");
  const { context, page } = await authenticatedPage(browser, requester.employee_id, password);
  try {
    const approved = await waitProposal(page, proposalId, "APPROVED");
    await openProposal(page, approved.current_revision.title);
    return {
      status: "PASS",
      proposal_id: proposalId,
      current_revision: approved.current_revision_no,
      approved_envelope_id: approved.approved_envelope_id,
      screenshots: [await capture(page, "25-three-stage-post-restart.png")],
    };
  } finally {
    await context.close();
  }
}

export async function run() {
  configureSharedEnvironment();
  const phase = required("NEX_MYBEE_W80_CA00Q4_PHASE");
  if (!PHASES.has(phase)) throw new Error(`UnsupportedPhase:${phase}`);
  const value = await profile();
  const password = await protectedText("NEX_MYBEE_LIVE_INITIAL_PASSWORD_FILE");
  const executablePath = String(process.env.NEX_PLAYWRIGHT_CHROMIUM_EXECUTABLE ?? "").trim();
  const browser = await chromium.launch({
    headless: true,
    args: ["--host-resolver-rules=MAP ae.nex-staging.test 127.0.0.1"],
    ...(executablePath ? { executablePath } : {}),
  });
  try {
    const result = phase === "policy"
      ? await policyPhase(browser, value, password)
      : phase === "approval"
        ? await approvalPhase(browser, value, password)
        : await postRestartPhase(browser, value, password);
    return {
      schema_version: "mybee_w80_ca00q4_three_stage_approval_browser.v1",
      phase,
      ...result,
      secret_included: false,
      contact_values_included: false,
    };
  } finally {
    await browser.close();
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  try {
    console.log(JSON.stringify(await run()));
  } catch (error) {
    const diagnostic = error instanceof Error
      ? `${error.message}|${error.stack ?? ""}`
      : "UnknownError";
    console.log(JSON.stringify({
      schema_version: "mybee_w80_ca00q4_three_stage_approval_browser.v1",
      status: "FAIL",
      failure_code: diagnostic.replace(/[^A-Za-z0-9_./:|()-]/g, "_").slice(0, 768),
      secret_included: false,
      contact_values_included: false,
    }));
    process.exitCode = 1;
  }
}
