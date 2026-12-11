import assert from "node:assert/strict";
import test from "node:test";

import {
  AE_WEB_DEFAULT_VIEW,
  AE_WEB_NAVIGATION_SCHEMA_VERSION,
  admittedApplicationNavigation,
  allowedApplicationViews,
  buildApplicationShellSummary,
  canAccessPlatformAdministration,
  canAccessTenantAdministration,
  canAccessOperations,
  resolveApplicationShell,
  validateApplicationNavigation
} from "../src/applicationShell.js";

function session(status = "authenticated", roles = ["employee"], scopes = []) {
  return { status, roles, scopes };
}

test("anonymous and expired sessions expose only the authentication shell", () => {
  for (const status of ["anonymous", "expired"]) {
    const shell = resolveApplicationShell({
      sessionState: session(status),
      requestedView: "operations"
    });
    assert.equal(shell.authenticationVisible, true);
    assert.equal(shell.applicationVisible, false);
    assert.equal(shell.activeView, null);
    assert.deepEqual(shell.allowedViews, []);
  }
});

test("employee sessions default to workspace and cannot enter operations", () => {
  const shell = resolveApplicationShell({
    sessionState: session("authenticated", ["employee"]),
    requestedView: "operations"
  });
  assert.equal(shell.activeView, AE_WEB_DEFAULT_VIEW);
  assert.equal(shell.operationsVisible, false);
  assert.equal(shell.allowedViews.includes("approvals"), true);
  assert.equal(shell.allowedViews.includes("projects"), true);
  assert.equal(shell.allowedViews.includes("operations"), false);
});

test("navigation taxonomy assigns every view to one visible or hidden owner", () => {
  assert.deepEqual(validateApplicationNavigation(), {
    navigation_schema_version: AE_WEB_NAVIGATION_SCHEMA_VERSION,
    navigable_view_count: 13,
    hidden_view_count: 2
  });
  const employeeNavigation = admittedApplicationNavigation(session());
  assert.deepEqual(employeeNavigation.map(item => item.id), [
    "workspace",
    "project",
    "electronic-approval",
    "accounting",
    "documents"
  ]);
  assert.deepEqual(
    employeeNavigation.find(item => item.id === "project").children.map(item => item.view),
    ["projects", "project-applications", "project-budgets"]
  );
  assert.deepEqual(
    employeeNavigation.find(item => item.id === "electronic-approval").children.map(item => item.view),
    ["proposals", "electronic-approval", "approvals"]
  );
  assert.equal(employeeNavigation.some(item => item.id === "operations"), false);
  assert.equal(admittedApplicationNavigation(session("anonymous")).length, 0);
});

test("server-issued scopes independently admit Platform and Tenant administration", () => {
  const platform = session("authenticated", ["employee"], ["platform:tenant:admin"]);
  const tenant = session("authenticated", ["employee"], ["tenant:identity:admin"]);
  assert.equal(canAccessPlatformAdministration(platform), true);
  assert.equal(canAccessTenantAdministration(platform), false);
  assert.equal(canAccessPlatformAdministration(tenant), false);
  assert.equal(canAccessTenantAdministration(tenant), true);
  assert.equal(allowedApplicationViews(platform).includes("platform-administration"), true);
  assert.equal(allowedApplicationViews(tenant).includes("tenant-administration"), true);
  assert.deepEqual(
    admittedApplicationNavigation(tenant)
      .find(item => item.id === "administration")
      .children.map(item => item.view),
    ["tenant-administration"]
  );
});

test("admin and operator roles can enter the operations view case-insensitively", () => {
  for (const role of ["admin", "OPERATOR"]) {
    const state = session("authenticated", [role]);
    assert.equal(canAccessOperations(state), true);
    assert.equal(allowedApplicationViews(state).includes("operations"), true);
    assert.equal(
      resolveApplicationShell({ sessionState: state, requestedView: "operations" })
        .activeView,
      "operations"
    );
  }
});

test("unknown views fall back to workspace without broadening access", () => {
  const shell = resolveApplicationShell({
    sessionState: session(),
    requestedView: "internal-service-map"
  });
  assert.equal(shell.activeView, "workspace");
  assert.equal(shell.operationsVisible, false);
});

test("shell summary contains routing metadata but no roles or identity", () => {
  const shell = resolveApplicationShell({
    sessionState: session("authenticated", ["admin"]),
    requestedView: "operations"
  });
  assert.deepEqual(buildApplicationShellSummary(shell), {
    application_shell_schema_version: "ae_web_application_shell.w80_ca00k.v1",
    authenticated: true,
    active_view: "operations",
    allowed_view_count: 13,
    operations_visible: true,
    session_status: "authenticated"
  });
});
