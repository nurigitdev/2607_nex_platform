#!/usr/bin/env node
import { pathToFileURL } from "node:url";

import {
  runExpenseVoucherJourneys
} from "./runMyBeeW80Ca00Q5DinnerVoucher.mjs";

export const W80_CA00Q6_SCHEMA_VERSION =
  "mybee_w80_ca00q6_taxi_voucher.v1";

const ENV_SUFFIXES = [
  "WEB_URL",
  "SCREENSHOT_DIR",
  "TENANT_ID",
  "SCENARIOS_JSON",
  "REQUESTER_EMPLOYEE_ID",
  "REQUESTER_SUBJECT_ID",
  "REQUESTER_DISPLAY_NAME",
  "REQUESTER_PASSWORD",
  "BUSINESS_EMPLOYEE_ID",
  "BUSINESS_SUBJECT_ID",
  "BUSINESS_PASSWORD",
  "BUSINESS_APPROVERS_JSON",
  "ACCOUNTING_EMPLOYEE_ID",
  "ACCOUNTING_PASSWORD",
  "TENANT_ADMIN_EMPLOYEE_ID",
  "TENANT_ADMIN_PASSWORD",
  "ACCOUNTING_POSITION_TYPE",
  "POLICY_EFFECTIVE_FROM"
];

function correctedVoucherChecks(item) {
  const finalPair = (item.accounting_documents ?? []).slice(-2);
  return {
    accounting_correction_completed: item.outcome === "ACCOUNTING_CORRECTION",
    one_correction_cycle_completed: item.correction_cycle === 1,
    approved_envelope_present: item.approved_envelope_present === true,
    spend_evidence_ready: item.spend_evidence_ready === true,
    voucher_created: item.voucher_created === true,
    terminal_succeeded: item.terminal_status === "SUCCEEDED",
    decision_replays_exact: item.decision_replay_statuses?.every(
      status => status === 200
    ) === true,
    accounting_domains_sequential:
      finalPair.map(document => document.approval_domain).join(",") ===
      "BUSINESS_FORMAL,NSL_WRITE",
    screen_evidence_present: item.screen_capture_count > 0
  };
}

function correctedVoucher(item) {
  return Object.values(correctedVoucherChecks(item)).every(Boolean);
}

export function q6Checks(results) {
  const item = results[0] ?? {};
  return {
    one_product_voucher_journey: results.length === 1,
    ...correctedVoucherChecks(item),
    bounded_product_identities_returned: [
      "proposal_id",
      "approved_envelope_id",
      "spend_execution_id",
      "candidate_id",
      "interaction_id"
    ].every(key => typeof item[key] === "string" && item[key].length > 0)
  };
}

export function q6PairChecks(results) {
  const identities = key => results.map(item => item[key]);
  const independentlyIdentified = key => {
    const values = identities(key);
    return values.every(value => typeof value === "string" && value.length > 0) &&
      new Set(values).size === results.length;
  };
  return {
    dinner_and_taxi_completed: results.length === 2 &&
      new Set(results.map(item => item.scenario_id)).size === 2,
    both_follow_product_correction_contract: results.every(correctedVoucher),
    independent_proposals: independentlyIdentified("proposal_id"),
    independent_approved_envelopes: independentlyIdentified("approved_envelope_id"),
    independent_spend_executions: independentlyIdentified("spend_execution_id"),
    independent_voucher_candidates: independentlyIdentified("candidate_id"),
    independent_interactions: independentlyIdentified("interaction_id")
  };
}

export function mapQ6Environment(environ) {
  const mapped = { ...environ };
  for (const suffix of ENV_SUFFIXES) {
    const value = environ[`NEX_MYBEE_W80_CA00Q6_${suffix}`];
    if (value !== undefined) {
      mapped[`NEX_MYBEE_W80_CA00Q5_${suffix}`] = value;
    }
  }
  return mapped;
}

export async function runTaxiVoucherJourney({
  environ = process.env,
  importPlaywright
} = {}) {
  const screenPrefix = String(
    environ.NEX_MYBEE_W80_CA00Q6_SCREEN_PREFIX ?? "w80-ca00q6"
  ).trim();
  if (!/^[a-z0-9][a-z0-9-]{2,95}$/.test(screenPrefix)) {
    throw new Error("Q6ScreenPrefixInvalid");
  }
  return runExpenseVoucherJourneys({
    environ: mapQ6Environment(environ),
    importPlaywright,
    expectedScenarioCount: 1,
    checkResults: q6Checks,
    schemaVersion: W80_CA00Q6_SCHEMA_VERSION,
    screenPrefix
  });
}

export async function main(output = console.log) {
  const evidence = await runTaxiVoucherJourney();
  output(JSON.stringify(evidence));
  return evidence.status === "PASS" ? 0 : 1;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  process.exitCode = await main();
}
