import assert from "node:assert/strict";
import test from "node:test";

import {
  formatSummary,
  protectedClosureChecks,
} from "../scripts/runMyBeeW80Ca00J6ProtectedClosure.mjs";

function completeObservation() {
  return {
    login_count: 1,
    request_paths: ["/ae-api/session/login", "/ae-api/api/v1/electronic-approval/catalog"],
    active_selector_rendered: true,
    inactive_selector_hidden: true,
    create_count: 1,
    create_automatic_submission: false,
    approval_line_rendered: true,
    submit_count: 1,
    submitted_status_rendered: true,
    rejection_reason_rendered: true,
    currency_presentations: [
      "KRW 1,234,567",
      "USD 1,234.50",
      "JPY 1,234,567",
      "CNY 1,234.50",
      "VND 1,234,567",
    ],
    screenshot_count: 6,
  };
}

test("protected closure requires every authenticated screen and contract receipt", () => {
  const checks = protectedClosureChecks(completeObservation());
  assert.equal(Object.values(checks).every(Boolean), true);
  assert.match(
    formatSummary({ status: "PASS", checks, observations: { screenshot_count: 6 } }),
    /screenshots=6/,
  );
});

test("protected closure fails closed on automatic submission and missing currency evidence", () => {
  const observation = completeObservation();
  observation.create_automatic_submission = true;
  observation.currency_presentations = observation.currency_presentations.slice(0, 4);
  const checks = protectedClosureChecks(observation);
  assert.equal(checks.no_automatic_submission, false);
  assert.equal(checks.five_currency_presentations_rendered, false);
});
