import assert from "node:assert/strict";
import test from "node:test";

import {
  equivalentOwnerProjection,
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
