import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { BusinessAccountCatalogClientPort } from "../../app/api/businessAccountCatalogClientPort";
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
    fireEvent.change(screen.getByLabelText("시작일"), { target: { value: "2027/01/01" } });
    fireEvent.change(screen.getByLabelText("종료일"), { target: { value: "2028/06/30" } });
    fireEvent.change(screen.getByLabelText(/예산 산정 근거/), { target: { value: "초기 사업 계획" } });
    fireEvent.change(screen.getByLabelText(/예산 총액 \(KRW\)/), { target: { value: "1000000" } });
    await user.click(screen.getByRole("button", { name: "멤버 추가" }));
    fireEvent.change(screen.getByLabelText(/사용자/), { target: { value: "employee-4" } });
    await user.click(screen.getByRole("button", { name: "참조자 추가" }));
    fireEvent.change(screen.getByLabelText(/참조자 1/), { target: { value: "employee-5" } });
    await user.click(screen.getByRole("button", { name: "DRAFT 저장" }));
    expect(source.create).toHaveBeenCalledWith(expect.objectContaining({
      project_manager_subject_id: "employee-3",
      initial_members: [{ subject_id: "employee-4", member_role: "MEMBER" }],
      reference_subject_ids: ["employee-5"],
      budget_intent: expect.objectContaining({ mode: "ROUGH", effective_until: "2027-12-31", rough: { currency: "KRW", total_amount: "1000000.0000" } }),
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

  it("locks selected evidence and binds the safe manifest to one draft revision", async () => {
    const user = userEvent.setup();
    const source = client();
    renderPage(source);
    await screen.findByText("VO00R260001");
    await user.click(screen.getByRole("button", { name: "수정" }));
    await user.upload(screen.getByLabelText("첨부파일 선택"), new File(["scope"], "scope.pdf", { type: "application/pdf" }));
    await user.click(screen.getByRole("button", { name: "DRAFT 저장" }));
    expect(source.uploadAttachments).toHaveBeenCalledWith("VO00R260001", [expect.objectContaining({ name: "scope.pdf" })]);
    expect(source.revise).toHaveBeenCalledWith("VO00R260001", 3, expect.objectContaining({ attachment_manifest: ATTACHMENT_MANIFEST }));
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
        budgetReadiness: "BUDGET_APPROVED",
        budgetBlockReason: null,
        spendingAuthority: "AVAILABLE",
        downstreamReady: true,
      },
    }] };
    renderPage(source);
    expect(await screen.findByText("사용 가능")).toBeInTheDocument();
    expect(screen.getByText("VO00D260001")).toBeInTheDocument();
    expect(screen.getByText("가능")).toBeInTheDocument();
  });

  it("authors account-detailed Budget lines from the authority-projected COA", async () => {
    const user = userEvent.setup();
    const source = client();
    const accounts: BusinessAccountCatalogClientPort = {
      clientMode: "fetch",
      get: vi.fn(async () => ({
        company_id: COMPANY_ID,
        effective_on: "2027-01-01",
        transaction_currency: "KRW",
        accounts: [{ account_code: "8110", account_name: "외부 인건비", category: "EXPENSE", account_type: "EXPENSE" }],
      })),
    };
    renderPage(source, accounts);
    await screen.findByText("VO00R260001");
    await user.click(screen.getByRole("button", { name: "신청서 작성" }));
    fireEvent.change(screen.getByLabelText(/Project 이름/), { target: { value: "상세 예산 Project" } });
    fireEvent.change(screen.getByLabelText("시작일"), { target: { value: "2027/01/01" } });
    fireEvent.change(screen.getByLabelText("종료일"), { target: { value: "2028/12/31" } });
    fireEvent.change(screen.getByLabelText(/예산 산정 근거/), { target: { value: "승인 대상 상세 예산" } });
    fireEvent.change(screen.getByLabelText("예산 작성 방식"), { target: { value: "ACCOUNT_DETAILED" } });
    fireEvent.change(screen.getByLabelText("예산 집행 정책"), { target: { value: "MOTHER_AND_CHILD" } });
    await user.click(screen.getByRole("button", { name: "계정과목 추가" }));
    expect(await screen.findByText("8110 · 외부 인건비")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(/계정과목 1/), { target: { value: "8110" } });
    fireEvent.change(screen.getByLabelText(/금액 \(KRW\)/), { target: { value: "2500000" } });
    fireEvent.change(screen.getByLabelText(/예산 사용처 1/), { target: { value: "MOTHER_DIRECT" } });
    fireEvent.change(screen.getByLabelText(/라인 근거/), { target: { value: "외부 개발 인력" } });
    await user.click(screen.getByRole("button", { name: "DRAFT 저장" }));
    expect(source.create).toHaveBeenCalledWith(expect.objectContaining({
      budget_intent: expect.objectContaining({
        mode: "ACCOUNT_DETAILED",
        requested_posting_policy: "MOTHER_AND_CHILD",
        effective_until: "2027-12-31",
        account_lines: [expect.objectContaining({ account_code: "8110", amount: "2500000.0000", partition_intent: "MOTHER_DIRECT", effective_until: "2027-12-31" })],
      }),
    }));
  });

  it("admits exact Account detail for an approved ROUGH Project without revising the application", async () => {
    const user = userEvent.setup();
    const source = client();
    source.list = async (_state, view) => view === "BUDGET_DETAIL_REVIEW" ? [{
      ...APPLICATION,
      state: "APPROVED",
      approvedProjectCode: "VO00D260001",
      handoffReadiness: {
        projectCode: "VO00D260001",
        projectStatus: "ACTIVE",
        projectVersion: 1,
        authorizationSyncState: "IN_SYNC",
        agentSyncState: "IN_SYNC",
        budgetReadiness: "BUDGET_DETAIL_REQUIRED",
        budgetBlockReason: "Exact Account detail is required.",
        spendingAuthority: "BLOCKED",
        downstreamReady: true,
      },
    }] : [];
    const accounts: BusinessAccountCatalogClientPort = {
      clientMode: "fetch",
      get: vi.fn(async () => ({
        company_id: COMPANY_ID,
        effective_on: "2027-01-01",
        transaction_currency: "KRW",
        accounts: [{ account_code: "8110", account_name: "외부 인건비", category: "EXPENSE", account_type: "EXPENSE" }],
      })),
    };
    renderPage(source, accounts, ["user:access", "finance:budget:approve"]);
    await user.click(await screen.findByRole("button", { name: "상세 예산 입력" }));
    expect(screen.getByLabelText("Project Code")).toHaveValue("VO00D260001");
    fireEvent.change(screen.getByLabelText(/상세 예산 산정 근거/), { target: { value: "승인 개략 한도의 계정별 확정" } });
    fireEvent.change(await screen.findByLabelText(/상세 계정과목 1/), { target: { value: "8110" } });
    fireEvent.change(screen.getByLabelText(/상세 금액 \(KRW\)/), { target: { value: "1000000" } });
    fireEvent.change(screen.getByLabelText(/상세 라인 근거/), { target: { value: "외부 개발 인력" } });
    await user.click(screen.getByRole("button", { name: "상세 예산 확정" }));
    expect(source.admitBudgetDetail).toHaveBeenCalledWith(
      "VO00R260001",
      expect.objectContaining({
        mode: "ACCOUNT_DETAILED",
        account_lines: [expect.objectContaining({ account_code: "8110", amount: "1000000.0000" })],
      }),
    );
    expect(source.revise).not.toHaveBeenCalled();
  });

  it("uses Korean dates, six currencies, overview, and requester rejection receipt", async () => {
    const source = { ...client(), list: async () => [{
      ...APPLICATION,
      state: "REJECTED" as const,
      decidedAt: "2026-12-05T03:04:05Z",
      rejectionReceipt: { rejectedAt: "2026-12-05T03:04:05Z", rejectionReason: "사업 범위를 보완해 주세요.", stageOrder: 2 },
    }] };
    const user = userEvent.setup();
    renderPage(source);
    expect(await screen.findByText("사업 범위를 보완해 주세요.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "보완" }));
    expect(screen.getByText("반려 보완")).toBeInTheDocument();
    expect(screen.getByText(/내용을 변경해 새 revision/)).toBeInTheDocument();
    expect(screen.getByLabelText("시작일")).toHaveValue("2027/01/01");
    expect(screen.getByLabelText("Project 개요")).toHaveValue("기존 Project 개요");
    expect(screen.getByLabelText("통화")).toContainHTML("EUR");
    expect(screen.queryByLabelText("신청자")).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Project 개요"), { target: { value: "보완된 Project 개요" } });
    await user.click(screen.getByRole("button", { name: "DRAFT 저장" }));
    expect(source.revise).toHaveBeenCalledWith(
      "VO00R260001",
      3,
      expect.objectContaining({ overview: "보완된 Project 개요" }),
    );
  });
});

function renderPage(
  source: ProjectApplicationClientPort,
  accountCatalogClient: BusinessAccountCatalogClientPort | null = null,
  scopes: readonly string[] = ["user:access"],
) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 }, mutations: { retry: false } } });
  return render(<SessionProvider initialSession={{ status: "authenticated", sessionId: "session-1", tenantRef: { type: "tenant", id: "VO00" }, subjectRef: { type: "user", id: "employee-1" }, scopes, roles: ["user"] }}><QueryClientProvider client={queryClient}><ProjectApplicationPage client={source} accountCatalogClient={accountCatalogClient} /></QueryClientProvider></SessionProvider>);
}

function client(): ProjectApplicationClientPort & { list: ProjectApplicationClientPort["list"]; readonly create: ReturnType<typeof vi.fn>; readonly revise: ReturnType<typeof vi.fn>; readonly uploadAttachments: ReturnType<typeof vi.fn>; readonly submit: ReturnType<typeof vi.fn>; readonly requestApproval: ReturnType<typeof vi.fn>; readonly admitBudgetDetail: ReturnType<typeof vi.fn> } {
  const create = vi.fn(async () => APPLICATION);
  const revise = vi.fn(async () => ({ ...APPLICATION, attachmentManifest: ATTACHMENT_MANIFEST, version: 4 }));
  const uploadAttachments = vi.fn(async () => ATTACHMENT_MANIFEST);
  const submit = vi.fn(async () => ({ ...APPLICATION, state: "SUBMITTED" as const, version: 4 }));
  const requestApproval = vi.fn(async () => ({ projectRequestCode: "VO00R260001", approvalCaseId: "00000000-0000-4000-8000-000000000001", applicationRevision: 1, applicationState: "SUBMITTED" as const, approvalState: "PENDING" as const, activeStageOrder: 1, stageCount: 2 }));
  const admitBudgetDetail = vi.fn(async () => ({ projectRequestCode: "VO00R260001", projectCode: "VO00D260001", budgetReadiness: "BUDGET_APPROVED" as const, spendingAuthority: "AVAILABLE" as const, detailAdmissionHash: `sha256:${"2".repeat(64)}` }));
  return {
    clientMode: "fetch",
    list: async () => [APPLICATION],
    listNvtProjects: async () => [{ nvtProjectId: NVT_ID, nvtProjectCode: "NVT0", name: "NVT Platform" }],
    listCompanies: async () => [{ companyId: COMPANY_ID, companyCode: "VO00", name: "VO00 Company", functionalCurrency: "KRW" }],
    listSubjects: async () => [
      { subjectId: "employee-1", accountId: "1001", displayName: "신청자", departmentCode: "DEV", departmentName: "개발팀" },
      { subjectId: "employee-3", accountId: "1003", displayName: "프로젝트 매니저", departmentCode: "PMO", departmentName: "PMO" },
      { subjectId: "employee-4", accountId: "1004", displayName: "프로젝트 멤버", departmentCode: "DEV", departmentName: "개발팀" },
      { subjectId: "employee-5", accountId: "1005", displayName: "참조자", departmentCode: "FIN", departmentName: "재무팀" },
    ],
    uploadAttachments,
    create,
    revise,
    submit,
    requestApproval,
    admitBudgetDetail,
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
  referenceSubjectIds: ["employee-5"],
  parentProjectId: null,
  nvtProjectId: NVT_ID,
  companyId: COMPANY_ID,
  startDate: "2027-01-01",
  endDate: null,
  currency: "KRW",
  overview: "기존 Project 개요",
  attachmentManifest: null,
  budgetIntent: {
    schema_version: "ae_project_budget_intent.v1",
    mode: "ROUGH",
    context_kind: "ANNUAL_MOTHER",
    requested_posting_policy: "CHILD_ONLY",
    fiscal_year: 2027,
    effective_from: "2027-01-01",
    effective_until: null,
    rationale: "기존 예산 계획",
    rough: { currency: "KRW", total_amount: "1000000.0000" },
    account_lines: [],
    intent_hash: `sha256:${"1".repeat(64)}`,
  },
  rejectionReceipt: null,
  createdAt: "2026-12-04T01:00:00Z",
  updatedAt: "2026-12-04T01:00:00Z",
  submittedAt: null,
  decidedAt: null,
};

const ATTACHMENT_MANIFEST = {
  schema_version: "ae_project_application_attachment_manifest.v1" as const,
  attachment_batch_id: "00000000-0000-4000-8000-000000000099",
  attachment_manifest_hash: `sha256:${"1".repeat(64)}`,
  attachment_count: 1,
  total_size_bytes: 7,
  items: [{
    attachment_id: "00000000-0000-4000-8000-000000000001",
    display_name: "scope.pdf",
    media_type: "application/pdf",
    size_bytes: 7,
    content_sha256: `sha256:${"0".repeat(64)}`,
  }],
};
