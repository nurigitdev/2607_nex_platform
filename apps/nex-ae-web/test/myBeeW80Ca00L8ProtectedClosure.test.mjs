import assert from "node:assert/strict";
import test from "node:test";

import {
  W80_CA00L8_PLAYWRIGHT_SCHEMA_VERSION,
  formatSummary,
  protectedClosureChecks,
} from "../scripts/runMyBeeW80Ca00L8ProtectedClosure.mjs";

test("W80 CA00L8 closure requires the complete user-safe lineage projection", () => {
  const checks = protectedClosureChecks({
    login_count: 1,
    request_paths: [
      "/ae-api/api/v1/session",
      "/ae-api/api/v1/session/login",
      "/ae-api/api/v1/projects",
      "/ae-api/api/v1/projects/VO00D260001/expense-lineage",
    ],
    request_urls: [
      "/ae-api/api/v1/projects/VO00D260001/expense-lineage?business_number=VO00-NVT0-BP-2026-000001",
    ],
    project_code_rendered: true,
    project_uuid_rendered: false,
    operational_measure_count: 3,
    accounting_measure_count: 3,
    business_number_count: 4,
    screenshot_count: 2,
  });

  assert.equal(W80_CA00L8_PLAYWRIGHT_SCHEMA_VERSION, "mybee_w80_ca00l8_playwright_closure.v1");
  assert.ok(Object.values(checks).every(Boolean));
  assert.equal(
    formatSummary({ status: "PASS", checks, observations: { screenshot_count: 2 } }),
    `mybee_w80_ca00l8_playwright=pass checks=${Object.keys(checks).length} screenshots=2`,
  );
});

test("W80 CA00L8 closure fails when UUIDs or incomplete number lineage are visible", () => {
  const checks = protectedClosureChecks({
    login_count: 1,
    request_paths: ["/ae-api/api/v1/projects"],
    request_urls: [],
    project_code_rendered: true,
    project_uuid_rendered: true,
    operational_measure_count: 3,
    accounting_measure_count: 3,
    business_number_count: 3,
    screenshot_count: 2,
  });

  assert.equal(checks.project_uuid_is_opaque, false);
  assert.equal(checks.complete_business_number_lineage, false);
  assert.equal(formatSummary({ status: "FAIL" }), "mybee_w80_ca00l8_playwright=fail reason=checks_failed");
});
