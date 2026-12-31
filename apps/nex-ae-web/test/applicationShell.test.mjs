import assert from "node:assert/strict";
import test from "node:test";

import {
  AE_WEB_DEFAULT_VIEW,
  AE_WEB_AUTHENTICATED_VIEWS,
  AE_WEB_HIDDEN_VIEW_OWNERS,
  AE_WEB_NAVIGATION_SCHEMA_VERSION,
  admittedApplicationNavigation,
  allowedApplicationViews,
  buildApplicationShellSummary,
  canAccessAttendanceOperations,
  canAccessAttendanceSelf,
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
    navigable_view_count: AE_WEB_AUTHENTICATED_VIEWS.length - Object.keys(AE_WEB_HIDDEN_VIEW_OWNERS).length,
    hidden_view_count: Object.keys(AE_WEB_HIDDEN_VIEW_OWNERS).length
  });
  const employeeNavigation = admittedApplicationNavigation(session());
  assert.deepEqual(employeeNavigation.map(item => item.id), [
    "workspace",
    "project",
    "electronic-approval",
    "accounting",
    "documents"
  ]);
  assert.equal(employeeNavigation.some(item => item.id === "attendance"), false);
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

test("payroll navigation requires its exact scope independently from administrative roles", () => {
  const payroll = session("authenticated", ["employee"], ["hr:payroll-attendance:read"]);
  assert.deepEqual(admittedApplicationNavigation(payroll).find(item => item.id === "attendance").children.map(item => item.view), ["payroll-attendance"]);
  for (const state of [session(), session("authenticated", ["admin"], ["hr:attendance:review"]), session("expired", ["employee"], payroll.scopes)]) {
    assert.equal(allowedApplicationViews(state).includes("payroll-attendance"), false);
  }
});

test("attendance operations require an explicit current HR scope", () => {
  const employee = session();
  const operator = session("authenticated", ["employee"], ["hr:attendance:review"]);
  assert.equal(canAccessAttendanceOperations(employee), false);
  assert.equal(canAccessAttendanceOperations(operator), true);
  assert.deepEqual(
    admittedApplicationNavigation(operator)
      .find(item => item.id === "attendance")
      .children.map(item => item.view),
    ["attendance-operations"]
  );
});

test("attendance self requires a current explicit SELF scope, never a role", () => {
  for (const roles of [["employee"], ["admin"], ["operator"], ["tenant-admin"], ["platform-admin"]]) {
    const state = session("authenticated", roles, ["workspace:use"]);
    assert.equal(canAccessAttendanceSelf(state), false);
    assert.equal(allowedApplicationViews(state).includes("attendance"), false);
    assert.equal(admittedApplicationNavigation(state).some(item => item.children?.some(child => child.view === "attendance")), false);
  }
  for (const status of ["anonymous", "expired"]) {
    assert.equal(canAccessAttendanceSelf(session(status, ["employee"], ["hr:attendance:self:read"])), false);
  }
  const granted = session("authenticated", ["employee"], ["hr:attendance:self:read"]);
  assert.equal(canAccessAttendanceSelf(granted), true);
  assert.deepEqual(admittedApplicationNavigation(granted).find(item => item.id === "attendance").children.map(item => item.view), ["attendance"]);
  assert.equal(canAccessAttendanceOperations(granted), false);
  const both = { ...granted, scopes: [...granted.scopes, "hr:attendance:review"] };
  assert.deepEqual(admittedApplicationNavigation(both).find(item => item.id === "attendance").children.map(item => item.view), ["attendance", "attendance-operations"]);
  assert.equal(canAccessAttendanceSelf({ ...granted, scopes: [] }), false);
  assert.equal(canAccessAttendanceSelf(granted), true);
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
  const state = session("authenticated", ["admin"]);
  const shell = resolveApplicationShell({
    sessionState: state,
    requestedView: "operations"
  });
  assert.deepEqual(buildApplicationShellSummary(shell), {
    application_shell_schema_version: "ae_web_application_shell.w80_ca00za8.v1",
    authenticated: true,
    active_view: "operations",
    allowed_view_count: allowedApplicationViews(state).length,
    operations_visible: true,
    session_status: "authenticated"
  });
});
