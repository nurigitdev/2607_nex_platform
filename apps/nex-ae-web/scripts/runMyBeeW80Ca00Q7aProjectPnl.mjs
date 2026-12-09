#!/usr/bin/env node
import { pathToFileURL } from "node:url";

import {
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

export const W80_CA00Q7A_SCHEMA_VERSION =
  "mybee_w80_ca00q7a_project_pnl_live.v1";

const ENV = Object.freeze({
  webUrl: "NEX_MYBEE_W80_CA00Q7A_WEB_URL",
  screenshotDir: "NEX_MYBEE_W80_CA00Q7A_SCREENSHOT_DIR",
  tenantId: "NEX_MYBEE_W80_CA00Q7A_TENANT_ID",
  employeeId: "NEX_MYBEE_W80_CA00Q7A_REQUESTER_EMPLOYEE_ID",
  password: "NEX_MYBEE_W80_CA00Q7A_REQUESTER_PASSWORD",
  projectCode: "NEX_MYBEE_W80_CA00Q7A_PROJECT_CODE",
  fiscalYear: "NEX_MYBEE_W80_CA00Q7A_FISCAL_YEAR",
  periodNo: "NEX_MYBEE_W80_CA00Q7A_PERIOD_NO",
  phase: "NEX_MYBEE_W80_CA00Q7A_PHASE"
});

export function projectPnlPrompt(environ) {
  const projectCode = required(environ, ENV.projectCode);
  const fiscalYear = positiveInteger(environ, ENV.fiscalYear, 1900, 9999);
  const periodNo = positiveInteger(environ, ENV.periodNo, 1, 99);
  return `Project ${projectCode}의 ${fiscalYear}년 ${periodNo}월 손익을 재계산하고 조회해줘.`;
}

export async function runProjectPnlJourney({
  environ = process.env,
  importPlaywright = () => import("playwright")
} = {}) {
  const { actionTimeout, semanticSubmitTimeout, resultTimeout } =
    myBeeM1RuntimeTimeouts(environ);
  const captures = screenCapture(
    required(environ, ENV.screenshotDir),
    `w80-ca00q7a-project-pnl-${required(environ, ENV.phase)}`
  );
  const prompt = projectPnlPrompt(environ);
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
    const admitted = await submitPrompt(page, prompt, semanticSubmitTimeout, {
      observeWorkspace: true
    });
    const interactionId = String(admitted.payload?.interaction_id || "");
    if (
      admitted.status !== 202 ||
      admitted.payload?.generation?.semantic_planning?.status !== "COMPILED" ||
      !interactionId
    ) {
      throw new Error(
        `ProjectPnlAdmissionFailed:${admitted.status}:${admissionFailureCode(admitted.payload)}`
      );
    }
    await page.getByText(prompt, { exact: true }).waitFor({ timeout: actionTimeout });
    await captures.capture(page, "submitted", {
      expectedState: "PROJECT_PNL_REQUEST_ADMITTED",
      assertion: "request-message-visible",
      interactionId
    });
    const terminal = await waitForResult(page, interactionId, resultTimeout);
    if (terminal?.result?.status !== "SUCCEEDED") {
      throw new Error("ProjectPnlResultNotSucceeded");
    }
    const projectCode = required(environ, ENV.projectCode);
    await page.goto(
      `${required(environ, ENV.webUrl)}/workspace?interaction_id=${encodeURIComponent(interactionId)}`,
      { waitUntil: "domcontentloaded", timeout: actionTimeout }
    );
    const resultRegion = page.locator('[data-ux-region="primary-result"]');
    await resultRegion.waitFor({
      timeout: resultTimeout
    });
    await resultRegion.getByRole("heading", { name: "Project 손익 결과" }).waitFor({
      timeout: resultTimeout
    });
    await resultRegion.getByText(projectCode, { exact: true }).waitFor({
      timeout: resultTimeout
    });
    await captures.capture(page, "result", {
      expectedState: "PROJECT_PNL_RESULT_RENDERED",
      assertion: "primary-result-visible",
      interactionId
    });
    const serialized = JSON.stringify(terminal);
    return {
      schema_version: W80_CA00Q7A_SCHEMA_VERSION,
      status: "PASS",
      phase: required(environ, ENV.phase),
      interaction_id: interactionId,
      result_status: terminal.result.status,
      project_code_present: serialized.includes(projectCode),
      operation_present: serialized.includes("FINANCE.PROJECT_PNL.RECONCILE"),
      project_pnl_summary_present: true,
      semantic_stages:
        admitted.payload.generation.semantic_planning.stages ?? [],
      screen_evidence: captures.evidence(),
      raw_prompt_included: false,
      secret_included: false
    };
  } finally {
    if (page) {
      try {
        await logout(page, actionTimeout);
      } catch {
        // The protected evidence is already captured; cleanup remains best-effort.
      }
    }
    await context?.close();
    await browser?.close();
  }
}

export function admissionFailureCode(payload) {
  const candidates = [
    payload?.error_code,
    payload?.code,
    payload?.detail?.error_code,
    payload?.detail?.code,
    payload?.generation?.semantic_planning?.error_code
  ];
  const selected = candidates.find(
    value => typeof value === "string" && /^[A-Z0-9_.-]{1,96}$/.test(value)
  );
  return selected || "UNKNOWN";
}

function required(environ, name) {
  const value = String(environ[name] ?? "").trim();
  if (!value) throw new Error(`ProjectPnlRequiredEnvironmentMissing:${name}`);
  return value;
}

function positiveInteger(environ, name, minimum, maximum) {
  const value = Number(required(environ, name));
  if (!Number.isInteger(value) || value < minimum || value > maximum) {
    throw new Error(`ProjectPnlRequiredEnvironmentInvalid:${name}`);
  }
  return value;
}

export async function main(output = console.log) {
  const evidence = await runProjectPnlJourney();
  output(JSON.stringify(evidence));
  return evidence.status === "PASS" ? 0 : 1;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  process.exitCode = await main();
}
