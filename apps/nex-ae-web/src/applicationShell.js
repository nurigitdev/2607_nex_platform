export const AE_WEB_APPLICATION_SHELL_SCHEMA_VERSION =
  "ae_web_application_shell.w80_ca00za8.v1";
export const AE_WEB_NAVIGATION_SCHEMA_VERSION =
  "ae_web_navigation.w80_ca00za8.v1";

export const AE_WEB_DEFAULT_VIEW = "workspace";
export const AE_WEB_AUTHENTICATED_VIEWS = Object.freeze([
  "workspace",
  "projects",
  "project-applications",
  "project-budgets",
  "attendance",
  "attendance-operations",
  "payroll-attendance",
  "approvals",
  "proposals",
  "electronic-approval",
  "vouchers",
  "upload",
  "documents",
  "retrieval",
  "artifacts",
  "platform-administration",
  "tenant-administration",
  "operations"
]);

export const AE_WEB_NAVIGATION = deepFreeze([
  { kind: "LINK", id: "workspace", label: "워크스페이스", view: "workspace" },
  {
    kind: "GROUP",
    id: "attendance",
    label: "근태",
    children: [
      { kind: "LINK", id: "my-attendance", label: "내 근태", view: "attendance" },
      { kind: "LINK", id: "attendance-operations", label: "근태 운영", view: "attendance-operations" },
      { kind: "LINK", id: "payroll-attendance", label: "급여 근태 요약", view: "payroll-attendance" }
    ]
  },
  {
    kind: "GROUP",
    id: "project",
    label: "Project",
    children: [
      { kind: "LINK", id: "my-projects", label: "내 Project", view: "projects" },
      { kind: "LINK", id: "project-applications", label: "Project 신청", view: "project-applications" },
      { kind: "LINK", id: "project-budgets", label: "Project 예산", view: "project-budgets" }
    ]
  },
  {
    kind: "GROUP",
    id: "electronic-approval",
    label: "전자결재",
    children: [
      { kind: "LINK", id: "proposals", label: "품의서", view: "proposals" },
      { kind: "LINK", id: "electronic-approval-documents", label: "전자결재 문서", view: "electronic-approval" },
      { kind: "LINK", id: "approvals", label: "승인함", view: "approvals" }
    ]
  },
  {
    kind: "GROUP",
    id: "accounting",
    label: "회계",
    children: [
      { kind: "LINK", id: "vouchers", label: "전표 검토", view: "vouchers" }
    ]
  },
  {
    kind: "GROUP",
    id: "documents",
    label: "문서",
    children: [
      { kind: "LINK", id: "documents", label: "문서", view: "documents" },
      { kind: "LINK", id: "artifacts", label: "결과물", view: "artifacts" }
    ]
  },
  {
    kind: "GROUP",
    id: "administration",
    label: "관리",
    children: [
      { kind: "LINK", id: "platform-administration", label: "Platform 관리", view: "platform-administration" },
      { kind: "LINK", id: "tenant-administration", label: "Tenant 관리", view: "tenant-administration" },
      { kind: "LINK", id: "operations", label: "운영/진단", view: "operations" }
    ]
  }
]);

export const AE_WEB_HIDDEN_VIEW_OWNERS = Object.freeze({
  upload: "documents",
  retrieval: "documents"
});

const OPERATIONS_ROLES = new Set(["admin", "operator"]);
const PLATFORM_ADMINISTRATION_SCOPES = new Set([
  "platform:tenant:admin",
  "platform:operations:observe",
  "platform:operations:control"
]);
const TENANT_ADMINISTRATION_SCOPES = new Set([
  "tenant:identity:admin",
  "tenant:authorization:admin",
  "tenant:authorization:read",
  "tenant:audit:read",
  "tenant:operations:observe"
]);
const ATTENDANCE_OPERATIONS_SCOPES = new Set([
  "hr:attendance:review",
  "hr:attendance:team:read",
  "hr:attendance-period:close",
  "hr:attendance-period:preview",
  "hr:attendance-period:reopen"
]);

export function isAuthenticatedSession(sessionState) {
  return sessionState?.status === "authenticated";
}

export function canAccessOperations(sessionState) {
  if (!isAuthenticatedSession(sessionState)) return false;
  return hasAnyScope(sessionState, new Set([
    "platform:operations:observe",
    "platform:operations:control"
  ])) || (sessionState.roles || []).some(role =>
    OPERATIONS_ROLES.has(String(role).trim().toLowerCase())
  );
}

export function canAccessPlatformAdministration(sessionState) {
  return isAuthenticatedSession(sessionState) &&
    hasAnyScope(sessionState, PLATFORM_ADMINISTRATION_SCOPES);
}

export function canAccessTenantAdministration(sessionState) {
  return isAuthenticatedSession(sessionState) &&
    hasAnyScope(sessionState, TENANT_ADMINISTRATION_SCOPES);
}

export function canAccessAttendanceOperations(sessionState) {
  return isAuthenticatedSession(sessionState) &&
    hasAnyScope(sessionState, ATTENDANCE_OPERATIONS_SCOPES);
}

export function canAccessAttendanceSelf(sessionState) {
  return isAuthenticatedSession(sessionState) &&
    hasAnyScope(sessionState, new Set(["hr:attendance:self:read"]));
}

export function allowedApplicationViews(sessionState) {
  if (!isAuthenticatedSession(sessionState)) return [];
  return AE_WEB_AUTHENTICATED_VIEWS.filter(view => {
    if (view === "attendance") return canAccessAttendanceSelf(sessionState);
    if (view === "payroll-attendance") return hasAnyScope(sessionState, new Set(["hr:payroll-attendance:read"]));
    if (view === "operations") return canAccessOperations(sessionState);
    if (view === "platform-administration") {
      return canAccessPlatformAdministration(sessionState);
    }
    if (view === "tenant-administration") {
      return canAccessTenantAdministration(sessionState);
    }
    if (view === "attendance-operations") {
      return canAccessAttendanceOperations(sessionState);
    }
    return true;
  });
}

export function admittedApplicationNavigation(sessionState) {
  if (!isAuthenticatedSession(sessionState)) return [];
  const admittedViews = new Set(allowedApplicationViews(sessionState));
  return AE_WEB_NAVIGATION.flatMap(item => {
    if (item.kind === "LINK") {
      return admittedViews.has(item.view) ? [item] : [];
    }
    const children = item.children.filter(child => admittedViews.has(child.view));
    return children.length > 0
      ? [{ ...item, children: Object.freeze(children) }]
      : [];
  });
}

export function validateApplicationNavigation() {
  const owners = new Map();
  for (const item of AE_WEB_NAVIGATION) {
    const links = item.kind === "LINK" ? [item] : item.children;
    for (const link of links) {
      if (owners.has(link.view)) {
        throw new TypeError(`application view has multiple navigation owners: ${link.view}`);
      }
      owners.set(link.view, item.id);
    }
  }
  for (const [view, owner] of Object.entries(AE_WEB_HIDDEN_VIEW_OWNERS)) {
    if (owners.has(view)) {
      throw new TypeError(`hidden application view is also navigable: ${view}`);
    }
    if (!AE_WEB_NAVIGATION.some(item => item.id === owner)) {
      throw new TypeError(`hidden application view owner is unknown: ${view}`);
    }
    owners.set(view, owner);
  }
  const unknown = AE_WEB_AUTHENTICATED_VIEWS.filter(view => !owners.has(view));
  const extraneous = [...owners.keys()].filter(
    view => !AE_WEB_AUTHENTICATED_VIEWS.includes(view)
  );
  if (unknown.length > 0 || extraneous.length > 0) {
    throw new TypeError(
      `application navigation ownership mismatch: unknown=${unknown.join(",")} extraneous=${extraneous.join(",")}`
    );
  }
  return Object.freeze({
    navigation_schema_version: AE_WEB_NAVIGATION_SCHEMA_VERSION,
    navigable_view_count: AE_WEB_AUTHENTICATED_VIEWS.length - Object.keys(AE_WEB_HIDDEN_VIEW_OWNERS).length,
    hidden_view_count: Object.keys(AE_WEB_HIDDEN_VIEW_OWNERS).length
  });
}

export function resolveApplicationShell({
  sessionState,
  requestedView = AE_WEB_DEFAULT_VIEW
} = {}) {
  const authenticated = isAuthenticatedSession(sessionState);
  const allowedViews = allowedApplicationViews(sessionState);
  const normalizedRequestedView = AE_WEB_AUTHENTICATED_VIEWS.includes(requestedView)
    ? requestedView
    : AE_WEB_DEFAULT_VIEW;
  const activeView = authenticated && allowedViews.includes(normalizedRequestedView)
    ? normalizedRequestedView
    : authenticated
      ? AE_WEB_DEFAULT_VIEW
      : null;

  return {
    application_shell_schema_version: AE_WEB_APPLICATION_SHELL_SCHEMA_VERSION,
    authenticated,
    authenticationVisible: !authenticated,
    applicationVisible: authenticated,
    activeView,
    allowedViews,
    navigation: admittedApplicationNavigation(sessionState),
    operationsVisible: canAccessOperations(sessionState),
    sessionStatus: sessionState?.status || "anonymous"
  };
}

function deepFreeze(items) {
  return Object.freeze(items.map(item => Object.freeze(
    item.kind === "GROUP"
      ? { ...item, children: deepFreeze(item.children) }
      : { ...item }
  )));
}

function hasAnyScope(sessionState, admittedScopes) {
  return (sessionState.scopes || []).some(scope => admittedScopes.has(String(scope)));
}

validateApplicationNavigation();

export function buildApplicationShellSummary(shell) {
  return {
    application_shell_schema_version: shell.application_shell_schema_version,
    authenticated: shell.authenticated,
    active_view: shell.activeView,
    allowed_view_count: shell.allowedViews.length,
    operations_visible: shell.operationsVisible,
    session_status: shell.sessionStatus
  };
}
