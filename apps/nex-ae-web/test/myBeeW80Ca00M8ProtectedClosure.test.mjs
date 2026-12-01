import assert from "node:assert/strict";
import test from "node:test";

import {
  W80_CA00M8_PLAYWRIGHT_SCHEMA_VERSION,
  formatSummary,
  protectedClosureChecks,
} from "../scripts/runMyBeeW80Ca00M8ProtectedClosure.mjs";

test("W80 CA00M8 closure requires role-separated protected administration", () => {
  const checks = protectedClosureChecks({
    login_count: 2,
    request_paths: Array.from({ length: 6 }, () => "/ae-api/api/v1/administration/capabilities"),
    platform_screen_visible: true,
    platform_control_visible: true,
    platform_tenant_lifecycle_visible: true,
    tenant_screen_visible: true,
    tenant_platform_menu_visible: false,
    tenant_direct_route_denied: true,
    soft_removal_explained: true,
    access_audit_visible: true,
    tenant_safe_observability_visible: true,
    private_provider_detail_visible: false,
    screenshot_count: 4,
  });

  assert.equal(W80_CA00M8_PLAYWRIGHT_SCHEMA_VERSION, "mybee_w80_ca00m8_playwright_closure.v1");
  assert.ok(Object.values(checks).every(Boolean));
  assert.equal(
    formatSummary({ status: "PASS", checks, observations: { screenshot_count: 4 } }),
    `mybee_w80_ca00m8_playwright=pass checks=${Object.keys(checks).length} screenshots=4`,
  );
});

test("W80 CA00M8 closure rejects leaked provider detail or Tenant Platform control", () => {
  const checks = protectedClosureChecks({
    login_count: 2,
    request_paths: Array.from({ length: 6 }, () => "/ae-api/api/v1/administration/capabilities"),
    platform_screen_visible: true,
    platform_control_visible: true,
    platform_tenant_lifecycle_visible: true,
    tenant_screen_visible: true,
    tenant_platform_menu_visible: true,
    tenant_direct_route_denied: false,
    soft_removal_explained: true,
    access_audit_visible: true,
    tenant_safe_observability_visible: true,
    private_provider_detail_visible: true,
    screenshot_count: 4,
  });

  assert.equal(checks.tenant_platform_menu_hidden, false);
  assert.equal(checks.tenant_direct_route_denied, false);
  assert.equal(checks.private_provider_detail_opaque, false);
  assert.equal(formatSummary({ status: "FAIL" }), "mybee_w80_ca00m8_playwright=fail reason=checks_failed");
});
