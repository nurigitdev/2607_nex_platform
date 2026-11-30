import assert from "node:assert/strict";
import test from "node:test";

import {
  formatSummary,
  protectedClosureChecks,
} from "../scripts/runMyBeeW80Ca00K5ProtectedClosure.mjs";

function completeObservation() {
  return {
    login_count: 2,
    request_paths: [
      "/ae-api/api/v1/auth/session/login",
      "/ae-api/api/v1/projects",
      "/ae-api/api/v1/projects",
    ],
    project_code_rendered: true,
    project_uuid_rendered: false,
    electronic_approval_children: 3,
    operations_visible: false,
    direct_link_compatible: true,
    compact_drawer_rendered: true,
    drawer_escape_restores_focus: true,
    route_navigation_closes_drawer: true,
    screenshot_count: 5,
  };
}

test("K5 closure requires owner-safe desktop and mobile evidence", () => {
  const checks = protectedClosureChecks(completeObservation());
  assert.equal(Object.values(checks).every(Boolean), true);
  assert.match(
    formatSummary({ status: "PASS", checks, observations: { screenshot_count: 5 } }),
    /checks=12 screenshots=5/,
  );
});

test("K5 closure fails on UUID exposure, admin navigation, or missing member facade", () => {
  const observation = completeObservation();
  observation.project_uuid_rendered = true;
  observation.operations_visible = true;
  observation.request_paths = ["/ae-api/api/v1/auth/session/login"];
  const checks = protectedClosureChecks(observation);
  assert.equal(checks.project_uuid_is_opaque, false);
  assert.equal(checks.operations_hidden_for_employee, false);
  assert.equal(checks.owner_project_facade_used, false);
});
