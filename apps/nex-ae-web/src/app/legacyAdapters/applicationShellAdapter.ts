import {
  buildApplicationShellSummary,
  resolveApplicationShell,
} from "../../applicationShell.js";

interface LegacyApplicationShell {
  readonly application_shell_schema_version: string;
  readonly authenticated: boolean;
  readonly activeView: string | null;
  readonly allowedViews: readonly string[];
  readonly operationsVisible: boolean;
  readonly navigation: readonly LegacyNavigationItem[];
}

interface LegacyNavigationLink {
  readonly kind: "LINK";
  readonly id: string;
  readonly label: string;
  readonly view: string;
}

interface LegacyNavigationGroup {
  readonly kind: "GROUP";
  readonly id: string;
  readonly label: string;
  readonly children: readonly LegacyNavigationLink[];
}

type LegacyNavigationItem = LegacyNavigationLink | LegacyNavigationGroup;

export interface ApplicationNavigationLink {
  readonly kind: "LINK";
  readonly id: string;
  readonly label: string;
  readonly path: string;
  readonly view: string;
}

export interface ApplicationNavigationGroup {
  readonly kind: "GROUP";
  readonly id: string;
  readonly label: string;
  readonly children: readonly ApplicationNavigationLink[];
}

export type ApplicationNavigationItem =
  | ApplicationNavigationLink
  | ApplicationNavigationGroup;

export interface ApplicationShellProjection {
  readonly schemaVersion: string;
  readonly authenticated: boolean;
  readonly currentView: string;
  readonly defaultView: string;
  readonly allowedViews: readonly string[];
  readonly operationsVisible: boolean;
  readonly navigation: readonly ApplicationNavigationItem[];
}

export function projectApplicationShell({
  sessionState,
  requestedView,
}: {
  readonly sessionState: unknown;
  readonly requestedView?: string;
}): ApplicationShellProjection {
  const resolveShell = resolveApplicationShell as unknown as (options: {
    sessionState: unknown;
    requestedView?: string;
  }) => LegacyApplicationShell;
  const shell = resolveShell({ sessionState, requestedView });
  const summary = buildApplicationShellSummary(shell);

  return Object.freeze({
    schemaVersion: summary.application_shell_schema_version,
    authenticated: summary.authenticated,
    currentView: summary.active_view ?? "login",
    defaultView: shell.authenticated ? "workspace" : "login",
    allowedViews: Object.freeze(
      shell.authenticated ? [...shell.allowedViews] : ["login"],
    ),
    operationsVisible: summary.operations_visible,
    navigation: Object.freeze(shell.navigation.map(projectNavigationItem)),
  });
}

function projectNavigationItem(item: LegacyNavigationItem): ApplicationNavigationItem {
  if (item.kind === "LINK") return projectNavigationLink(item);
  return Object.freeze({
    kind: "GROUP" as const,
    id: item.id,
    label: item.label,
    children: Object.freeze(item.children.map(projectNavigationLink)),
  });
}

function projectNavigationLink(item: LegacyNavigationLink): ApplicationNavigationLink {
  return Object.freeze({
    kind: "LINK" as const,
    id: item.id,
    label: item.label,
    path: `/${item.view}`,
    view: item.view,
  });
}
