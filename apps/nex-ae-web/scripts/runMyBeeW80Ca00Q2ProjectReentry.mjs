#!/usr/bin/env node
import { createHash } from "node:crypto";
import { chmod, mkdir, readFile } from "node:fs/promises";
import { resolve } from "node:path";

import { chromium } from "@playwright/test";

import { login } from "./runMyBeeW70CpM1ProductGoldenJourney.mjs";

const PHASES = new Set(["policy", "project", "budget-detail", "budget-amendment", "post-restart"]);
const POSITION_ORDER = new Map([
  ["PART_LEAD", 1],
  ["TEAM_LEAD", 2],
  ["GROUP_LEAD", 3],
  ["CEO", 4]
]);

function required(name) {
  const value = String(process.env[name] ?? "").trim();
  if (!value) throw new Error(`MissingEnvironment:${name}`);
  return value;
}

function decisionGateTimeoutMs() {
  const seconds = Number.parseInt(
    String(process.env.NEX_MYBEE_W80_CA00Q2_DECISION_GATE_TIMEOUT_SECONDS ?? "180"),
    10
  );
  if (!Number.isInteger(seconds) || seconds < 5 || seconds > 600) {
    throw new Error("InvalidDecisionGateTimeout");
  }
  return seconds * 1000;
}

function initialBudgetMode(project) {
  const mode = String(
    process.env.NEX_MYBEE_W80_CA00Q2_BUDGET_MODE ??
    project.budget_intent?.mode ??
    "ACCOUNT_DETAILED"
  ).trim().toUpperCase();
  if (!["ROUGH", "ACCOUNT_DETAILED"].includes(mode)) throw new Error("InvalidInitialBudgetMode");
  return mode;
}

function initialBudgetAmount(project) {
  const value = String(
    process.env.NEX_MYBEE_W80_CA00Q2_BUDGET_AMOUNT ??
    project.budget_intent?.total_amount ??
    "1000000"
  ).trim();
  if (!/^\d{1,16}(?:\.\d{1,4})?$/.test(value) || Number(value) <= 0) throw new Error("InvalidInitialBudgetAmount");
  return value;
}

function selectedActors(value, selector) {
  let actors;
  if (selector.selector_type === "ACTOR_ALIAS") {
    actors = [actorByAlias(value, selector.selector_value)];
  } else if (selector.selector_type === "POSITION_TYPE") {
    actors = value.actors.filter(actor => actor.position_type === selector.selector_value);
  } else if (selector.selector_type === "AUTHORITY_PROFILE") {
    actors = value.actors.filter(actor => actor.authority_profiles.includes(selector.selector_value));
  } else {
    throw new Error(`ParticipantSelectorTypeUnsupported:${selector.selector_type}`);
  }
  if (actors.length === 0) throw new Error(`ParticipantSelectorUnresolved:${selector.selector_value}`);
  return [...actors].sort((left, right) => left.employee_id.localeCompare(right.employee_id));
}

function projectReferenceActors(value) {
  const project = value.scenarios.project;
  const selectors = project.participation_lines?.reference ?? [];
  const owner = actorByAlias(value, project.owner_alias);
  const bySubject = new Map();
  for (const selector of selectors) {
    for (const actor of selectedActors(value, selector)) {
      if (actor.employee_id === owner.employee_id) throw new Error("ProjectReferenceIncludesApplicant");
      bySubject.set(actor.employee_id, actor);
    }
  }
  const result = [...bySubject.values()];
  if (result.length > 5) throw new Error("ProjectReferenceLimitExceeded");
  return result;
}

async function protectedText(name) {
  return (await readFile(required(name), "utf8")).replace(/[\r\n]+$/u, "");
}

async function profile() {
  return JSON.parse(await protectedText("NEX_MYBEE_LIVE_PROFILE_FILE"));
}

function actorByAlias(value, alias) {
  const actor = value.actors.find(item => item.alias === alias);
  if (!actor) throw new Error(`ProfileActorMissing:${alias}`);
  return actor;
}

function projectCommittee(value) {
  const project = value.scenarios.project;
  const manager = actorByAlias(value, project.manager_alias);
  const organizations = new Map(value.organizations.map(item => [item.alias, item]));
  const ancestry = new Set();
  let alias = manager.organization_alias;
  while (alias) {
    if (ancestry.has(alias)) throw new Error("OrganizationHierarchyCycle");
    ancestry.add(alias);
    alias = organizations.get(alias)?.parent_alias ?? null;
  }
  const selectors = project.participation_lines?.approval;
  const admitted = Array.isArray(selectors)
    ? selectors.map(selector => {
      if (selector.selector_type === "AUTHORITY_PROFILE") {
        throw new Error("ProjectApprovalAuthorityProfileSelectorUnsupported");
      }
      const candidates = selectedActors(value, selector)
        .filter(actor => actor.authority_profiles.includes("PROJECT_COMMITTEE_APPROVER"))
        .filter(actor => ancestry.has(actor.organization_alias))
        .filter(actor => POSITION_ORDER.has(actor.position_type));
      if (candidates.length !== 1) throw new Error(`ProjectApprovalSelectorAmbiguous:${selector.selector_value}`);
      return candidates[0];
    })
    : value.actors
      .filter(actor => actor.authority_profiles.includes("PROJECT_COMMITTEE_APPROVER"))
      .filter(actor => ancestry.has(actor.organization_alias))
      .filter(actor => POSITION_ORDER.has(actor.position_type))
      .sort((left, right) => POSITION_ORDER.get(left.position_type) - POSITION_ORDER.get(right.position_type));
  const positions = new Set();
  const stages = admitted.filter(actor => {
    if (positions.has(actor.position_type)) return false;
    positions.add(actor.position_type);
    return true;
  });
  if (stages.length < 1 || stages.length > 5) throw new Error("ProjectCommitteeStageSetInvalid");
  return stages;
}

function projectFinanceApprovers(value) {
  const actors = value.actors
    .filter(actor => actor.authority_profiles.includes("ACCOUNTING_APPROVER"))
    .sort((left, right) => left.employee_id.localeCompare(right.employee_id));
  if (actors.length < 1) throw new Error("ProjectFinanceApproverUnavailable");
  return actors;
}

function projectConsentStages(value) {
  const selectors = value.scenarios.project.participation_lines?.consent;
  if (!Array.isArray(selectors)) {
    return [{ authorityRole: "finance_approver", actor: projectFinanceApprovers(value)[0] }];
  }
  const roleByProfile = new Map([
    ["FINANCE_CONSENTER", "finance_approver"],
    ["ACCOUNTING_APPROVER", "finance_approver"]
  ]);
  const roles = new Set();
  return selectors.map(selector => {
    if (selector.selector_type !== "AUTHORITY_PROFILE") {
      throw new Error("ProjectConsentSelectorMustUseAuthorityProfile");
    }
    const authorityRole = roleByProfile.get(selector.selector_value);
    if (!authorityRole || roles.has(authorityRole)) {
      throw new Error(`ProjectConsentAuthorityUnsupported:${selector.selector_value}`);
    }
    const candidates = selectedActors(value, selector);
    roles.add(authorityRole);
    return { authorityRole, actor: candidates[0], eligibleActorCount: candidates.length };
  });
}

function stableUuid(domain, ...values) {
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

async function capture(page, name) {
  const directory = resolve(required("NEX_MYBEE_W80_CA00Q2_SCREENSHOT_DIR"));
  await mkdir(directory, { recursive: true, mode: 0o700 });
  await chmod(directory, 0o700);
  const target = resolve(directory, name);
  await page.evaluate(() => {
    const active = document.activeElement;
    if (active instanceof HTMLElement) active.blur();
  });
  const skip = page.getByRole("link", { name: "본문으로 건너뛰기", exact: true });
  if (await skip.count() > 0 && await skip.isVisible()) throw new Error("SkipLinkVisibleDuringCapture");
  await page.screenshot({ path: target, fullPage: true, animations: "disabled" });
  await chmod(target, 0o600);
  return target;
}

async function fetchJson(page, path, options = {}) {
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

async function authenticatedPage(browser, employeeId, password) {
  const context = await browser.newContext({
    ignoreHTTPSErrors: true,
    viewport: { width: 1440, height: 1050 }
  });
  const page = await context.newPage();
  await page.goto(required("NEX_MYBEE_W80_CA00Q2_WEB_URL"), {
    waitUntil: "domcontentloaded",
    timeout: 60_000
  });
  await login(page, {
    tenantId: required("NEX_MYBEE_W80_CA00Q2_TENANT_ID"),
    employeeId,
    password,
    timeout: 60_000
  });
  return { context, page };
}

async function openProjectApplications(page) {
  await page.getByRole("button", { name: "Project", exact: true }).click();
  await page.getByRole("link", { name: "Project 신청", exact: true }).click();
  await page.getByRole("heading", { name: "Project 신청", exact: true }).waitFor();
}

async function openApprovalInbox(page) {
  await page.getByRole("button", { name: "전자결재", exact: true }).click();
  await page.getByRole("link", { name: "승인함", exact: true }).click();
  await page.getByRole("heading", { name: "승인함", exact: true }).waitFor();
}

async function openProjectBudgets(page) {
  await page.getByRole("button", { name: "Project", exact: true }).click();
  await page.getByRole("link", { name: "Project 예산", exact: true }).click();
  await page.getByRole("heading", { name: "Project 예산", exact: true }).waitFor();
}

async function bindProjectManagerCapability(page, value) {
  const tenantId = value.tenant.tenant_id;
  const project = value.scenarios.project;
  const manager = actorByAlias(value, project.manager_alias);
  const owner = actorByAlias(value, project.owner_alias);
  const roleId = "project-manager";
  const groupId = "project-managers";
  const scope = "project:work-code:approve";
  const requests = [
    [
      `/ae-api/api/v1/administration/tenants/${tenantId}/authorization/roles/${roleId}`,
      {
        command_id: crypto.randomUUID(),
        display_name: "Project Manager Capability",
        status: "ACTIVE",
        scopes: [scope],
        metadata: {}
      }
    ],
    [
      `/ae-api/api/v1/administration/tenants/${tenantId}/authorization/groups/${groupId}`,
      {
        command_id: crypto.randomUUID(),
        display_name: "Project Managers",
        status: "ACTIVE",
        metadata: {}
      }
    ],
    [
      `/ae-api/api/v1/administration/tenants/${tenantId}/authorization/groups/${groupId}/members/${encodeURIComponent(manager.employee_id)}`,
      {
        command_id: crypto.randomUUID(),
        status: "ACTIVE",
        expected_revision: 0
      }
    ],
    [
      `/ae-api/api/v1/administration/tenants/${tenantId}/authorization/groups/${groupId}/roles/${roleId}`,
      {
        command_id: crypto.randomUUID(),
        status: "ACTIVE",
        expected_revision: 0
      }
    ]
  ];
  for (const [path, body] of requests) {
    const response = await fetchJson(page, path, {
      method: "PUT",
      body: JSON.stringify(body)
    });
    if (response.status !== 200) {
      throw new Error(`ProjectManagerCapabilityBindingFailed:${response.status}`);
    }
  }
  const managerAuthority = await fetchJson(
    page,
    `/ae-api/api/v1/administration/tenants/${tenantId}/authorization/subjects/${encodeURIComponent(manager.employee_id)}/effective-authorization`
  );
  const managerScopes = managerAuthority.body?.authorization?.scopes;
  if (
    managerAuthority.status !== 200 ||
    !Array.isArray(managerScopes) ||
    !managerScopes.includes(scope)
  ) {
    throw new Error("ProjectManagerCapabilityUnavailable");
  }
  if (owner.employee_id !== manager.employee_id) {
    const ownerAuthority = await fetchJson(
      page,
      `/ae-api/api/v1/administration/tenants/${tenantId}/authorization/subjects/${encodeURIComponent(owner.employee_id)}/effective-authorization`
    );
    const ownerScopes = ownerAuthority.body?.authorization?.scopes;
    if (
      ownerAuthority.status !== 200 ||
      !Array.isArray(ownerScopes) ||
      ownerScopes.includes(scope)
    ) {
      throw new Error("ProjectManagerCapabilityIsolationFailed");
    }
  }
  return createHash("sha256")
    .update(JSON.stringify({ group_id: groupId, role_id: roleId, scope }), "utf8")
    .digest("hex");
}

async function policyPhase(browser, value, password) {
  const tenantId = value.tenant.tenant_id;
  const admin = actorByAlias(value, "tenant_admin");
  const committee = projectCommittee(value);
  const consentStages = projectConsentStages(value);
  const policyId = stableUuid("ca00q2-project-policy", value.profile_id, tenantId);
  const payload = {
    approval_policy_id: policyId,
    policy_key: "project.application.committee",
    version: 1,
    name: `${value.tenant.display_name} Project 승인위원회`,
    approval_domain: "BUSINESS_FORMAL",
    transaction_type: "PROJECT_APPLICATION",
    status: "ACTIVE",
    effective_from: `${new Date().toISOString().slice(0, 10)}T00:00:00Z`,
    stages: [...consentStages.map((stage, index) => ({
      line_type: "CONSENT",
      line_order: index + 1,
      quorum_count: 1,
      separation_policy: "REQUESTER_EXCLUDED",
      routing_mode: "AUTHORITY_ROLE",
      authority_role: stage.authorityRole
    })), ...committee.map((actor, index) => ({
      line_type: "APPROVAL",
      line_order: index + 1,
      position_type: actor.position_type,
      quorum_count: 1,
      separation_policy: "REQUESTER_EXCLUDED",
      routing_mode: "ORGANIZATION_LADDER"
    }))]
  };
  const { context, page } = await authenticatedPage(browser, admin.employee_id, password);
  try {
    const projectManagerCapabilityHash = await bindProjectManagerCapability(page, value);
    const path = `/ae-api/api/v1/administration/tenants/${tenantId}/approval-policies`;
    const created = await fetchJson(page, path, { method: "POST", body: JSON.stringify(payload) });
    const replay = await fetchJson(page, path, { method: "POST", body: JSON.stringify(payload) });
    if (created.status !== 200 || replay.status !== 200 || created.body?.replay !== false || replay.body?.replay !== true) {
      throw new Error(`ProjectPolicyRegistrationFailed:${created.status}:${replay.status}`);
    }
    if (created.body?.policy_hash !== replay.body?.policy_hash) throw new Error("ProjectPolicyReplayDrift");
    return {
      status: "PASS",
      policy_id: policyId,
      policy_hash: created.body.policy_hash,
      project_manager_capability_hash: `sha256:${projectManagerCapabilityHash}`,
      project_manager_capability_isolated: true,
      stages: [
        ...consentStages.map(stage => ({ authority_role: stage.authorityRole, routing_mode: "AUTHORITY_ROLE", eligible_actor_count: stage.eligibleActorCount ?? 1 })),
        ...committee.map(actor => ({ alias: actor.alias, position_type: actor.position_type, routing_mode: "ORGANIZATION_LADDER" }))
      ],
      replay: true,
      screenshots: [await capture(page, "01-project-policy-registered.png")]
    };
  } finally {
    await context.close();
  }
}

async function createDraft(page, value) {
  const project = value.scenarios.project;
  const owner = actorByAlias(value, project.owner_alias);
  const manager = actorByAlias(value, project.manager_alias);
  await openProjectApplications(page);
  await page.getByRole("button", { name: "신청서 작성", exact: true }).click();
  await page.getByLabel("Project 이름").fill(project.name);
  if (await page.getByLabel("Project Owner 계정").inputValue() !== owner.employee_id) {
    throw new Error("ProjectOwnerAuthorityDefaultMismatch");
  }
  await page.getByLabel("목적 유형").selectOption(project.purpose_type);
  await page.getByLabel("Project Manager").selectOption(manager.employee_id);
  await page.getByLabel("시작일").fill(project.start_date.replaceAll("-", "/"));
  await page.getByLabel("종료일").fill(project.end_date.replaceAll("-", "/"));
  await page.getByLabel("통화").selectOption(project.currency);
  await page.getByLabel("Project 개요").fill(project.overview);
  const budgetMode = initialBudgetMode(project);
  await page.getByLabel("예산 작성 방식").selectOption(budgetMode);
  const postingPolicy = project.budget_intent?.posting_policy ?? null;
  if (postingPolicy !== null) {
    await page.getByLabel("예산 집행 정책").selectOption(postingPolicy);
  }
  await page.getByLabel(/예산 산정 근거/).fill(project.budget_intent?.rationale ?? "Project 심의 대상 초기 예산");
  const budgetAccountCodes = [];
  if (budgetMode === "ROUGH") {
    await page.getByLabel(new RegExp(`예산 총액 \\(${project.currency}\\)`)).fill(initialBudgetAmount(project));
  } else {
    const profileLines = project.budget_intent?.account_lines ?? [];
    const lines = profileLines.length > 0
      ? profileLines
      : [{ account_code: null, amount: initialBudgetAmount(project), rationale: "Project 실행을 위한 초기 계정별 예산" }];
    for (let index = 0; index < lines.length; index += 1) {
      await page.getByRole("button", { name: "계정과목 추가", exact: true }).click();
      const selector = page.getByLabel(new RegExp(`계정과목 ${index + 1}`));
      await selector.locator("option").nth(1).waitFor({ state: "attached", timeout: 60_000 });
      const accountCode = lines[index].account_code ?? await selector.locator("option").nth(1).getAttribute("value");
      if (!accountCode) throw new Error("InitialBudgetAccountUnavailable");
      await selector.selectOption(accountCode);
      budgetAccountCodes.push(accountCode);
      await page.getByLabel(new RegExp(`^금액 \\(${project.currency}\\)`)).nth(index).fill(String(lines[index].amount));
      if (lines[index].partition_intent !== undefined && lines[index].partition_intent !== null) {
        await page.getByLabel(`예산 사용처 ${index + 1}`).selectOption(lines[index].partition_intent);
      }
      await page.getByLabel(/^라인 근거/).nth(index).fill(lines[index].rationale);
    }
  }
  for (const alias of project.member_aliases.filter(item => ![project.owner_alias, project.manager_alias].includes(item))) {
    await page.getByRole("button", { name: "멤버 추가", exact: true }).click();
    await page.getByLabel("사용자").last().selectOption(actorByAlias(value, alias).employee_id);
  }
  const referenceActors = projectReferenceActors(value);
  for (let index = 0; index < referenceActors.length; index += 1) {
    await page.getByRole("button", { name: "참조자 추가", exact: true }).click();
    await page.getByLabel(new RegExp(`^참조자 ${index + 1}`)).selectOption(referenceActors[index].employee_id);
  }
  const responsePromise = page.waitForResponse(response =>
    response.request().method() === "POST" &&
    new URL(response.url()).pathname.endsWith("/api/v1/project-applications")
  );
  await page.getByRole("button", { name: "DRAFT 저장", exact: true }).click();
  const response = await responsePromise;
  const body = await response.json().catch(() => ({}));
  if (!response.ok()) {
    const diagnostic = String(body.error_code ?? body.detail ?? "unknown")
      .replaceAll(/[^A-Za-z0-9_.:-]/g, "_")
      .slice(0, 160);
    throw new Error(`ProjectDraftCreateFailed:${response.status()}:${diagnostic}`);
  }
  const code = body.project_request_code;
  if (!/^[A-Z0-9]{4}R[0-9]{6}$/.test(code)) throw new Error("ProjectRequestCodeInvalid");
  const row = page.locator("tbody tr").filter({ hasText: project.name }).first();
  await row.waitFor();
  await row.getByRole("button", { name: "수정", exact: true }).click();
  const fixtureAlias = project.attachment_fixture_aliases[0] ?? "project-evidence";
  const attachmentName = `${fixtureAlias}.pdf`;
  await page.getByLabel("첨부파일 선택").setInputFiles({
    name: attachmentName,
    mimeType: "application/pdf",
    buffer: Buffer.from(`%PDF-1.4\n% ${fixtureAlias}\n%%EOF\n`)
  });
  const revisePromise = page.waitForResponse(candidate =>
    candidate.request().method() === "PATCH" &&
    new URL(candidate.url()).pathname.endsWith(`/api/v1/project-applications/${code}`)
  );
  await page.getByRole("button", { name: "DRAFT 저장", exact: true }).click();
  const revised = await revisePromise;
  if (!revised.ok()) throw new Error(`ProjectAttachmentSaveFailed:${revised.status()}`);
  await page.getByText(attachmentName, { exact: true }).waitFor();
  return {
    code,
    attachmentName,
    budgetMode,
    postingPolicy,
    budgetAccountCode: budgetAccountCodes[0] ?? null,
    budgetAccountCodes,
    budgetAmount: initialBudgetAmount(project),
    referenceSubjectIds: referenceActors.map(actor => actor.employee_id)
  };
}

async function submitForApproval(page, projectName) {
  await page.getByRole("button", { name: "닫기", exact: true }).click().catch(() => null);
  const row = page.locator("tbody tr").filter({ hasText: projectName }).first();
  const receiptPromise = page.waitForResponse(response =>
    response.request().method() === "POST" && response.url().endsWith(":request-approval")
  );
  await row.getByRole("button", { name: "결재 상신", exact: true }).click();
  const receiptResponse = await receiptPromise;
  const receipt = await receiptResponse.json().catch(() => ({}));
  if (!receiptResponse.ok()) {
    const errorCode = String(receipt.error_code ?? "unknown")
      .replaceAll(/[^A-Za-z0-9_.:-]/g, "_")
      .slice(0, 96);
    const detail = String(receipt.detail ?? "unknown")
      .replaceAll(/[^A-Za-z0-9_.:-]/g, "_")
      .slice(0, 160);
    throw new Error(`ProjectApprovalRequestFailed:${receiptResponse.status()}:${errorCode}:${detail}`);
  }
  if (!receipt.approval_case_id || !Number.isInteger(receipt.application_revision)) {
    throw new Error("ProjectApprovalLineageMissing");
  }
  await row.getByText("결재 진행", { exact: true }).waitFor();
  return receipt;
}

function requireProjectApprovalLine(receipt, { approvalCount, consentCount, referenceSubjectIds }) {
  const line = receipt.approval_line_summary;
  if (
    line?.counts?.approval !== approvalCount ||
    line?.counts?.consent !== consentCount ||
    line?.counts?.reference !== referenceSubjectIds.length
  ) {
    throw new Error(`ProjectApprovalLineCountsMismatch:actual=${JSON.stringify(line?.counts ?? null)}:expected=${JSON.stringify({ approval: approvalCount, consent: consentCount, reference: referenceSubjectIds.length })}`);
  }
  const references = [...(line?.reference_subject_ids ?? [])].sort();
  if (JSON.stringify(references) !== JSON.stringify([...referenceSubjectIds].sort())) {
    throw new Error("ProjectApprovalReferenceLineMismatch");
  }
  if (line?.reference_delivery_count !== referenceSubjectIds.length) {
    throw new Error("ProjectReferencePublicationMismatch");
  }
}

async function decide(browser, actor, password, projectName, action, reason, screenshotName) {
  const { context, page } = await authenticatedPage(browser, actor.employee_id, password);
  try {
    await openApprovalInbox(page);
    const deadline = Date.now() + decisionGateTimeoutMs();
    let item = page.getByRole("button").filter({ hasText: projectName }).first();
    while (Date.now() < deadline && await item.count() === 0) {
      await page.getByRole("button", { name: "새로고침", exact: true }).click();
      await page.waitForTimeout(500);
      item = page.getByRole("button").filter({ hasText: projectName }).first();
    }
    if (await item.count() === 0) throw new Error(`ProjectDecisionGateUnavailable:${actor.alias}`);
    await item.click();
    await page.getByRole("heading", { name: "Project 신청 내용", exact: true }).waitFor();
    const claim = page.getByRole("button", { name: "담당하기", exact: true });
    if (await claim.isVisible().catch(() => false)) {
      await claim.click();
      await page.getByText("이 요청은 현재 계정에 배정되었습니다. 승인 또는 반려를 결정해 주세요.", { exact: true }).waitFor();
    }
    if (action === "REJECT") {
      await page.getByLabel(/반려 사유/).fill(reason);
      await page.getByRole("button", { name: "반려", exact: true }).click();
      await page.getByRole("alertdialog").waitFor();
      await page.getByRole("button", { name: "반려 확정", exact: true }).click();
      await page.getByText("반려됨", { exact: true }).waitFor();
    } else {
      await page.getByRole("button", { name: "승인", exact: true }).click();
      await page.getByRole("alertdialog", { name: "이 요청을 승인하시겠습니까?" }).waitFor();
      await page.getByRole("button", { name: "승인 확정", exact: true }).click();
    }
    await page.getByRole("heading", { name: "결정이 기록되었습니다" }).waitFor();
    return await capture(page, screenshotName);
  } finally {
    await context.close();
  }
}

async function projectPhase(browser, value, password) {
  const project = value.scenarios.project;
  const owner = actorByAlias(value, project.owner_alias);
  const committee = projectCommittee(value);
  const consentStages = projectConsentStages(value);
  const screenshots = [];
  const ownerSession = await authenticatedPage(browser, owner.employee_id, password);
  let draft;
  let firstReceipt;
  try {
    draft = await createDraft(ownerSession.page, value);
    screenshots.push(await capture(ownerSession.page, "02-project-initial-draft.png"));
    firstReceipt = await submitForApproval(ownerSession.page, project.name);
    requireProjectApprovalLine(firstReceipt, {
      approvalCount: committee.length,
      consentCount: consentStages.length,
      referenceSubjectIds: draft.referenceSubjectIds
    });
    if (firstReceipt.application_revision < 1) throw new Error("ProjectFirstRevisionMismatch");
    screenshots.push(await capture(ownerSession.page, "03-project-initial-submitted.png"));
  } finally {
    await ownerSession.context.close();
  }

  const rejectionReason = `${project.name} 범위와 증적을 보완해 주세요.`;
  for (let index = 0; index < consentStages.length; index += 1) {
    screenshots.push(await decide(
      browser, consentStages[index].actor, password, project.name, "APPROVE", "",
      `04-project-initial-consent-${index + 1}-approved.png`
    ));
  }
  screenshots.push(await decide(
    browser, committee[0], password, project.name, "REJECT", rejectionReason,
    "05-project-initial-rejected.png"
  ));

  const correction = await authenticatedPage(browser, owner.employee_id, password);
  let secondReceipt;
  try {
    await openProjectApplications(correction.page);
    const deadline = Date.now() + 180_000;
    let row = correction.page.locator("tbody tr").filter({ hasText: project.name }).first();
    while (!(await row.getByText(rejectionReason, { exact: true }).isVisible().catch(() => false))) {
      if (Date.now() >= deadline) throw new Error("ProjectRejectionReceiptTimeout");
      await correction.page.waitForTimeout(1_000);
      await correction.page.reload({ waitUntil: "networkidle" });
      row = correction.page.locator("tbody tr").filter({ hasText: project.name }).first();
    }
    await row.getByRole("button", { name: "보완", exact: true }).click();
    await correction.page.getByText("내용을 변경해 새 revision으로 저장한 뒤 다시 상신할 수 있습니다.", { exact: true }).waitFor();
    const correctedOverview = `${project.overview}\n반려 의견을 반영해 범위와 증적을 보완했습니다.`;
    await correction.page.getByLabel("Project 개요").fill(correctedOverview);
    const revisionPromise = correction.page.waitForResponse(response =>
      response.request().method() === "PATCH" &&
      new URL(response.url()).pathname.endsWith(`/api/v1/project-applications/${draft.code}`)
    );
    await correction.page.getByRole("button", { name: "DRAFT 저장", exact: true }).click();
    const revisionResponse = await revisionPromise;
    const revision = await revisionResponse.json().catch(() => ({}));
    if (
      !revisionResponse.ok() ||
      revision.current_revision !== firstReceipt.application_revision + 1 ||
      revision.project_request_code !== draft.code
    ) {
      throw new Error("ProjectCorrectionRevisionInvalid");
    }
    screenshots.push(await capture(correction.page, "06-project-corrected-draft.png"));
    secondReceipt = await submitForApproval(correction.page, project.name);
    requireProjectApprovalLine(secondReceipt, {
      approvalCount: committee.length,
      consentCount: consentStages.length,
      referenceSubjectIds: draft.referenceSubjectIds
    });
    if (
      secondReceipt.application_revision !== firstReceipt.application_revision + 1 ||
      secondReceipt.approval_case_id === firstReceipt.approval_case_id
    ) {
      throw new Error("ProjectApprovalCaseNotRevisionScoped");
    }
    screenshots.push(await capture(correction.page, "07-project-corrected-submitted.png"));
  } finally {
    await correction.context.close();
  }

  for (let index = 0; index < consentStages.length; index += 1) {
    screenshots.push(await decide(
      browser, consentStages[index].actor, password, project.name, "APPROVE", "",
      `08-project-corrected-consent-${index + 1}-approved.png`
    ));
  }
  for (let index = 0; index < committee.length; index += 1) {
    screenshots.push(await decide(
      browser,
      committee[index],
      password,
      project.name,
      "APPROVE",
      "",
      `09-project-corrected-stage-${index + 1}-approved.png`
    ));
  }

  const finalSession = await authenticatedPage(browser, owner.employee_id, password);
  try {
    await openProjectApplications(finalSession.page);
    const deadline = Date.now() + 180_000;
    let approved = null;
    while (Date.now() < deadline && approved === null) {
      let response;
      try {
        response = await fetchJson(finalSession.page, "/ae-api/api/v1/project-applications?state=APPROVED&limit=100");
      } catch {
        await finalSession.page.waitForTimeout(500);
        continue;
      }
      if (response.status !== 200) throw new Error(`ApprovedProjectListStatus${response.status}`);
      approved = (response.body?.items ?? []).find(item =>
        item.project_request_code === draft.code &&
        item.current_revision === secondReceipt.application_revision &&
        item.handoff_readiness?.downstream_ready === true
      ) ?? null;
      if (approved === null) await finalSession.page.waitForTimeout(500);
    }
    if (approved === null) throw new Error("ApprovedProjectReadinessTimeout");
    await finalSession.page.getByRole("button", { name: "새로고침", exact: true }).click();
    const row = finalSession.page.locator("tbody tr").filter({ hasText: project.name }).first();
    await row.getByText(approved.approved_project_code, { exact: true }).waitFor();
    await row.getByText("사용 가능", { exact: true }).waitFor();
    if (draft.budgetMode === "ROUGH") {
      await row.getByText("상세 필요", { exact: true }).waitFor();
      await row.getByText("차단", { exact: true }).waitFor();
    } else {
      await row.locator("td").nth(4).getByText("승인", { exact: true }).waitFor();
      await row.locator("td").nth(8).getByText("승인", { exact: true }).waitFor();
      const spendingAuthority = approved.handoff_readiness?.spending_authority;
      if (!["AVAILABLE", "BLOCKED"].includes(spendingAuthority)) {
        throw new Error("ApprovedProjectSpendingAuthorityUnavailable");
      }
      await row.locator("td").nth(9).getByText(
        spendingAuthority === "AVAILABLE" ? "가능" : "차단",
        { exact: true }
      ).waitFor();
    }
    screenshots.push(await capture(finalSession.page, "10-project-corrected-approved-ready.png"));
    return {
      status: "PASS",
      project_request_code: draft.code,
      approved_project_id: approved.project_id,
      approved_project_code: approved.approved_project_code,
      company_id: approved.company_id,
      first_case_id: firstReceipt.approval_case_id,
      second_case_id: secondReceipt.approval_case_id,
      first_revision: firstReceipt.application_revision,
      second_revision: secondReceipt.application_revision,
      committee_stage_count: committee.length + consentStages.length,
      rejection_reason: rejectionReason,
      downstream_ready: true,
      budget_mode: draft.budgetMode,
      spending_authority: approved.handoff_readiness?.spending_authority,
      budget_account_code: draft.budgetAccountCode,
      budget_account_codes: draft.budgetAccountCodes,
      budget_amount: draft.budgetAmount,
      reference_subject_ids: draft.referenceSubjectIds,
      screenshots
    };
  } finally {
    await finalSession.context.close();
  }
}

async function budgetDetailPhase(browser, value, password) {
  const project = value.scenarios.project;
  if (initialBudgetMode(project) !== "ROUGH") throw new Error("BudgetDetailPhaseRequiresRoughMode");
  const finance = actorByAlias(value, "accounting_team_lead");
  const { context, page } = await authenticatedPage(browser, finance.employee_id, password);
  try {
    await openProjectApplications(page);
    const deadline = Date.now() + 180_000;
    let detailRequired = null;
    while (Date.now() < deadline && detailRequired === null) {
      let response;
      try {
        response = await fetchJson(page, "/ae-api/api/v1/project-applications?view=BUDGET_DETAIL_REVIEW&limit=100");
      } catch {
        await page.waitForTimeout(500);
        continue;
      }
      if (response.status !== 200) throw new Error(`BudgetDetailProjectListStatus${response.status}`);
      detailRequired = (response.body?.items ?? []).find(item =>
        item.name === project.name &&
        item.handoff_readiness?.budget_readiness === "BUDGET_DETAIL_REQUIRED"
      ) ?? null;
      if (detailRequired === null) await page.waitForTimeout(500);
    }
    if (detailRequired === null) throw new Error("BudgetDetailReadinessTimeout");
    await page.getByRole("button", { name: "새로고침", exact: true }).click();
    const row = page.locator("tbody tr").filter({ hasText: project.name }).first();
    await row.getByRole("button", { name: "상세 예산 입력", exact: true }).click();
    await page.getByRole("heading", { name: "초기 상세 예산 입력", exact: true }).waitFor();
    await page.getByLabel(/상세 예산 산정 근거/).fill("승인된 개략 한도의 계정과목별 확정");
    const selector = page.getByLabel(/상세 계정과목 1/);
    await selector.locator("option").nth(1).waitFor({ state: "attached", timeout: 60_000 });
    const accountCode = await selector.locator("option").nth(1).getAttribute("value");
    if (!accountCode) throw new Error("BudgetDetailAccountUnavailable");
    await selector.selectOption(accountCode);
    await page.getByLabel(new RegExp(`상세 금액 \\(${project.currency}\\)`)).fill(initialBudgetAmount(project));
    await page.getByLabel(/상세 라인 근거/).fill("개략 한도 내 확정 계정 예산");
    const responsePromise = page.waitForResponse(response =>
      response.request().method() === "POST" && response.url().endsWith(":admit-budget-detail")
    );
    await page.getByRole("button", { name: "상세 예산 확정", exact: true }).click();
    const response = await responsePromise;
    const body = await response.json().catch(() => ({}));
    if (!response.ok() || body.budget_readiness !== "BUDGET_APPROVED") {
      throw new Error(`BudgetDetailAdmissionFailed:${response.status()}:${body.error_code ?? "unknown"}`);
    }
    if (!["AVAILABLE", "BLOCKED"].includes(body.spending_authority)) {
      throw new Error("BudgetDetailSpendingAuthorityUnavailable");
    }
    const requester = actorByAlias(value, "requester");
    const requesterSession = await authenticatedPage(browser, requester.employee_id, password);
    let screenshot;
    try {
      await openProjectApplications(requesterSession.page);
      const ownerDeadline = Date.now() + 60_000;
      let admitted = null;
      while (Date.now() < ownerDeadline && admitted === null) {
        const ownerResponse = await fetchJson(
          requesterSession.page,
          "/ae-api/api/v1/project-applications?state=APPROVED&limit=100"
        );
        if (ownerResponse.status !== 200) {
          throw new Error(`BudgetDetailOwnerProjectListStatus${ownerResponse.status}`);
        }
        admitted = (ownerResponse.body?.items ?? []).find(item =>
          item.project_request_code === body.project_request_code &&
          item.handoff_readiness?.budget_readiness === "BUDGET_APPROVED"
        ) ?? null;
        if (admitted === null) await requesterSession.page.waitForTimeout(500);
      }
      if (admitted === null) throw new Error("BudgetDetailOwnerProjectionTimeout");
      await requesterSession.page.getByRole("button", { name: "새로고침", exact: true }).click();
      const ownerRow = requesterSession.page.locator("tbody tr").filter({ hasText: project.name }).first();
      await ownerRow.getByText(body.project_code, { exact: true }).waitFor();
      await ownerRow.locator("td").nth(8).getByText("승인", { exact: true }).waitFor();
      await ownerRow.locator("td").nth(9).getByText(
        body.spending_authority === "AVAILABLE" ? "가능" : "차단",
        { exact: true }
      ).waitFor();
      screenshot = await capture(requesterSession.page, "10-project-rough-detail-admitted.png");
    } finally {
      await requesterSession.context.close();
    }
    return {
      status: "PASS",
      project_request_code: body.project_request_code,
      project_code: body.project_code,
      account_code: accountCode,
      detail_admission_hash: body.detail_admission_hash,
      spending_authority: body.spending_authority,
      screenshots: [screenshot]
    };
  } finally {
    await context.close();
  }
}

async function budgetAmendmentPhase(browser, value, password) {
  const project = value.scenarios.project;
  if (initialBudgetMode(project) !== "ACCOUNT_DETAILED") throw new Error("BudgetAmendmentPhaseRequiresDetailedMode");
  const owner = actorByAlias(value, project.owner_alias);
  const { context, page } = await authenticatedPage(browser, owner.employee_id, password);
  try {
    const approvedResponse = await fetchJson(page, "/ae-api/api/v1/project-applications?state=APPROVED&limit=100");
    const approved = (approvedResponse.body?.items ?? []).find(item => item.name === project.name);
    if (approvedResponse.status !== 200 || !approved?.approved_project_code) throw new Error("BudgetAmendmentProjectUnavailable");
    const initialLine = approved.budget_intent?.account_lines?.[0];
    const accountCode = String(initialLine?.account_code ?? "").trim();
    if (!accountCode) throw new Error("BudgetAmendmentAccountUnavailable");
    const allocationTarget = approved.budget_intent?.context_kind === "ANNUAL_MOTHER"
      ? String(initialLine.partition_intent ?? "UNALLOCATED_POOL")
      : "CHILD_PROJECT";
    if (!["CHILD_PROJECT", "MOTHER_DIRECT", "UNALLOCATED_POOL"].includes(allocationTarget)) {
      throw new Error("BudgetAmendmentAllocationTargetUnavailable");
    }
    await openProjectBudgets(page);
    await page.getByRole("button", { name: "예산 변경 신청", exact: true }).click();
    await page.getByLabel("변경 유형").selectOption("INCREASE");
    await page.getByLabel("배정 대상").selectOption(allocationTarget);
    await page.getByLabel("Project Code").fill(approved.approved_project_code);
    await page.getByLabel("계정과목 Code").fill(accountCode);
    await page.getByLabel(new RegExp(`금액 \\(${project.currency}\\)`)).fill("100000");
    await page.getByLabel("변경 사유").fill("승인된 Project 실행 범위의 추가 예산");
    const createPromise = page.waitForResponse(response =>
      response.request().method() === "POST" && new URL(response.url()).pathname.endsWith("/api/v1/project-budgets/requests")
    );
    await page.getByRole("button", { name: "DRAFT 저장", exact: true }).click();
    const createdResponse = await createPromise;
    const created = await createdResponse.json().catch(() => ({}));
    if (!createdResponse.ok() || created.state !== "DRAFT") throw new Error(`BudgetAmendmentCreateFailed:${createdResponse.status()}`);
    const request = page.locator("article").filter({ hasText: "승인된 Project 실행 범위의 추가 예산" }).first();
    const submitPromise = page.waitForResponse(response =>
      response.request().method() === "POST" && response.url().includes(":submit")
    );
    await request.getByRole("button", { name: "결재 상신", exact: true }).click();
    const submittedResponse = await submitPromise;
    const submitted = await submittedResponse.json().catch(() => ({}));
    if (!submittedResponse.ok() || submitted.state !== "SUBMITTED") throw new Error(`BudgetAmendmentSubmitFailed:${submittedResponse.status()}`);
    await request.getByText("SUBMITTED", { exact: true }).waitFor();
    return {
      status: "PASS",
      project_code: approved.approved_project_code,
      account_code: accountCode,
      allocation_target: allocationTarget,
      spending_authority: approved.handoff_readiness?.spending_authority,
      request_id: submitted.request_id,
      request_state: submitted.state,
      screenshots: [await capture(page, "10-project-budget-amendment-submitted.png")]
    };
  } finally {
    await context.close();
  }
}

async function postRestartPhase(browser, value, password) {
  const project = value.scenarios.project;
  const owner = actorByAlias(value, project.owner_alias);
  const { context, page } = await authenticatedPage(browser, owner.employee_id, password);
  try {
    await openProjectApplications(page);
    const response = await fetchJson(page, "/ae-api/api/v1/project-applications?state=APPROVED&limit=100");
    const admitted = (response.body?.items ?? []).filter(item =>
      item.name === project.name && item.current_revision >= 2 && item.handoff_readiness?.downstream_ready === true
    );
    if (response.status !== 200 || admitted.length !== 1) throw new Error("ProjectRestartRecoveryInvalid");
    return {
      status: "PASS",
      project_request_code: admitted[0].project_request_code,
      approved_project_id: admitted[0].project_id,
      approved_project_code: admitted[0].approved_project_code,
      company_id: admitted[0].company_id,
      current_revision: admitted[0].current_revision,
      downstream_ready: true,
      screenshots: [await capture(page, "09-project-post-restart.png")]
    };
  } finally {
    await context.close();
  }
}

async function main() {
  const phase = required("NEX_MYBEE_W80_CA00Q2_PHASE");
  if (!PHASES.has(phase)) throw new Error(`UnsupportedPhase:${phase}`);
  const value = await profile();
  const password = await protectedText("NEX_MYBEE_LIVE_INITIAL_PASSWORD_FILE");
  const browser = await chromium.launch({
    headless: true,
    args: ["--host-resolver-rules=MAP ae.nex-staging.test 127.0.0.1"],
    ...(process.env.NEX_PLAYWRIGHT_CHROMIUM_EXECUTABLE
      ? { executablePath: process.env.NEX_PLAYWRIGHT_CHROMIUM_EXECUTABLE }
      : {})
  });
  try {
    const result = phase === "policy"
      ? await policyPhase(browser, value, password)
      : phase === "project"
        ? await projectPhase(browser, value, password)
        : phase === "budget-detail"
          ? await budgetDetailPhase(browser, value, password)
          : phase === "budget-amendment"
            ? await budgetAmendmentPhase(browser, value, password)
            : await postRestartPhase(browser, value, password);
    console.log(JSON.stringify({ ...result, phase, secret_included: false, contact_values_included: false }));
  } finally {
    await browser.close();
  }
}

main().catch(error => {
  console.error(error instanceof Error ? error.stack ?? error.message : String(error));
  process.exitCode = 1;
});
