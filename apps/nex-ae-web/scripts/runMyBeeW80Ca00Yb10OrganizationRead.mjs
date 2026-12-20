#!/usr/bin/env node
import { pathToFileURL } from "node:url";

import {
  browserJson,
  configuredPage,
  contextOptions,
  launchBrowser,
  login,
  logout,
  myBeeM1RuntimeTimeouts,
  screenCapture,
  submitPrompt,
  waitForResult
} from "./runMyBeeW70CpM1ProductGoldenJourney.mjs";

export const W80_CA00YB10_SCHEMA_VERSION =
  "mybee_w80_ca00yb10_organization_read_live.v1";

const ENV = Object.freeze({
  webUrl: "NEX_MYBEE_W80_CA00YB10_WEB_URL",
  screenshotDir: "NEX_MYBEE_W80_CA00YB10_SCREENSHOT_DIR",
  tenantId: "NEX_MYBEE_W80_CA00YB10_TENANT_ID",
  employeeId: "NEX_MYBEE_W80_CA00YB10_LEADER_EMPLOYEE_ID",
  password: "NEX_MYBEE_W80_CA00YB10_PASSWORD",
  organizationName: "NEX_MYBEE_W80_CA00YB10_ORGANIZATION_NAME",
  memberName: "NEX_MYBEE_W80_CA00YB10_MEMBER_NAME",
  projectCode: "NEX_MYBEE_W80_CA00YB10_PROJECT_CODE",
  periodStart: "NEX_MYBEE_W80_CA00YB10_PERIOD_START",
  periodEnd: "NEX_MYBEE_W80_CA00YB10_PERIOD_END",
  historyObservedFrom: "NEX_MYBEE_W80_CA00YB10_HISTORY_OBSERVED_FROM",
  historyObservedUntil: "NEX_MYBEE_W80_CA00YB10_HISTORY_OBSERVED_UNTIL",
  fiscalYear: "NEX_MYBEE_W80_CA00YB10_FISCAL_YEAR",
  periodNo: "NEX_MYBEE_W80_CA00YB10_PERIOD_NO",
  phase: "NEX_MYBEE_W80_CA00YB10_PHASE"
});

export function organizationReadCases(environ = process.env) {
  const organizationName = required(environ, ENV.organizationName);
  const memberName = required(environ, ENV.memberName);
  const projectCode = required(environ, ENV.projectCode);
  const periodStart = dateText(environ, ENV.periodStart);
  const periodEnd = dateText(environ, ENV.periodEnd);
  const historyObservedFrom = timestampText(environ, ENV.historyObservedFrom);
  const historyObservedUntil = timestampText(environ, ENV.historyObservedUntil);
  if (Date.parse(historyObservedFrom) >= Date.parse(historyObservedUntil)) {
    throw new Error("OrganizationReadHistoryObservationIntervalInvalid");
  }
  const fiscalYear = positiveInteger(environ, ENV.fiscalYear, 1900, 9999);
  const periodNo = positiveInteger(environ, ENV.periodNo, 1, 12);
  const currentScope = {
    scope_mode: "LED_ORGANIZATION",
    organization_hint: organizationName,
    roster_time_mode: "CURRENT"
  };
  const duringScope = {
    scope_mode: "LED_ORGANIZATION",
    organization_hint: organizationName,
    roster_time_mode: "DURING",
    period_start: historyObservedFrom,
    period_end: historyObservedUntil
  };
  const resourceSelector = {
    period_start: `${periodStart}T00:00:00Z`,
    period_end: `${periodEnd}T00:00:00Z`
  };
  return Object.freeze([
    readCase({
      id: "current-team-projects",
      operationId: "PROJECT.PROJECT.LIST",
      prompt: `현재 내가 이끄는 ${organizationName} 구성원이 참여 중인 Project 목록을 조회해줘.`,
      route: "/ae-api/api/v2/projects:temporal-list",
      payload: {
        selector: { mode: "CURRENT", status_filter: ["ACTIVE"] },
        organization_scope: currentScope,
        limit: 50
      }
    }),
    readCase({
      id: "historical-team-projects",
      operationId: "PROJECT.PROJECT.LIST",
      prompt: `업무자료 기간은 ${periodStart}부터 ${periodEnd} 전까지이고, 조직 이력 관측 구간은 ${historyObservedFrom}부터 ${historyObservedUntil}까지야. 당시 내가 이끌던 ${organizationName} 구성원이 참여했던 Project 목록을 조회해줘.`,
      route: "/ae-api/api/v2/projects:temporal-list",
      payload: {
        selector: {
          mode: "DATE_RANGE",
          range_start: periodStart,
          range_end: periodEnd
        },
        organization_scope: duringScope,
        limit: 50
      }
    }),
    readCase({
      id: "specific-member-projects",
      operationId: "PROJECT.PROJECT.LIST",
      prompt: `현재 내가 이끄는 ${organizationName}의 ${memberName}님이 참여 중인 Project 목록을 조회해줘.`,
      route: "/ae-api/api/v2/projects:temporal-list",
      payload: {
        selector: { mode: "CURRENT", status_filter: ["ACTIVE"] },
        organization_scope: { ...currentScope, member_hint: memberName },
        limit: 50
      }
    }),
    readCase({
      id: "organization-project-detail",
      operationId: "PROJECT.PROJECT.GET",
      prompt: `${projectCode} Project의 상세 내용을 현재 내가 이끄는 ${organizationName} 범위에서 조회해줘.`,
      route: "/ae-api/api/v2/projects:temporal-get",
      payload: {
        selector: { mode: "CURRENT" },
        organization_scope: currentScope,
        project_code: projectCode
      }
    }),
    readCase({
      id: "team-proposals",
      operationId: "BUSINESS.PROPOSAL.LIST",
      prompt: `업무자료 기간은 ${periodStart}부터 ${periodEnd} 전까지이고, 조직 이력 관측 구간은 ${historyObservedFrom}부터 ${historyObservedUntil}까지야. 내가 이끄는 ${organizationName} 구성원이 상신한 품의서 목록을 조회해줘.`,
      route: "/ae-api/api/v2/business-proposals:temporal-list",
      payload: {
        resource_selector: resourceSelector,
        organization_scope: duringScope,
        limit: 50
      }
    }),
    readCase({
      id: "team-proposal-detail",
      operationId: "BUSINESS.PROPOSAL.GET",
      prompt: `업무자료 기간은 ${periodStart}부터 ${periodEnd} 전까지이고, 조직 이력 관측 구간은 ${historyObservedFrom}부터 ${historyObservedUntil}까지야. {{reference}} 품의서 상세를 내가 이끄는 ${organizationName} 범위에서 조회해줘.`,
      route: "/ae-api/api/v2/business-proposals:temporal-get",
      payload: {
        resource_selector: resourceSelector,
        organization_scope: duringScope
      },
      referenceKind: "proposal"
    }),
    readCase({
      id: "team-vouchers",
      operationId: "FINANCE.VOUCHER.LIST",
      prompt: `업무자료 기간은 ${periodStart}부터 ${periodEnd} 전까지이고, 조직 이력 관측 구간은 ${historyObservedFrom}부터 ${historyObservedUntil}까지야. 내가 이끄는 ${organizationName} 구성원이 상신한 전표 목록을 조회해줘.`,
      route: "/ae-api/api/v2/vouchers:temporal-list",
      payload: {
        resource_selector: resourceSelector,
        organization_scope: duringScope,
        limit: 50
      }
    }),
    readCase({
      id: "team-voucher-detail",
      operationId: "FINANCE.VOUCHER.GET",
      prompt: `업무자료 기간은 ${periodStart}부터 ${periodEnd} 전까지이고, 조직 이력 관측 구간은 ${historyObservedFrom}부터 ${historyObservedUntil}까지야. {{reference}} 전표 상세를 내가 이끄는 ${organizationName} 범위에서 조회해줘.`,
      route: "/ae-api/api/v2/vouchers:temporal-get",
      payload: {
        resource_selector: resourceSelector,
        organization_scope: duringScope
      },
      referenceKind: "voucher"
    }),
    readCase({
      id: "team-project-pnl-list",
      operationId: "FINANCE.PROJECT_PNL.LIST",
      prompt: `${fiscalYear}년 ${periodNo}월 기준으로 내가 이끄는 ${organizationName} 구성원이 참여한 Project 손익 목록을 조회해줘. 재계산하거나 갱신하지 마.`,
      route: "/ae-api/api/v2/finance/project-pnl:temporal-list",
      payload: {
        selector: {
          mode: "FISCAL_MONTH",
          fiscal_year: fiscalYear,
          fiscal_month: periodNo
        },
        organization_scope: currentScope,
        limit: 50
      }
    }),
    readCase({
      id: "organization-project-pnl-detail",
      operationId: "FINANCE.PROJECT_PNL.GET",
      prompt: `${projectCode} Project의 ${fiscalYear}년 ${periodNo}월 손익을 현재 내가 이끄는 ${organizationName} 범위에서 조회해줘. 재계산하지 마.`,
      route: "/ae-api/api/v2/finance/project-pnl:temporal-get",
      payload: {
        selector: {
          mode: "FISCAL_MONTH",
          fiscal_year: fiscalYear,
          fiscal_month: periodNo
        },
        organization_scope: currentScope,
        project_code: projectCode
      }
    })
  ]);
}

function readCase(value) {
  return Object.freeze({ ...value, payload: Object.freeze(value.payload) });
}

export function materializeReadCase(item, references) {
  if (!item.referenceKind) return item;
  const reference = String(references[item.referenceKind] || "");
  if (!reference) {
    throw new Error(`OrganizationReadReferenceMissing:${item.referenceKind}`);
  }
  const field = item.referenceKind === "proposal" ? "proposal_no" : "voucher_no";
  return Object.freeze({
    ...item,
    prompt: item.prompt.replace("{{reference}}", reference),
    payload: Object.freeze({ ...item.payload, [field]: reference })
  });
}

export async function runOrganizationReadJourney({
  environ = process.env,
  importPlaywright = () => import("playwright")
} = {}) {
  const { actionTimeout, semanticSubmitTimeout, resultTimeout } =
    myBeeM1RuntimeTimeouts(environ);
  const phase = required(environ, ENV.phase);
  const captures = screenCapture(
    required(environ, ENV.screenshotDir),
    `w80-ca00yb10-organization-read-${phase}`
  );
  const allCases = organizationReadCases(environ);
  const cases = phase === "post-restart" ? allCases.slice(0, 1) : allCases;
  let browser;
  let context;
  let page;
  try {
    const playwright = await importPlaywright();
    browser = await launchBrowser(playwright, environ);
    context = await browser.newContext(contextOptions());
    page = await configuredPage(context);
    await page.goto(required(environ, ENV.webUrl), {
      waitUntil: "domcontentloaded",
      timeout: actionTimeout
    });
    await login(page, {
      tenantId: required(environ, ENV.tenantId),
      employeeId: required(environ, ENV.employeeId),
      password: required(environ, ENV.password),
      timeout: actionTimeout
    });
    await requireCrossTenantInjectionDenied(page, allCases[0]);
    const outcomes = [];
    const references = {};
    for (const template of cases) {
      const item = materializeReadCase(template, references);
      const menu = await browserJson(page, item.route, {
        method: "POST",
        body: item.payload
      });
      if (menu.status !== 200) {
        throw new Error(readFailure("OrganizationMenuFailed", item, menu.payload, menu.status));
      }
      const admitted = await submitPrompt(
        page,
        item.prompt,
        semanticSubmitTimeout,
        { observeWorkspace: true }
      );
      const interactionId = String(admitted.payload?.interaction_id || "");
      if (
        admitted.status !== 202 ||
        admitted.payload?.generation?.semantic_planning?.status !== "COMPILED" ||
        !interactionId
      ) {
        throw new Error(readFailure("OrganizationIntentFailed", item, admitted.payload, admitted.status));
      }
      const terminal = await waitForResult(page, interactionId, resultTimeout);
      const summary = terminal?.result?.business_summary;
      if (
        terminal?.result?.status !== "SUCCEEDED" ||
        summary?.result_type !== "MYBEE.TEMPORAL_READ" ||
        summary?.summary?.operation_id !== item.operationId
      ) {
        throw new Error(readFailure("OrganizationResultFailed", item, terminal, 0));
      }
      const ownerHash = String(
        menu.payload?.source_result_hash || menu.payload?.result_hash || ""
      );
      const summaryHash = String(summary.summary.source_result_hash || "");
      if (!/^sha256:[0-9a-f]{64}$/u.test(ownerHash) || ownerHash !== summaryHash) {
        const menuSourceHash = String(menu.payload?.source_result_hash || "");
        const menuResultHash = String(menu.payload?.result_hash || "");
        throw new Error(
          `OrganizationOwnerProjectionDrift:${item.id}` +
            `:owner=${ownerHash}:menuSource=${menuSourceHash}` +
            `:menuResult=${menuResultHash}:summary=${summaryHash}`
        );
      }
      if (!privacySafe(menu.payload) || !privacySafe(summary.summary)) {
        throw new Error(`OrganizationPrivateProjectionLeak:${item.id}`);
      }
      if (item.operationId === "BUSINESS.PROPOSAL.LIST") {
        references.proposal = String(menu.payload?.items?.[0]?.proposal_no || "");
        if (!references.proposal) throw new Error("OrganizationProposalListEmpty");
      }
      if (item.operationId === "FINANCE.VOUCHER.LIST") {
        references.voucher = String(menu.payload?.items?.[0]?.voucher_no || "");
        if (!references.voucher) throw new Error("OrganizationVoucherListEmpty");
      }
      await page.goto(
        `${required(environ, ENV.webUrl)}/workspace?interaction_id=${encodeURIComponent(interactionId)}`,
        { waitUntil: "domcontentloaded", timeout: actionTimeout }
      );
      await page
        .locator('[data-ux-region="primary-result"]')
        .getByRole("heading", { name: resultHeading(item.operationId), exact: true })
        .waitFor({ timeout: resultTimeout });
      await captures.capture(page, item.id, {
        expectedState: item.operationId,
        assertion: "menu-api-ia-owner-hash-equivalent",
        interactionId
      });
      outcomes.push({
        id: item.id,
        operation_id: item.operationId,
        interaction_id: interactionId,
        source_result_hash: summaryHash,
        owner_projection_equivalent: true,
        privacy_safe: true,
        item_count: summary.summary.items.length,
        semantic_stages: admitted.payload.generation.semantic_planning.stages ?? []
      });
    }
    return {
      schema_version: W80_CA00YB10_SCHEMA_VERSION,
      status: "PASS",
      phase,
      outcomes,
      cross_tenant_injection_denied: true,
      screen_evidence: captures.evidence(),
      actual_playwright: true,
      actual_remote_generation: true,
      raw_prompt_included: false,
      secret_included: false
    };
  } finally {
    if (page) {
      try {
        await logout(page, actionTimeout);
      } catch {
        // Protected evidence is complete; logout cleanup remains best-effort.
      }
    }
    await context?.close();
    await browser?.close();
  }
}

async function requireCrossTenantInjectionDenied(page, item) {
  const response = await browserJson(page, item.route, {
    method: "POST",
    body: { ...item.payload, tenant_id: "ZZZZ" }
  });
  if (response.status !== 400) {
    throw new Error(`OrganizationCrossTenantInjectionNotDenied:${response.status}`);
  }
}

export function privacySafe(value) {
  const serialized = JSON.stringify(value);
  return ![
    '"subject_id"',
    '"project_id"',
    '"company_id"',
    '"root_org_unit_id"',
    '"current_authorization_revision"',
    '"receipt_hash"',
    '"evidence_hash"'
  ].some(marker => serialized.includes(marker));
}

export function resultHeading(operationId) {
  if (operationId.startsWith("BUSINESS.PROPOSAL")) return "품의 조회 결과";
  if (operationId.startsWith("FINANCE.VOUCHER")) return "전표 조회 결과";
  if (operationId.startsWith("FINANCE.PROJECT_PNL")) return "Project 손익 조회 결과";
  return "Project 조회 결과";
}

function readFailure(prefix, item, payload, status) {
  const code = diagnosticText(
    payload?.error_code || payload?.detail?.error_code ||
      payload?.generation?.semantic_planning?.failure_code ||
      payload?.result?.failure_code || payload?.result?.status,
    96
  ) || "UNKNOWN";
  const reason = diagnosticText(
    payload?.detail?.detail || payload?.result?.failure_reason ||
      payload?.result?.structured_result?.failure_reason,
    160
  );
  return `${prefix}:${item.id}:${status}:${code}${reason ? `:${reason}` : ""}`;
}

function diagnosticText(value, maximum) {
  if (typeof value !== "string") return null;
  const normalized = value.replace(/\s+/gu, " ").trim();
  return normalized ? normalized.slice(0, maximum) : null;
}

function required(environ, name) {
  const value = String(environ[name] ?? "").trim();
  if (!value) throw new Error(`OrganizationReadRequiredEnvironmentMissing:${name}`);
  return value;
}

function dateText(environ, name) {
  const value = required(environ, name);
  if (!/^\d{4}-\d{2}-\d{2}$/u.test(value)) {
    throw new Error(`OrganizationReadDateInvalid:${name}`);
  }
  return value;
}

function timestampText(environ, name) {
  const value = required(environ, name);
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime()) || !/(?:Z|[+-]\d{2}:\d{2})$/u.test(value)) {
    throw new Error(`InvalidTimestamp:${name}`);
  }
  return parsed.toISOString();
}

function positiveInteger(environ, name, minimum, maximum) {
  const value = Number(required(environ, name));
  if (!Number.isInteger(value) || value < minimum || value > maximum) {
    throw new Error(`OrganizationReadIntegerInvalid:${name}`);
  }
  return value;
}

export async function main(output = console.log) {
  const evidence = await runOrganizationReadJourney();
  output(JSON.stringify(evidence));
  return evidence.status === "PASS" ? 0 : 1;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  process.exitCode = await main();
}
