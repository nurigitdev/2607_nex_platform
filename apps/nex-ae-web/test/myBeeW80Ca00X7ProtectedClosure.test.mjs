import assert from "node:assert/strict";
import test from "node:test";

import { protectedClosureChecks } from "../scripts/runMyBeeW80Ca00X7ProtectedClosure.mjs";

test("protected closure admits every platform and tenant boundary", () => {
  const checks = protectedClosureChecks({
    all_owner_trace_ready: true,
    detail_and_timeline_ready: true,
    slo_incident_ready: true,
    partial_source_visible: true,
    tenant_safe_projection_ready: true,
    tenant_platform_route_denied: true,
    cross_tenant_denied: true,
    diagnostic_payload_hidden: true,
    restart_projection_restored: true,
  });

  assert.equal(Object.values(checks).every(Boolean), true);
});

test("protected closure fails closed when partial or privacy evidence is absent", () => {
  const checks = protectedClosureChecks({
    all_owner_trace_ready: true,
    partial_source_visible: false,
    diagnostic_payload_hidden: false,
  });

  assert.equal(checks.all_owner_trace_ready, true);
  assert.equal(checks.partial_source_visible, false);
  assert.equal(checks.diagnostic_payload_hidden, false);
  assert.equal(Object.values(checks).every(Boolean), false);
});
