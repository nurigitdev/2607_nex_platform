import assert from "node:assert/strict";
import test from "node:test";

import {
  assertSessionIdentity,
  futureKoreanDate,
  isTransientBrowserFetch,
  moneyInputMatches,
  parseBusinessApprovers,
  parseProtectedScenarios,
  protectedSpendEvidenceFile,
  protectedMatrixChecks,
  readPendingApprovalGatesOrNull,
  runProtectedMatrix,
  splitSpendAmount
} from "../scripts/runMyBeeW80Ca00G7ProtectedMatrix.mjs";

test("requester session identity requires exact account and display name", async () => {
  const observed = [];
  const page = {
    getByText(label, options) {
      observed.push({ label, options });
      return {
        async waitFor(waitOptions) {
          observed.push(waitOptions);
        }
      };
    }
  };

  assert.equal(
    await assertSessionIdentity(page, "41063541", "장수빈", 5000),
    true
  );
  assert.deepEqual(observed, [
    { label: "41063541(장수빈)", options: { exact: true } },
    { state: "visible", timeout: 5000 }
  ]);
});

test("proposal review derives a stable Korean future date", () => {
  assert.equal(
    futureKoreanDate(30, new Date("2026-12-03T23:59:00Z")),
    "2027/01/02"
  );
});

test("only transient browser fetch failures are retryable", () => {
  assert.equal(isTransientBrowserFetch(new TypeError("Failed to fetch")), true);
  assert.equal(isTransientBrowserFetch(new Error("VoucherListUnavailable")), false);
});

test("transient approval reads wait once while hard failures remain terminal", async () => {
  let waited = 0;
  assert.equal(
    await readPendingApprovalGatesOrNull(
      async () => { throw new TypeError("Failed to fetch"); },
      async () => { waited += 1; }
    ),
    null
  );
  assert.equal(waited, 1);
  assert.deepEqual(
    await readPendingApprovalGatesOrNull(
      async () => [{ gate: { gate_id: "one" } }],
      async () => {}
    ),
    [{ gate: { gate_id: "one" } }]
  );
  await assert.rejects(
    () => readPendingApprovalGatesOrNull(
      async () => { throw new Error("ApprovalAuthorizationDenied"); },
      async () => {}
    ),
    /ApprovalAuthorizationDenied/
  );
});

const scenarios = [
  ["one-stage-success", 1, "ENVELOPE_ONLY"],
  ["two-stage-success", 2, "ENVELOPE_ONLY"],
  ["three-stage-success", 3, "JOURNAL_SUCCESS"],
  ["middle-stage-rejection", 3, "MIDDLE_REJECTION"],
  ["final-stage-rejection", 3, "FINAL_REJECTION"],
  ["accounting-correction", 3, "ACCOUNTING_CORRECTION"]
].map(([scenario_id, expected_business_stages, outcome]) => ({
  scenario_id,
  expected_business_stages,
  outcome,
  prompt: `충분히 긴 보호 acceptance prompt ${scenario_id}`
}));

test("scenario contract admits exactly the six protected journeys", () => {
  const parsed = parseProtectedScenarios(JSON.stringify(scenarios));
  assert.equal(parsed.length, 6);
  assert.deepEqual(parsed.map(item => item.expectedStages), [1, 2, 3, 3, 3, 3]);
  assert.throws(
    () => parseProtectedScenarios(JSON.stringify(scenarios.slice(0, 5))),
    /ScenarioCountInvalid/
  );
  assert.throws(
    () => parseProtectedScenarios(JSON.stringify([...scenarios.slice(0, 5), scenarios[0]])),
    /ScenarioInvalid6/
  );
});

test("generic journey mode admits one scenario and distinct stage principals", () => {
  const parsed = parseProtectedScenarios(JSON.stringify([scenarios[1]]), 1);
  const approvers = parseBusinessApprovers(JSON.stringify([
    { employee_id: "8201", subject_id: "employee-8201", password: "one" },
    { employee_id: "8202", subject_id: "employee-8202", password: "two" }
  ]));

  assert.equal(parsed.length, 1);
  assert.equal(parsed[0].expectedStages, 2);
  assert.deepEqual(approvers.map(item => item.subjectId), [
    "employee-8201",
    "employee-8202"
  ]);
  assert.throws(
    () => parseBusinessApprovers(JSON.stringify([
      { employee_id: "8201", subject_id: "employee-8201", password: "one" },
      { employee_id: "8201", subject_id: "employee-8202", password: "two" }
    ])),
    /BusinessApproversInvalid/
  );
});

test("spend allocation is deterministic and preserves currency minor units", () => {
  assert.deepEqual(splitSpendAmount("10000.0000", "KRW", 3), ["3334", "3333", "3333"]);
  assert.deepEqual(splitSpendAmount("10.01", "USD", 2), ["5.01", "5.00"]);
  assert.deepEqual(splitSpendAmount("600", "JPY", 1), ["600"]);
  assert.throws(() => splitSpendAmount("0.01", "USD", 2), /SpendAllocationAmountTooSmall/);
  assert.throws(() => splitSpendAmount("1.001", "USD", 1), /SpendAllocationPrecisionInvalid/);
});

test("pre-populated money input is not appended during spend review", () => {
  assert.equal(moneyInputMatches("15,000,000", "15000000"), true);
  assert.equal(moneyInputMatches("5.00", "5.0000"), true);
  assert.equal(moneyInputMatches("", "15000000"), false);
  assert.equal(moneyInputMatches("1,500,000,015,000,000", "15000000"), false);
});

test("protected spend evidence uses an admitted private attachment media type", () => {
  const evidence = protectedSpendEvidenceFile("journal-success");
  assert.equal(evidence.name, "receipt-journal-success.pdf");
  assert.equal(evidence.mimeType, "application/pdf");
  assert.equal(evidence.buffer.subarray(0, 8).toString("utf8"), "%PDF-1.4");
});

test("matrix checks require tier routes, terminal rejections, correction, replay, and screens", () => {
  const results = scenarios.map((scenario, index) => ({
    scenario_id: scenario.scenario_id,
    outcome: scenario.outcome,
    business_stage_count: scenario.expected_business_stages,
    approved_envelope_present: !scenario.outcome.endsWith("REJECTION"),
    spend_evidence_ready: !scenario.outcome.endsWith("REJECTION"),
    voucher_created: !scenario.outcome.endsWith("REJECTION"),
    rejected_stage: scenario.outcome === "MIDDLE_REJECTION" ? 2
      : scenario.outcome === "FINAL_REJECTION" ? 3 : null,
    terminal_status: scenario.outcome === "JOURNAL_SUCCESS" ||
      scenario.outcome === "ACCOUNTING_CORRECTION" ? "SUCCEEDED" : "WAITING",
    correction_cycle: scenario.outcome === "ACCOUNTING_CORRECTION" ? 1 : 0,
    decision_replay_statuses: [200, 200],
    screen_capture_count: index + 1,
    accounting_documents: ["JOURNAL_SUCCESS", "ACCOUNTING_CORRECTION"].includes(scenario.outcome)
      ? [
        {
          approval_domain: "BUSINESS_FORMAL",
          project_code: "T001D260001",
          line_count: 2,
          evidence_name: `receipt-${scenario.scenario_id}.pdf`,
          evidence_names: [
            `corrected-receipt-${scenario.scenario_id}.pdf`,
            `receipt-${scenario.scenario_id}.pdf`
          ],
          evidence_count: 2,
          protected_evidence_verified: true,
          balanced: true,
          document_identity: "T001D260001:Candidate rev. 3"
        },
        {
          approval_domain: "NSL_WRITE",
          project_code: "T001D260001",
          line_count: 2,
          evidence_name: `receipt-${scenario.scenario_id}.pdf`,
          evidence_names: [`receipt-${scenario.scenario_id}.pdf`],
          evidence_count: 1,
          protected_evidence_verified: true,
          balanced: true,
          document_identity: "T001D260001:Candidate rev. 3"
        }
      ]
      : []
  }));
  const checks = protectedMatrixChecks(results);
  assert.equal(Object.values(checks).every(Boolean), true);
  assert.equal(
    protectedMatrixChecks(results.map((item, index) =>
      index === 5 ? { ...item, correction_cycle: 0 } : item
    )).correction_used_latest_revision,
    false
  );
  const drifted = results.map((item, index) => index === 2
    ? {
      ...item,
      accounting_documents: item.accounting_documents.map((document, documentIndex) =>
        documentIndex === 1 ? { ...document, document_identity: "drift" } : document
      )
    }
    : item);
  assert.equal(
    protectedMatrixChecks(drifted).voucher_shaped_accounting_projection_visible,
    false
  );
});

test("runner fails closed before browser launch when required configuration is absent", async () => {
  const result = await runProtectedMatrix({ environ: {} });
  assert.equal(result.status, "FAIL");
  assert.equal(result.failure_code, "ProtectedMatrixRequiredEnvMissing");
  assert.equal(result.observations.missing_count > 0, true);
});
