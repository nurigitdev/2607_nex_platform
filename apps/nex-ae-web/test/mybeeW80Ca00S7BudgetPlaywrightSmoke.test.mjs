import assert from "node:assert/strict";
import test from "node:test";

import { budgetPlaywrightChecks } from "../scripts/runMyBeeW80Ca00S7BudgetPlaywrightSmoke.mjs";

test("W80-CA00S.7 Playwright checks fail closed and admit the complete projection", () => {
  const base = { login_count: 2, request_paths: ["/ae-api/api/v1/project-budgets/overview?fiscal_year=2026"], project_code_visible: true, account_code_visible: true, authority_id_visible: false, posting_policy_visible: true, partitioned_views_visible: true, transfer_source_visible: true, desktop_overflow: false, mobile_overflow: false, screenshot_count: 2 };
  assert.ok(Object.values(budgetPlaywrightChecks(base)).every(Boolean));
  assert.equal(budgetPlaywrightChecks({ ...base, authority_id_visible: true }).authority_ids_not_rendered, false);
  assert.equal(budgetPlaywrightChecks({ ...base, request_paths: ["http://eos/internal"] }).ae_facade_only, false);
});
