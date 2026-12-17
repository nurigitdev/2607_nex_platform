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

export const W80_CA00WB9_SCHEMA_VERSION =
  "mybee_w80_ca00wb9_temporal_read_live.v1";

const ENV = Object.freeze({
  webUrl: "NEX_MYBEE_W80_CA00WB9_WEB_URL",
  screenshotDir: "NEX_MYBEE_W80_CA00WB9_SCREENSHOT_DIR",
  tenantId: "NEX_MYBEE_W80_CA00WB9_TENANT_ID",
  employeeId: "NEX_MYBEE_W80_CA00WB9_EMPLOYEE_ID",
  password: "NEX_MYBEE_W80_CA00WB9_PASSWORD",
  projectCode: "NEX_MYBEE_W80_CA00WB9_PROJECT_CODE",
  fiscalYear: "NEX_MYBEE_W80_CA00WB9_FISCAL_YEAR",
  periodNo: "NEX_MYBEE_W80_CA00WB9_PERIOD_NO",
  phase: "NEX_MYBEE_W80_CA00WB9_PHASE"
});

export function temporalReadCases(environ = process.env) {
  const projectCode = required(environ, ENV.projectCode);
  const fiscalYear = positiveInteger(environ, ENV.fiscalYear, 1900, 9999);
  const periodNo = positiveInteger(environ, ENV.periodNo, 1, 12);
  return Object.freeze([
    Object.freeze({
      id: "project-current-list",
      operationId: "PROJECT.PROJECT.LIST",
      prompt: "현재 내가 참여 중인 Project 목록을 조회해줘.",
      route: "/ae-api/api/v2/projects:temporal-list",
      payload: { selector: { mode: "CURRENT", status_filter: ["ACTIVE"] }, limit: 50 }
    }),
    Object.freeze({
      id: "project-historical-list",
      operationId: "PROJECT.PROJECT.LIST",
      prompt: `${fiscalYear}년에 내가 참여했던 Project 목록을 조회해줘.`,
      route: "/ae-api/api/v2/projects:temporal-list",
      payload: { selector: { mode: "FISCAL_YEAR", fiscal_year: fiscalYear }, limit: 50 }
    }),
    Object.freeze({
      id: "project-detail",
      operationId: "PROJECT.PROJECT.GET",
      prompt: `${projectCode} Project의 상세 내용을 조회해줘.`,
      route: "/ae-api/api/v2/projects:temporal-get",
      payload: { selector: { mode: "CURRENT" }, project_code: projectCode }
    }),
    Object.freeze({
      id: "project-pnl-list",
      operationId: "FINANCE.PROJECT_PNL.LIST",
      prompt: `${fiscalYear} 회계연도 기준으로 내가 참여한 Project 손익 목록을 조회해줘. 손익 재계산, 갱신, 재구축은 수행하지 마.`,
      route: "/ae-api/api/v2/finance/project-pnl:temporal-list",
      payload: { selector: { mode: "FISCAL_YEAR", fiscal_year: fiscalYear }, limit: 50 }
    }),
    Object.freeze({
      id: "project-pnl-detail",
      operationId: "FINANCE.PROJECT_PNL.GET",
      prompt: `${projectCode} Project의 ${fiscalYear}년 ${periodNo}월 손익을 조회해줘. 재계산하지 마.`,
      route: "/ae-api/api/v2/finance/project-pnl:temporal-get",
      payload: {
        selector: { mode: "FISCAL_MONTH", fiscal_year: fiscalYear, fiscal_month: periodNo },
        project_code: projectCode
      }
    })
  ]);
}

export async function runTemporalReadJourney({
  environ = process.env,
  importPlaywright = () => import("playwright")
} = {}) {
  const { actionTimeout, semanticSubmitTimeout, resultTimeout } =
    myBeeM1RuntimeTimeouts(environ);
  const phase = required(environ, ENV.phase);
  const captures = screenCapture(
    required(environ, ENV.screenshotDir),
    `w80-ca00wb9-temporal-read-${phase}`
  );
  const allCases = temporalReadCases(environ);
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
    const outcomes = [];
    for (const item of cases) {
      const menu = await browserJson(page, item.route, {
        method: "POST",
        body: item.payload
      });
      if (menu.status !== 200) {
        throw new Error(temporalMenuFailureMessage(item.id, menu));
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
        throw new Error(temporalIntentAdmissionFailureMessage(item.id, admitted));
      }
      const terminal = await waitForResult(page, interactionId, resultTimeout);
      const summary = terminal?.result?.business_summary;
      if (
        terminal?.result?.status !== "SUCCEEDED" ||
        summary?.result_type !== "MYBEE.TEMPORAL_READ" ||
        summary?.summary?.operation_id !== item.operationId
      ) {
        throw new Error(temporalResultFailureMessage(item.id, terminal));
      }
      const equivalent = equivalentOwnerProjection(
        item.operationId,
        menu.payload,
        summary.summary
      );
      if (!equivalent) {
        throw new Error(`TemporalMenuIaProjectionDrift:${item.id}`);
      }
      await page.goto(
        `${required(environ, ENV.webUrl)}/workspace?interaction_id=${encodeURIComponent(interactionId)}`,
        { waitUntil: "domcontentloaded", timeout: actionTimeout }
      );
      const heading = item.operationId.startsWith("FINANCE.")
        ? "Project 손익 조회 결과"
        : "Project 조회 결과";
      await page
        .locator('[data-ux-region="primary-result"]')
        .getByRole("heading", { name: heading, exact: true })
        .waitFor({ timeout: resultTimeout });
      await captures.capture(page, item.id, {
        expectedState: item.operationId,
        assertion: "menu-ia-owner-projection-equivalent",
        interactionId
      });
      outcomes.push({
        id: item.id,
        operation_id: item.operationId,
        interaction_id: interactionId,
        source_result_hash: summary.summary.source_result_hash,
        menu_result_hash: String(menu.payload?.result_hash || ""),
        owner_projection_equivalent: equivalent,
        project_codes: summary.summary.items.map(value => value.project_code),
        semantic_stages: admitted.payload.generation.semantic_planning.stages ?? []
      });
    }
    return {
      schema_version: W80_CA00WB9_SCHEMA_VERSION,
      status: "PASS",
      phase,
      outcomes,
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
        // Captured evidence remains valid; cleanup is best-effort.
      }
    }
    await context?.close();
    await browser?.close();
  }
}

export function temporalMenuFailureMessage(itemId, response) {
  const code = diagnosticText(response?.payload?.error_code, 96) || "UNKNOWN";
  const detail = diagnosticText(response?.payload?.detail, 240) || "no-detail";
  return `TemporalMenuStatus:${itemId}:${response?.status}:${code}:${detail}`;
}

export function temporalIntentAdmissionFailureMessage(itemId, response) {
  const payload = response?.payload;
  const semanticPlanning = payload?.generation?.semantic_planning;
  const detailValue = payload?.detail;
  const detail = diagnosticText(
    typeof detailValue === "string" ? detailValue : detailValue?.detail,
    240
  ) || "no-detail";
  const code = diagnosticText(
    payload?.error_code || detailValue?.error_code || semanticPlanning?.failure_code,
    96
  ) || "UNKNOWN";
  const planningStatus = diagnosticText(semanticPlanning?.status, 48) || "MISSING";
  return [
    "TemporalIntentAdmissionFailed",
    itemId,
    response?.status,
    code,
    planningStatus,
    detail
  ].join(":");
}

export function temporalResultFailureMessage(itemId, terminal) {
  const executionState = diagnosticText(terminal?.execution_state, 32) || "UNKNOWN";
  const executionPhase = diagnosticText(terminal?.execution_phase, 48) || "UNKNOWN";
  const resultStatus = diagnosticText(terminal?.result?.status, 32) || "MISSING";
  const resultType = diagnosticText(
    terminal?.result?.business_summary?.result_type,
    64
  ) || "MISSING";
  const operationId = diagnosticText(
    terminal?.result?.business_summary?.summary?.operation_id,
    96
  ) || "MISSING";
  return [
    "TemporalResultInvalid",
    itemId,
    executionState,
    executionPhase,
    resultStatus,
    resultType,
    operationId
  ].join(":");
}

export function equivalentOwnerProjection(operationId, owner, summary) {
  if (!owner || !summary || summary.operation_id !== operationId) return false;
  const ownerItems = operationId.endsWith(".LIST")
    ? owner.items
    : owner.item
      ? [owner.item]
      : [];
  if (!Array.isArray(ownerItems) || !Array.isArray(summary.items)) return false;
  const normalizedOwner = ownerItems.map(item => normalizedItem(operationId, item));
  const normalizedSummary = summary.items.map(item => normalizedItem(operationId, item));
  return JSON.stringify(normalizedOwner) === JSON.stringify(normalizedSummary);
}

function normalizedItem(operationId, value) {
  const pnl = operationId.startsWith("FINANCE.");
  return {
    project_code: String(value?.project_code || ""),
    project_name: String(value?.project_name || value?.name || ""),
    currency: String(value?.currency || ""),
    period_label: pnl
      ? String(value?.period_label || `${value?.period_start} ~ ${value?.period_end}`)
      : null,
    posted_revenue: pnl ? String(value?.posted_revenue || "") : null,
    posted_direct_cost: pnl ? String(value?.posted_direct_cost || "") : null,
    posted_allocated_cost: pnl ? String(value?.posted_allocated_cost || "") : null,
    posted_operating_result: pnl ? String(value?.posted_operating_result || "") : null
  };
}

function diagnosticText(value, maximum) {
  if (typeof value !== "string") return null;
  const normalized = value.replace(/\s+/g, " ").trim();
  if (!normalized) return null;
  return normalized.slice(0, maximum);
}

function required(environ, name) {
  const value = String(environ[name] ?? "").trim();
  if (!value) throw new Error(`TemporalReadRequiredEnvironmentMissing:${name}`);
  return value;
}

function positiveInteger(environ, name, minimum, maximum) {
  const value = Number(required(environ, name));
  if (!Number.isInteger(value) || value < minimum || value > maximum) {
    throw new Error(`TemporalReadRequiredEnvironmentInvalid:${name}`);
  }
  return value;
}

export async function main(output = console.log) {
  const evidence = await runTemporalReadJourney();
  output(JSON.stringify(evidence));
  return evidence.status === "PASS" ? 0 : 1;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  process.exitCode = await main();
}
