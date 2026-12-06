import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { ProjectApplication, ProjectApplicationClientPort } from "../../app/api/projectApplicationClientPort";
import { SessionProvider } from "../../app/providers/SessionProvider";
import { ProjectApplicationPage } from "./ProjectApplicationPage";

afterEach(cleanup);

describe("Project application page", () => {
  it("separates business codes from hidden authority ids and opens a session-owned draft", async () => {
    const user = userEvent.setup();
    const source = client();
    const view = renderPage(source);
    expect(await screen.findByText("VO00R260001")).toBeInTheDocument();
    expect(view.container.textContent).not.toContain(NVT_ID);
    await user.click(screen.getByRole("button", { name: "신청서 작성" }));
    expect(screen.getByLabelText(/Project Owner 계정/)).toHaveValue("employee-1");
    expect(screen.getByLabelText(/Project Owner 계정/)).toHaveAttribute("readonly");
    expect(screen.getByLabelText(/Project Manager/)).toHaveDisplayValue("1001 · 신청자 · 개발팀");
  });

  it("creates a draft with authority-owned owner and directory-selected PM and members", async () => {
    const user = userEvent.setup();
    const source = client();
    renderPage(source);
    await screen.findByText("VO00R260001");
    await user.click(screen.getByRole("button", { name: "신청서 작성" }));
    fireEvent.change(screen.getByLabelText(/Project 이름/), { target: { value: "신규 개발" } });
    fireEvent.change(screen.getByLabelText(/Project Manager/), { target: { value: "employee-3" } });
    await user.click(screen.getByRole("button", { name: "멤버 추가" }));
    fireEvent.change(screen.getByLabelText(/사용자/), { target: { value: "employee-4" } });
    await user.click(screen.getByRole("button", { name: "DRAFT 저장" }));
    expect(source.create).toHaveBeenCalledWith(expect.objectContaining({
      project_manager_subject_id: "employee-3",
      initial_members: [{ subject_id: "employee-4", member_role: "MEMBER" }],
    }));
    expect(source.create.mock.calls[0]?.[0]).not.toHaveProperty("project_owner_subject_id");
    expect(source.create.mock.calls[0]?.[0]).not.toHaveProperty("company_id");
    expect(source.create.mock.calls[0]?.[0]).not.toHaveProperty("nvt_project_id");
  });

  it("submits the exact draft and requests resolved committee approval", async () => {
    const user = userEvent.setup();
    const source = client();
    renderPage(source);
    await screen.findByText("VO00R260001");
    await user.click(screen.getByRole("button", { name: "결재 상신" }));
    expect(source.submit).toHaveBeenCalledWith("VO00R260001", 3);
    expect(source.requestApproval).toHaveBeenCalledWith("VO00R260001", 4);
  });

  it("shows downstream readiness only after OA and Project Agent synchronization", async () => {
    const source = { ...client(), list: async () => [{
      ...APPLICATION,
      state: "APPROVED",
      approvedProjectCode: "VO00D260001",
      handoffReadiness: {
        projectCode: "VO00D260001",
        projectStatus: "ACTIVE",
        projectVersion: 1,
        authorizationSyncState: "IN_SYNC",
        agentSyncState: "IN_SYNC",
        downstreamReady: true,
      },
    }] };
    renderPage(source);
    expect(await screen.findByText("사용 가능")).toBeInTheDocument();
    expect(screen.getByText("VO00D260001")).toBeInTheDocument();
  });
});

function renderPage(source: ProjectApplicationClientPort) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 }, mutations: { retry: false } } });
  return render(<SessionProvider initialSession={{ status: "authenticated", sessionId: "session-1", tenantRef: { type: "tenant", id: "VO00" }, subjectRef: { type: "user", id: "employee-1" }, scopes: ["user:access"], roles: ["user"] }}><QueryClientProvider client={queryClient}><ProjectApplicationPage client={source} /></QueryClientProvider></SessionProvider>);
}

function client(): ProjectApplicationClientPort & { readonly create: ReturnType<typeof vi.fn>; readonly submit: ReturnType<typeof vi.fn>; readonly requestApproval: ReturnType<typeof vi.fn> } {
  const create = vi.fn(async () => APPLICATION);
  const submit = vi.fn(async () => ({ ...APPLICATION, state: "SUBMITTED" as const, version: 4 }));
  const requestApproval = vi.fn(async () => ({ projectRequestCode: "VO00R260001", applicationState: "SUBMITTED" as const, approvalState: "PENDING" as const, activeStageOrder: 1, stageCount: 2 }));
  return {
    clientMode: "fetch",
    list: async () => [APPLICATION],
    listNvtProjects: async () => [{ nvtProjectId: NVT_ID, nvtProjectCode: "NVT0", name: "NVT Platform" }],
    listCompanies: async () => [{ companyId: COMPANY_ID, companyCode: "VO00", name: "VO00 Company", functionalCurrency: "KRW" }],
    listSubjects: async () => [
      { subjectId: "employee-1", accountId: "1001", displayName: "신청자", departmentCode: "DEV", departmentName: "개발팀" },
      { subjectId: "employee-3", accountId: "1003", displayName: "프로젝트 매니저", departmentCode: "PMO", departmentName: "PMO" },
      { subjectId: "employee-4", accountId: "1004", displayName: "프로젝트 멤버", departmentCode: "DEV", departmentName: "개발팀" },
    ],
    create,
    revise: async () => APPLICATION,
    submit,
    requestApproval,
  };
}

const NVT_ID = "47e623c0-2bb4-4c63-ac4f-2026eef209da";
const COMPANY_ID = "3c746864-fc1a-4df1-adab-eb7f9087b725";
const APPLICATION: ProjectApplication = {
  projectRequestCode: "VO00R260001",
  approvedProjectCode: null,
  handoffReadiness: null,
  state: "DRAFT",
  purposeType: "D",
  applicantSubjectId: "employee-1",
  projectOwnerSubjectId: "employee-2",
  projectManagerSubjectId: "employee-3",
  currentRevision: 2,
  version: 3,
  name: "기존 신청",
  initialMembers: [{ subjectId: "employee-2", memberRole: "OWNER" }, { subjectId: "employee-3", memberRole: "MANAGER" }],
  parentProjectId: null,
  nvtProjectId: NVT_ID,
  companyId: COMPANY_ID,
  startDate: "2027-01-01",
  endDate: null,
  currency: "KRW",
  createdAt: "2026-12-04T01:00:00Z",
  updatedAt: "2026-12-04T01:00:00Z",
  submittedAt: null,
  decidedAt: null,
};
