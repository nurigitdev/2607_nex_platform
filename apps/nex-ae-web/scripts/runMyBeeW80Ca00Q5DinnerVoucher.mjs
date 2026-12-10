#!/usr/bin/env node
import { pathToFileURL } from "node:url";

import {
  configuredPage,
  contextOptions,
  login,
  logout
} from "./runMyBeeW70CpM1ProductGoldenJourney.mjs";
import { stableUuid } from "./runMyBeeW80Ca00Q3ProposalReentry.mjs";
import {
  runProtectedMatrix
} from "./runMyBeeW80Ca00G7ProtectedMatrix.mjs";

export const W80_CA00Q5_SCHEMA_VERSION =
  "mybee_w80_ca00q5_dinner_voucher.v1";

export async function registerAccountingApprovalPolicy({
  browser,
  environ,
  actionTimeout
}) {
  const tenantId = required(environ, "NEX_MYBEE_W80_CA00Q5_TENANT_ID");
  const context = await browser.newContext(contextOptions());
  const page = await configuredPage(context);
  try {
    await page.goto(required(environ, "NEX_MYBEE_W80_CA00Q5_WEB_URL"), {
      waitUntil: "domcontentloaded",
      timeout: actionTimeout
    });
    await login(page, {
      tenantId,
      employeeId: required(
        environ,
        "NEX_MYBEE_W80_CA00Q5_TENANT_ADMIN_EMPLOYEE_ID"
      ),
      password: required(
        environ,
        "NEX_MYBEE_W80_CA00Q5_TENANT_ADMIN_PASSWORD"
      ),
      timeout: actionTimeout
    });
    const positionType = required(
      environ,
      "NEX_MYBEE_W80_CA00Q5_ACCOUNTING_POSITION_TYPE"
    );
    const effectiveFrom = required(
      environ,
      "NEX_MYBEE_W80_CA00Q5_POLICY_EFFECTIVE_FROM"
    );
    const payload = {
      approval_policy_id: stableUuid(
        "ca00q5-accounting-policy",
        tenantId,
        positionType
      ),
      policy_key: "finance.accounting-posting.default",
      version: 1,
      name: "회계 전표 승인 기본 정책",
      approval_domain: "BUSINESS_FORMAL",
      transaction_type: "ACCOUNTING_POSTING",
      status: "ACTIVE",
      effective_from: `${effectiveFrom}T00:00:00Z`,
      stages: [{
        position_type: positionType,
        quorum_count: 1,
        separation_policy: "REQUESTER_EXCLUDED",
        routing_mode: "AUTHORITY_ROLE",
        authority_role: "finance_approver"
      }]
    };
    const path =
      `/ae-api/api/v1/administration/tenants/${tenantId}/approval-policies`;
    const created = await fetchJson(page, path, payload);
    const replay = await fetchJson(page, path, payload);
    if (
      created.status !== 200 || replay.status !== 200 ||
      typeof created.body?.replay !== "boolean" ||
      replay.body?.replay !== true ||
      typeof created.body?.policy_hash !== "string" ||
      created.body.policy_hash !== replay.body?.policy_hash
    ) {
      throw new Error(
        `AccountingPolicyRegistrationFailed:${created.status}:${replay.status}`
      );
    }
    await logout(page, actionTimeout);
    return {
      status: "PASS",
      policy_id: payload.approval_policy_id,
      policy_hash: created.body.policy_hash,
      transaction_type: payload.transaction_type,
      position_type: positionType,
      authority_role: "finance_approver",
      initially_created: created.body.replay === false,
      exact_replay: true
    };
  } finally {
    await context.close();
  }
}

async function fetchJson(page, path, payload) {
  return page.evaluate(async ({ requestPath, requestBody }) => {
    const response = await fetch(requestPath, {
      method: "POST",
      credentials: "same-origin",
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json"
      },
      body: JSON.stringify(requestBody)
    });
    let body = {};
    try { body = await response.json(); } catch { body = {}; }
    return { status: response.status, body };
  }, { requestPath: path, requestBody: payload });
}

export function q5Checks(results) {
  const result = results[0] ?? {};
  const documents = result.accounting_documents ?? [];
  const finalPair = documents.slice(-2);
  return {
    one_dinner_voucher_journey: results.length === 1,
    accounting_rejection_then_correction:
      result.outcome === "ACCOUNTING_CORRECTION" &&
      result.correction_cycle === 1,
    approved_business_envelope_used:
      result.approved_envelope_present === true,
    spend_evidence_ready_before_voucher:
      result.spend_evidence_ready === true,
    voucher_materialized: result.voucher_created === true,
    corrected_latest_revision_posted:
      result.terminal_status === "SUCCEEDED",
    accounting_and_write_domains_completed:
      finalPair.map(item => item.approval_domain).join(",") ===
        "BUSINESS_FORMAL,NSL_WRITE",
    exact_decision_replays:
      result.decision_replay_statuses?.every(status => status === 200) === true,
    screen_evidence_retained: result.screen_capture_count > 0
  };
}

export async function runDinnerVoucherJourney({
  environ = process.env,
  importPlaywright
} = {}) {
  return runExpenseVoucherJourneys({
    environ,
    importPlaywright,
    expectedScenarioCount: 1,
    checkResults: q5Checks,
    schemaVersion: W80_CA00Q5_SCHEMA_VERSION,
    screenPrefix: "w80-ca00q5"
  });
}

export async function runExpenseVoucherJourneys({
  environ = process.env,
  importPlaywright,
  expectedScenarioCount,
  checkResults,
  schemaVersion,
  screenPrefix
}) {
  const scenarios = required(environ, "NEX_MYBEE_W80_CA00Q5_SCENARIOS_JSON");
  const businessApprovers = required(
    environ,
    "NEX_MYBEE_W80_CA00Q5_BUSINESS_APPROVERS_JSON"
  );
  const mapped = {
    ...environ,
    NEX_MYBEE_W80_CA00G7_WEB_URL: required(
      environ,
      "NEX_MYBEE_W80_CA00Q5_WEB_URL"
    ),
    NEX_MYBEE_W80_CA00G7_TENANT_ID: required(
      environ,
      "NEX_MYBEE_W80_CA00Q5_TENANT_ID"
    ),
    NEX_MYBEE_W80_CA00G7_SCENARIOS_JSON: scenarios,
    NEX_MYBEE_W80_CA00G7_REQUESTER_EMPLOYEE_ID: required(
      environ,
      "NEX_MYBEE_W80_CA00Q5_REQUESTER_EMPLOYEE_ID"
    ),
    NEX_MYBEE_W80_CA00G7_REQUESTER_PASSWORD: required(
      environ,
      "NEX_MYBEE_W80_CA00Q5_REQUESTER_PASSWORD"
    ),
    NEX_MYBEE_W80_CA00G7_REQUESTER_SUBJECT_ID: required(
      environ,
      "NEX_MYBEE_W80_CA00Q5_REQUESTER_SUBJECT_ID"
    ),
    NEX_MYBEE_W80_CA00G7_REQUESTER_DISPLAY_NAME: String(
      environ.NEX_MYBEE_W80_CA00Q5_REQUESTER_DISPLAY_NAME ?? ""
    ).trim(),
    NEX_MYBEE_W80_CA00G7_BUSINESS_EMPLOYEE_ID: required(
      environ,
      "NEX_MYBEE_W80_CA00Q5_BUSINESS_EMPLOYEE_ID"
    ),
    NEX_MYBEE_W80_CA00G7_BUSINESS_PASSWORD: required(
      environ,
      "NEX_MYBEE_W80_CA00Q5_BUSINESS_PASSWORD"
    ),
    NEX_MYBEE_W80_CA00G7_BUSINESS_SUBJECT_ID: required(
      environ,
      "NEX_MYBEE_W80_CA00Q5_BUSINESS_SUBJECT_ID"
    ),
    NEX_MYBEE_W80_CA00G7_BUSINESS_APPROVERS_JSON: businessApprovers,
    NEX_MYBEE_W80_CA00G7_ACCOUNTING_EMPLOYEE_ID: required(
      environ,
      "NEX_MYBEE_W80_CA00Q5_ACCOUNTING_EMPLOYEE_ID"
    ),
    NEX_MYBEE_W80_CA00G7_ACCOUNTING_PASSWORD: required(
      environ,
      "NEX_MYBEE_W80_CA00Q5_ACCOUNTING_PASSWORD"
    ),
    NEX_MYBEE_W80_CA00G7_SCREENSHOT_DIR: required(
      environ,
      "NEX_MYBEE_W80_CA00Q5_SCREENSHOT_DIR"
    )
  };
  return runProtectedMatrix({
    environ: mapped,
    importPlaywright,
    expectedScenarioCount,
    checkResults,
    schemaVersion,
    screenPrefix,
    beforeScenarios: registerAccountingApprovalPolicy
  });
}

function required(environ, name) {
  const value = String(environ[name] ?? "").trim();
  if (!value) throw new Error(`Q5RequiredEnvironmentMissing:${name}`);
  return value;
}

export async function main(output = console.log) {
  const evidence = await runDinnerVoucherJourney();
  output(JSON.stringify(evidence));
  return evidence.status === "PASS" ? 0 : 1;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  process.exitCode = await main();
}
