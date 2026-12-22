import {
  Archive,
  BriefcaseBusiness,
  CalendarClock,
  CalendarDays,
  ChevronDown,
  FileCheck2,
  FileText,
  FileSignature,
  Files,
  FolderKanban,
  Landmark,
  ListPlus,
  ReceiptText,
  Gauge,
  Inbox,
  Settings,
  Building2,
  UsersRound,
  LogOut,
  Menu,
  type LucideIcon,
} from "lucide-react";
import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";

import { Button, Drawer, IconButton } from "../../design-system/components";
import {
  projectApplicationShell,
  type ApplicationNavigationGroup,
  type ApplicationNavigationItem,
  type ApplicationNavigationLink,
} from "../legacyAdapters/applicationShellAdapter";
import { projectSessionIdentity } from "../legacyAdapters/sessionAdapter";
import { useSession } from "../providers/SessionProvider";
import styles from "./ApplicationShell.module.css";

const navigationIcons: Readonly<Record<string, LucideIcon>> = Object.freeze({
  workspace: BriefcaseBusiness,
  project: FolderKanban,
  "my-projects": FolderKanban,
  "project-applications": ListPlus,
  "project-budgets": Landmark,
  attendance: CalendarClock,
  "my-attendance": CalendarDays,
  "attendance-operations": CalendarClock,
  "electronic-approval": FileCheck2,
  proposals: FileSignature,
  "electronic-approval-documents": ListPlus,
  approvals: Inbox,
  accounting: Landmark,
  vouchers: ReceiptText,
  documents: Files,
  artifacts: Archive,
  operations: Gauge,
  administration: Settings,
  "platform-administration": Building2,
  "tenant-administration": UsersRound,
});

export function ApplicationShell() {
  const { sessionState, employeeId, logout } = useSession();
  const location = useLocation();
  const requestedView = location.pathname.slice(1).split("/")[0];
  const shell = projectApplicationShell({ sessionState, requestedView });
  const identity = projectSessionIdentity({ sessionState, employeeId });
  const compactNavigation = useCompactNavigation();
  const [navigationOpen, setNavigationOpen] = useState(false);
  const activeGroupId = currentGroupId(shell.navigation, shell.currentView);
  const [expandedGroups, setExpandedGroups] = useState<ReadonlySet<string>>(
    () => new Set(activeGroupId ? [activeGroupId] : []),
  );

  useEffect(() => {
    if (!activeGroupId) return;
    setExpandedGroups(previous => previous.has(activeGroupId)
      ? previous
      : new Set([...previous, activeGroupId]));
  }, [activeGroupId]);

  const toggleGroup = (groupId: string) => {
    setExpandedGroups(previous => {
      const next = new Set(previous);
      if (next.has(groupId)) next.delete(groupId);
      else next.add(groupId);
      return next;
    });
  };

  useEffect(() => {
    if (compactNavigation) setNavigationOpen(false);
  }, [compactNavigation, location.pathname]);

  const navigationTree = (onNavigate?: () => void) => (
    <NavigationTree
      currentView={shell.currentView}
      expandedGroups={expandedGroups}
      navigation={shell.navigation}
      onNavigate={onNavigate}
      onToggle={toggleGroup}
    />
  );

  return (
    <div className={styles.shell} data-ux-region="shell">
      <a className={styles.skipLink} href="#main-content">본문으로 건너뛰기</a>
      {!compactNavigation ? (
        <aside className={styles.sidebar} data-ux-region="sidebar">
          <div className={styles.brand}>NeX AE</div>
          {navigationTree()}
        </aside>
      ) : null}
      <div className={styles.workspace}>
        <header className={styles.header} data-ux-region="topbar">
          <div className={styles.headerIdentity}>
            {compactNavigation ? (
              <span className={styles.mobileNavigationControl} data-ux-region="sidebar">
                <Drawer
                  open={navigationOpen}
                  onOpenChange={setNavigationOpen}
                  title="NeX AE 메뉴"
                  description="주요 화면으로 이동합니다."
                  trigger={<IconButton label="메뉴 열기" icon={<Menu aria-hidden="true" size={19} />} />}
                >
                  {navigationTree(() => setNavigationOpen(false))}
                </Drawer>
              </span>
            ) : null}
            <strong>NeX-Platform</strong>
          </div>
          {identity.visible ? (
            <div className={styles.sessionActions}>
              <span>{identity.label}</span>
              <Button
                variant="ghost"
                size="sm"
                leadingIcon={<LogOut aria-hidden="true" size={16} />}
                onClick={() => void logout()}
              >
                로그아웃
              </Button>
            </div>
          ) : null}
        </header>
        <main id="main-content" className={styles.main} tabIndex={-1} data-ux-region="main">
          <Outlet />
        </main>
      </div>
    </div>
  );
}

function NavigationLink({
  item,
  nested = false,
  onNavigate,
}: {
  readonly item: ApplicationNavigationLink;
  readonly nested?: boolean;
  readonly onNavigate?: () => void;
}) {
  const Icon = navigationIcons[item.id] ?? FileText;
  return (
    <NavLink
      to={item.path}
      onClick={onNavigate}
      className={({ isActive }) => [
        styles.navItem,
        nested ? styles.navChild : "",
        isActive ? styles.active : "",
      ].filter(Boolean).join(" ")}
    >
      <Icon aria-hidden="true" size={nested ? 16 : 18} strokeWidth={1.8} />
      <span>{item.label}</span>
    </NavLink>
  );
}

function NavigationGroup({
  currentView,
  expanded,
  item,
  onToggle,
  onNavigate,
}: {
  readonly currentView: string;
  readonly expanded: boolean;
  readonly item: ApplicationNavigationGroup;
  readonly onToggle: () => void;
  readonly onNavigate?: () => void;
}) {
  const Icon = navigationIcons[item.id] ?? Files;
  const active = item.children.some(child => child.view === currentView);
  const childrenId = `navigation-group-${item.id}`;
  return (
    <div className={styles.navGroup} data-active={active ? "true" : "false"}>
      <button
        type="button"
        className={`${styles.navGroupButton} ${active ? styles.groupActive : ""}`}
        aria-controls={childrenId}
        aria-expanded={expanded}
        onClick={onToggle}
      >
        <Icon aria-hidden="true" size={18} strokeWidth={1.8} />
        <span>{item.label}</span>
        <ChevronDown
          aria-hidden="true"
          className={`${styles.chevron} ${expanded ? styles.chevronExpanded : ""}`}
          size={16}
        />
      </button>
      <div id={childrenId} className={styles.navChildren} hidden={!expanded}>
        {item.children.map(child => (
          <NavigationLink key={child.id} item={child} nested onNavigate={onNavigate} />
        ))}
      </div>
    </div>
  );
}

function NavigationTree({
  currentView,
  expandedGroups,
  navigation,
  onNavigate,
  onToggle,
}: {
  readonly currentView: string;
  readonly expandedGroups: ReadonlySet<string>;
  readonly navigation: readonly ApplicationNavigationItem[];
  readonly onNavigate?: () => void;
  readonly onToggle: (groupId: string) => void;
}) {
  return (
    <nav className={styles.navigation} aria-label="주요 탐색">
      {navigation.map(item => item.kind === "LINK"
        ? <NavigationLink key={item.id} item={item} onNavigate={onNavigate} />
        : <NavigationGroup
            key={item.id}
            currentView={currentView}
            expanded={expandedGroups.has(item.id)}
            item={item}
            onNavigate={onNavigate}
            onToggle={() => onToggle(item.id)}
          />)}
    </nav>
  );
}

function currentGroupId(
  navigation: readonly ApplicationNavigationItem[],
  currentView: string,
): string | null {
  const group = navigation.find(item =>
    item.kind === "GROUP" && item.children.some(child => child.view === currentView));
  return group?.id ?? null;
}

function useCompactNavigation(): boolean {
  const query = "(max-width: 760px)";
  const [compact, setCompact] = useState(() =>
    typeof window !== "undefined" && typeof window.matchMedia === "function"
      ? window.matchMedia(query).matches
      : false);

  useEffect(() => {
    if (typeof window.matchMedia !== "function") return undefined;
    const media = window.matchMedia(query);
    const update = (event: MediaQueryListEvent | MediaQueryList) => setCompact(event.matches);
    update(media);
    media.addEventListener?.("change", update);
    return () => media.removeEventListener?.("change", update);
  }, []);

  return compact;
}
