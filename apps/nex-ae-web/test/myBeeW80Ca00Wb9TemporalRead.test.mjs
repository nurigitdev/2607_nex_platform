import assert from "node:assert/strict";
import test from "node:test";

import {
  equivalentOwnerProjection,
  temporalIntentAdmissionFailureMessage,
  temporalMenuFailureMessage,
  temporalResultFailureMessage,
  temporalReadCases
} from "../scripts/runMyBeeW80Ca00Wb9TemporalRead.mjs";

const ENV = Object.freeze({
  NEX_MYBEE_W80_CA00WB9_PROJECT_CODE: "VO00D260001",
  NEX_MYBEE_W80_CA00WB9_FISCAL_YEAR: "2026",
  NEX_MYBEE_W80_CA00WB9_PERIOD_NO: "11"
});

test("temporal cases cover four canonical operations without reconcile", () => {
  const cases = temporalReadCases(ENV);
  assert.equal(cases.length, 5);
  assert.deepEqual(
    new Set(cases.map(value => value.operationId)),
    new Set([
      "PROJECT.PROJECT.LIST",
      "PROJECT.PROJECT.GET",
      "FINANCE.PROJECT_PNL.LIST",
      "FINANCE.PROJECT_PNL.GET"
    ])
  );
  assert.equal(cases.filter(value => value.operationId === "PROJECT.PROJECT.LIST").length, 2);
  assert.ok(cases.every(value => !value.prompt.includes("배부")));
  assert.ok(cases.every(value => !value.route.includes("internal")));
  assert.equal(
    cases.find(value => value.id === "project-pnl-detail").payload.project_code,
    "VO00D260001"
  );
  const pnlList = cases.find(value => value.id === "project-pnl-list");
  assert.match(pnlList.prompt, /2026 회계연도 기준/);
  assert.ok(!pnlList.prompt.includes("현재 결과"));
  assert.deepEqual(pnlList.payload.selector, {
    mode: "FISCAL_YEAR",
    fiscal_year: 2026
  });
});

test("menu and IA projections converge while hiding owner-only fields", () => {
  const owner = {
    items: [
      {
        project_code: "VO00D260001",
        project_name: "Voice Project",
        currency: "KRW",
        period_start: "2026-11-01",
        period_end: "2026-11-30",
        posted_revenue: "0.0000",
        posted_direct_cost: "165000.0000",
        posted_allocated_cost: "0.0000",
        posted_operating_result: "-165000.0000",
        project_id: "internal-only"
      }
    ]
  };
  const summary = {
    operation_id: "FINANCE.PROJECT_PNL.LIST",
    items: [
      {
        project_code: "VO00D260001",
        project_name: "Voice Project",
        currency: "KRW",
        period_label: "2026-11-01 ~ 2026-11-30",
        posted_revenue: "0.0000",
        posted_direct_cost: "165000.0000",
        posted_allocated_cost: "0.0000",
        posted_operating_result: "-165000.0000"
      }
    ]
  };

  assert.equal(
    equivalentOwnerProjection("FINANCE.PROJECT_PNL.LIST", owner, summary),
    true
  );
  assert.equal(
    equivalentOwnerProjection("FINANCE.PROJECT_PNL.GET", owner, summary),
    false
  );
});

test("menu failure keeps bounded owner error diagnostics", () => {
  const message = temporalMenuFailureMessage("project-current-list", {
    status: 503,
    payload: {
      error_code: "TEMPORAL_PROJECT_AUTHORITY_UNAVAILABLE",
      detail: `  OA historical\nProject authorization is unavailable ${"x".repeat(300)}`
    }
  });

  assert.match(
    message,
    /^TemporalMenuStatus:project-current-list:503:.*:OA historical Project/
  );
  assert.ok(message.length < 420);
  assert.equal(
    temporalMenuFailureMessage("project-current-list", { status: 503, payload: null }),
    "TemporalMenuStatus:project-current-list:503:UNKNOWN:no-detail"
  );
});

test("intent failure keeps bounded user-safe admission diagnostics", () => {
  const message = temporalIntentAdmissionFailureMessage("project-pnl-list", {
    status: 422,
    payload: {
      detail: {
        error_code: "CANDIDATE_CAPABILITY_UNKNOWN",
        detail: "PLAN capability differs from the typed operation binding."
      }
    }
  });

  assert.equal(
    message,
    "TemporalIntentAdmissionFailed:project-pnl-list:422:CANDIDATE_CAPABILITY_UNKNOWN:MISSING:PLAN capability differs from the typed operation binding."
  );
  assert.equal(
    temporalIntentAdmissionFailureMessage("project-pnl-list", {
      status: 503,
      payload: null
    }),
    "TemporalIntentAdmissionFailed:project-pnl-list:503:UNKNOWN:MISSING:no-detail"
  );
});

test("terminal failure keeps bounded status diagnostics without result payload", () => {
  const message = temporalResultFailureMessage("project-current-list", {
    execution_state: "FAILED",
    execution_phase: "RESULT_PUBLISH",
    result: {
      status: "FAILED",
      business_summary: {
        result_type: "MYBEE.TEMPORAL_READ",
        summary: { operation_id: "PROJECT.PROJECT.LIST", items: [{ private: "x" }] }
      }
    }
  });

  assert.equal(
    message,
    "TemporalResultInvalid:project-current-list:FAILED:RESULT_PUBLISH:FAILED:MYBEE.TEMPORAL_READ:PROJECT.PROJECT.LIST"
  );
  assert.ok(!message.includes("private"));
  assert.equal(
    temporalResultFailureMessage("project-current-list", null),
    "TemporalResultInvalid:project-current-list:UNKNOWN:UNKNOWN:MISSING:MISSING:MISSING"
  );
});
