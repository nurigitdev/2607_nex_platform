export const AE_WEB_APPLICATION_SHELL_SCHEMA_VERSION =
  "ae_web_application_shell.w80_ca00k.v1";
export const AE_WEB_NAVIGATION_SCHEMA_VERSION =
  "ae_web_navigation.w80_ca00k.v1";

export const AE_WEB_DEFAULT_VIEW = "workspace";
export const AE_WEB_AUTHENTICATED_VIEWS = Object.freeze([
  "workspace",
  "projects",
  "approvals",
  "proposals",
  "electronic-approval",
  "vouchers",
  "upload",
  "documents",
  "retrieval",
  "artifacts",
  "operations"
]);

export const AE_WEB_NAVIGATION = deepFreeze([
  { kind: "LINK", id: "workspace", label: "워크스페이스", view: "workspace" },
  {
    kind: "GROUP",
    id: "project",
    label: "Project",
    children: [
      { kind: "LINK", id: "my-projects", label: "내 Project", view: "projects" }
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
    id: "operations",
    label: "운영",
    children: [
      { kind: "LINK", id: "operations", label: "운영/진단", view: "operations" }
    ]
  }
]);

export const AE_WEB_HIDDEN_VIEW_OWNERS = Object.freeze({
  upload: "documents",
  retrieval: "documents"
});

const OPERATIONS_ROLES = new Set(["admin", "operator"]);

export function isAuthenticatedSession(sessionState) {
  return sessionState?.status === "authenticated";
}

export function canAccessOperations(sessionState) {
  if (!isAuthenticatedSession(sessionState)) return false;
  return (sessionState.roles || []).some(role =>
    OPERATIONS_ROLES.has(String(role).trim().toLowerCase())
  );
}

export function allowedApplicationViews(sessionState) {
  if (!isAuthenticatedSession(sessionState)) return [];
  return AE_WEB_AUTHENTICATED_VIEWS.filter(
    view => view !== "operations" || canAccessOperations(sessionState)
  );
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
