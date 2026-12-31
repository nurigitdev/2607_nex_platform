import { Navigate, Route, Routes, useLocation } from "react-router-dom";

import { EmptyState } from "../../design-system/components";
import { ApprovalPage } from "../../features/approvals/ApprovalPage";
import { ArtifactRuntimeRoute } from "../../features/artifacts/ArtifactRuntimeRoute";
import { DocumentRuntimeRoute } from "../../features/documents/DocumentRuntimeRoute";
import { ElectronicApprovalPage } from "../../features/electronic-approval/ElectronicApprovalPage";
import { AttendancePage } from "../../features/attendance/AttendancePage";
import { PayrollAttendancePage } from "../../features/attendance/PayrollAttendancePage";
import { WorkspaceRuntimeRoute } from "../../features/workspace/WorkspaceRuntimeRoute";
import { OperationsRuntimeRoute } from "../../features/operations/OperationsRuntimeRoute";
import { ProposalPage } from "../../features/proposals/ProposalPage";
import { ProjectPage } from "../../features/projects/ProjectPage";
import { ProjectApplicationPage } from "../../features/projects/ProjectApplicationPage";
import { ProjectBudgetPage } from "../../features/projects/ProjectBudgetPage";
import { VoucherDraftPage } from "../../features/vouchers/VoucherDraftPage";
import {
  PlatformAdministrationRuntimeRoute,
  TenantAdministrationRuntimeRoute,
} from "../../features/administration/AdministrationRuntimeRoute";
import { LoginPage } from "../auth/LoginPage";
import { projectApplicationShell } from "../legacyAdapters/applicationShellAdapter";
import { useOptionalInstalledRuntime } from "../providers/RuntimeProvider";
import { useSession } from "../providers/SessionProvider";
import { ApplicationShell } from "../shell/ApplicationShell";
import styles from "./AppRouter.module.css";

const pageLabels: Readonly<Record<string, string>> = Object.freeze({
  workspace: "워크스페이스",
  projects: "내 Project",
  "project-applications": "Project 신청",
  "project-budgets": "Project 예산",
  attendance: "내 근태",
  "attendance-operations": "근태 운영",
  "payroll-attendance": "급여 근태 요약",
  approvals: "승인함",
  proposals: "품의서",
  "electronic-approval": "전자결재",
  vouchers: "전표 검토",
  upload: "업로드",
  documents: "문서",
  retrieval: "검색",
  artifacts: "결과물",
  operations: "운영/진단",
  "platform-administration": "Platform 관리",
  "tenant-administration": "Tenant 관리",
});

function ProtectedShell() {
  const location = useLocation();
  const { sessionState } = useSession();
  const requestedView = location.pathname.slice(1).split("/")[0];
  const shell = projectApplicationShell({ sessionState, requestedView });
  if (!shell.authenticated) return <Navigate to="/login" replace state={{ from: location }} />;
  if (!shell.allowedViews.includes(requestedView)) return <Navigate to="/workspace" replace />;
  return <ApplicationShell />;
}

function RoutePage({ routeId }: { readonly routeId: string }) {
  return (
    <section className={styles.page} aria-labelledby={`${routeId}-title`}>
      <h1 id={`${routeId}-title`}>{pageLabels[routeId]}</h1>
      <EmptyState title="표시할 항목이 없습니다" description="새 항목이 여기에 표시됩니다." />
    </section>
  );
}

function UnknownRoute() {
  const { sessionState } = useSession();
  return <Navigate to={sessionState.status === "authenticated" ? "/workspace" : "/login"} replace />;
}

function ApprovalRoute() {
  const runtime = useOptionalInstalledRuntime();
  return <ApprovalPage client={runtime?.clients.approval ?? null} />;
}

function ProposalRoute() {
  const runtime = useOptionalInstalledRuntime();
  return <ProposalPage
    client={runtime?.clients.businessProposal ?? null}
    spendExecutionClient={runtime?.clients.spendExecution ?? null}
    attachmentClient={runtime?.clients.voucherAttachment ?? null}
  />;
}

function ElectronicApprovalRoute() {
  const runtime = useOptionalInstalledRuntime();
  const { sessionState } = useSession();
  return <ElectronicApprovalPage key={sessionState.sessionId ?? "anonymous"} sessionKey={sessionState.sessionId ?? "anonymous"} client={runtime?.clients.electronicApproval ?? null} scopes={sessionState.scopes} />;
}

function VoucherRoute() {
  const runtime = useOptionalInstalledRuntime();
  return <VoucherDraftPage
    accountCatalogClient={runtime?.clients.businessAccountCatalog ?? null}
    client={runtime?.clients.businessVoucher ?? null}
    proposalClient={runtime?.clients.businessProposal ?? null}
  />;
}

function ProjectRoute() {
  const runtime = useOptionalInstalledRuntime();
  return <ProjectPage client={runtime?.clients.project ?? null} />;
}

function ProjectApplicationRoute() {
  const runtime = useOptionalInstalledRuntime();
  return <ProjectApplicationPage
    client={runtime?.clients.projectApplication ?? null}
    accountCatalogClient={runtime?.clients.businessAccountCatalog ?? null}
  />;
}

function ProjectBudgetRoute() {
  const runtime = useOptionalInstalledRuntime();
  return <ProjectBudgetPage client={runtime?.clients.projectBudget ?? null} />;
}

function AttendanceRoute({ view }: { readonly view: "self" | "operations" }) {
  const runtime = useOptionalInstalledRuntime();
  const { sessionState } = useSession();
  const sessionKey = sessionState.sessionId ?? "anonymous";
  return <AttendancePage key={`${sessionKey}:${view}`} client={runtime?.clients.attendance ?? null} view={view} sessionKey={sessionKey} scopes={sessionState.scopes} />;
}

function PayrollAttendanceRoute() {
  const runtime = useOptionalInstalledRuntime();
  const { sessionState } = useSession();
  const sessionKey = sessionState.sessionId ?? "anonymous";
  return <PayrollAttendancePage key={sessionKey} client={runtime?.clients.attendance ?? null} sessionKey={sessionKey} read={runtime?.clients.payrollAttendance} />;
}

export function AppRouter() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route element={<ProtectedShell />}>
        <Route path="/workspace" element={<WorkspaceRuntimeRoute />} />
        <Route path="/projects" element={<ProjectRoute />} />
        <Route path="/project-applications" element={<ProjectApplicationRoute />} />
        <Route path="/project-budgets" element={<ProjectBudgetRoute />} />
        <Route path="/attendance" element={<AttendanceRoute view="self" />} />
        <Route path="/attendance-operations" element={<AttendanceRoute view="operations" />} />
        <Route path="/payroll-attendance" element={<PayrollAttendanceRoute />} />
        <Route path="/approvals" element={<ApprovalRoute />} />
        <Route path="/proposals" element={<ProposalRoute />} />
        <Route path="/electronic-approval" element={<ElectronicApprovalRoute />} />
        <Route path="/vouchers" element={<VoucherRoute />} />
        <Route path="/documents" element={<DocumentRuntimeRoute />} />
        <Route path="/upload" element={<DocumentRuntimeRoute initialTab="upload" />} />
        <Route path="/retrieval" element={<DocumentRuntimeRoute initialTab="retrieval" />} />
        <Route path="/artifacts" element={<ArtifactRuntimeRoute />} />
        <Route path="/operations" element={<OperationsRuntimeRoute />} />
        <Route path="/platform-administration" element={<PlatformAdministrationRuntimeRoute />} />
        <Route path="/tenant-administration" element={<TenantAdministrationRuntimeRoute />} />
        {Object.keys(pageLabels).filter(routeId => !["workspace", "projects", "project-applications", "project-budgets", "attendance", "attendance-operations", "payroll-attendance", "approvals", "proposals", "electronic-approval", "vouchers", "documents", "upload", "retrieval", "artifacts", "operations", "platform-administration", "tenant-administration"].includes(routeId)).map(routeId => (
          <Route key={routeId} path={`/${routeId}`} element={<RoutePage routeId={routeId} />} />
        ))}
      </Route>
      <Route path="*" element={<UnknownRoute />} />
    </Routes>
  );
}
