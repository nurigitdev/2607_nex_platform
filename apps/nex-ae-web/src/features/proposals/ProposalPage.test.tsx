import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import type {
  BusinessProposal,
  BusinessProposalApprovalPreview,
  BusinessProposalClientPort,
} from "../../app/api/businessProposalClientPort";
import type { SpendExecutionClientPort } from "../../app/api/spendExecutionClientPort";
import type { ProposalAttachmentClientPort } from "../../app/api/proposalAttachmentClientPort";
import { ProposalPage } from "./ProposalPage";

afterEach(cleanup);

describe("proposal review workspace", () => {
  it("shows only user-facing project codes and editable draft fields", async () => {
    const view = renderPage(client());
    expect(await screen.findByRole(
      "heading",
      { name: "외부 용역비 사용 품의" },
      ASYNC_RENDER_OPTIONS,
    )).toBeInTheDocument();
    expect(screen.getAllByText("VO00D260001")).toHaveLength(3);
    expect(screen.getByRole("heading", { name: "VO00D260001" })).toBeInTheDocument();
    expect(screen.getByLabelText(/내용/)).toHaveValue(
      "프로젝트 외부 용역비 집행\n\n납기 준수를 위해 필요합니다.",
    );
    expect(screen.getByLabelText(/금액/)).toHaveValue("1,000,000");
    expect(screen.getByLabelText("유효 종료일")).toHaveValue("2026/12/26");
    expect(view.container.textContent).not.toContain("전송값은 구분자 없는 decimal string입니다.");
    expect(screen.getByRole("navigation", { name: "업무 진행 단계" })).toHaveTextContent("품의서 작성진행 중");
    expect(view.container.textContent).not.toContain(PROPOSAL.company_id);
    expect(view.container.textContent).not.toContain(PROPOSAL.current_revision.project_ids[0]);
  });

  it("previews a mandatory line and requires explicit submit confirmation", async () => {
    const user = userEvent.setup();
    const submit = vi.fn(async () => ({ ...PROPOSAL, state: "SUBMITTED" as const }));
    const source = client({ submit });
    renderPage(source);
    await screen.findByRole(
      "heading",
      { name: "외부 용역비 사용 품의" },
      ASYNC_RENDER_OPTIONS,
    );
    await user.click(screen.getByRole("button", { name: "세 줄 미리보기" }));
    expect(await screen.findByLabelText("1단계 · TEAM_LEAD")).toHaveValue("lead-1");
    expect(screen.getByRole("heading", { name: "합의선" })).toBeInTheDocument();
    expect(screen.getByText(/finance_approver/)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "참조선" })).toBeInTheDocument();
    expect(screen.getByText(/비차단 알림/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "상신" }));
    expect(screen.getByText("현재 revision과 결재·합의·참조선을 잠그고 상신합니다.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "상신 확인" }));
    await waitFor(() => expect(submit).toHaveBeenCalledTimes(1));
    expect(await screen.findByText("품의서를 상신했습니다.")).toBeInTheDocument();
  });

  it("submits direct consent and non-blocking references through the typed selection", async () => {
    const user = userEvent.setup();
    const selectApprovalLine = vi.fn(async () => ({}));
    const submit = vi.fn(async () => ({ ...PROPOSAL, state: "SUBMITTED" as const }));
    renderPage(client({ selectApprovalLine, submit }));
    await screen.findByRole(
      "heading",
      { name: "외부 용역비 사용 품의" },
      ASYNC_RENDER_OPTIONS,
    );
    await user.click(screen.getByRole("button", { name: "세 줄 미리보기" }));
    await user.selectOptions(
      await screen.findByLabelText("1단계 · finance_approver"),
      "finance-1",
    );
    await user.type(await screen.findByLabelText(/직접 지정 사유/), "전담 회계 검토자");
    await user.type(
      screen.getByLabelText("참조자 계정 (쉼표로 구분, 최대 5명)"),
      "observer-1, observer-2",
    );
    await user.click(screen.getByRole("button", { name: "상신" }));
    await user.click(screen.getByRole("button", { name: "상신 확인" }));

    await waitFor(() => expect(selectApprovalLine).toHaveBeenCalledTimes(1));
    expect(selectApprovalLine.mock.calls[0][1].selection).toEqual({
      selectedApprovers: [{ stage_order: 1, subject_id: "lead-1" }],
      selectedConsents: [{
        line_order: 1,
        subject_id: "finance-1",
        manual_change_reason: "전담 회계 검토자",
      }],
      selectedReferences: [
        { subject_id: "observer-1" },
        { subject_id: "observer-2" },
      ],
    });
    expect(submit.mock.calls[0][2]).toEqual(
      selectApprovalLine.mock.calls[0][1].selection,
    );
  });

  it("places the approval line before the editable body and invalidates stale previews", async () => {
    const user = userEvent.setup();
    const view = renderPage(client());
    await screen.findByRole(
      "heading",
      { name: "외부 용역비 사용 품의" },
      ASYNC_RENDER_OPTIONS,
    );
    const approval = screen.getByRole("heading", { name: "결재선" });
    const title = screen.getByLabelText(/제목/);
    expect(approval.compareDocumentPosition(title) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();

    await user.click(screen.getByRole("button", { name: "세 줄 미리보기" }));
    expect(await screen.findByLabelText("1단계 · TEAM_LEAD")).toBeInTheDocument();
    await user.type(screen.getByLabelText(/내용/), " 추가 검토");
    expect(screen.queryByLabelText("1단계 · TEAM_LEAD")).not.toBeInTheDocument();
    expect(screen.getByText(/미리보기를 실행하면 조직 계층/)).toBeInTheDocument();
  });

  it("shows the admitted rejection reason to the requester", async () => {
    renderPage(client({ list: async () => [{
      ...PROPOSAL,
      state: "REJECTED",
      rejection_reason: "계약 금액과 첨부 견적을 다시 확인해 주세요.",
    }] }));
    expect(await screen.findByRole(
      "heading",
      { name: "반려 사유" },
      ASYNC_RENDER_OPTIONS,
    )).toBeInTheDocument();
    expect(screen.getByText("계약 금액과 첨부 견적을 다시 확인해 주세요.")).toBeInTheDocument();
  });

  it("allows a rejected proposal to create a correction revision", async () => {
    const user = userEvent.setup();
    const revise = vi.fn(async () => ({
      ...PROPOSAL,
      state: "DRAFT" as const,
      version: 5,
      current_revision_no: 2,
    }));
    renderPage(client({
      list: async () => [{
        ...PROPOSAL,
        state: "REJECTED",
        version: 4,
        rejection_reason: "업무 범위와 견적을 보완해 주세요.",
      }],
      revise,
    }));

    expect(await screen.findByRole(
      "heading",
      { name: "반려 사유" },
      ASYNC_RENDER_OPTIONS,
    )).toBeInTheDocument();
    await user.clear(screen.getByLabelText(/내용/));
    await user.type(screen.getByLabelText(/내용/), "반려 의견을 반영한 보완 내용");
    await user.click(screen.getByRole("button", { name: "revision 저장" }));

    await waitFor(() => expect(revise).toHaveBeenCalledTimes(1));
    expect(revise.mock.calls[0][1]).toMatchObject({
      expected_version: 4,
      expected_revision: 1,
      purpose: "반려 의견을 반영한 보완 내용",
      business_justification: "반려 의견을 반영한 보완 내용",
    });
    expect(await screen.findByText("새 revision으로 저장했습니다.")).toBeInTheDocument();
  });

  it("requires explicit spend allocation and evidence review after approval", async () => {
    const user = userEvent.setup();
    const recordEvidence = vi.fn(async () => ({
      executionId: "d6000000-0000-4000-8000-000000000031",
      state: "EVIDENCE_READY" as const,
      spendExecutionNo: "VO00E260000000000000001",
      productResumeMatched: true,
    }));
    renderPage(
      client({ list: async () => [APPROVED_PROPOSAL] }),
      { clientMode: "fetch", recordEvidence },
    );

    expect(await screen.findByRole("heading", { name: "비용 집행 및 증빙 검토" })).toBeInTheDocument();
    expect(screen.getByText("배분 합계 KRW 1,000,000")).toBeInTheDocument();
    const submit = screen.getByRole("button", { name: "비용 집행 및 증빙 제출" });
    expect(submit).toBeDisabled();
    await user.upload(
      screen.getByLabelText("증빙 파일"),
      new File(["receipt"], "receipt.txt", { type: "text/plain" }),
    );
    expect(submit).toBeEnabled();
    await user.click(submit);

    await waitFor(() => expect(recordEvidence).toHaveBeenCalledTimes(1));
    expect(recordEvidence.mock.calls[0][0].allocations).toEqual([{
      projectId: PROPOSAL.current_revision.project_ids[0],
      projectCode: "VO00D260001",
      allocatedAmount: "1000000.0000",
    }]);
    expect(await screen.findByText(/비용 집행과 증빙 검토를 완료했습니다/)).toBeInTheDocument();
  });

  it("locks multiple proposal attachments into the saved revision", async () => {
    const user = userEvent.setup();
    const revise = vi.fn(async () => PROPOSAL);
    const attachment = attachmentClient();
    renderPage(client({ revise }), null, attachment);
    await screen.findByRole(
      "heading",
      { name: "외부 용역비 사용 품의" },
      ASYNC_RENDER_OPTIONS,
    );
    await user.upload(screen.getByLabelText("품의서 첨부파일"), [
      new File(["quote"], "견적서.pdf", { type: "application/pdf" }),
      new File(["contract"], "계약서.pdf", { type: "application/pdf" }),
    ]);
    expect(screen.getByText("견적서.pdf")).toBeInTheDocument();
    expect(screen.getByText("계약서.pdf")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "revision 저장" }));

    await waitFor(() => expect(revise).toHaveBeenCalledTimes(1));
    const command = revise.mock.calls[0][1];
    expect(command.purpose).toBe(command.business_justification);
    expect(command.attachment_manifest).toHaveLength(2);
    expect(command.attachment_manifest[0]).toMatchObject({
      display_name: "견적서.pdf",
      content_hash: `sha256:${"a".repeat(64)}`,
    });
  });
});

const ASYNC_RENDER_OPTIONS = { timeout: 5_000 } as const;

function renderPage(
  source: BusinessProposalClientPort,
  spendExecutionClient: SpendExecutionClientPort | null = null,
  attachmentClientSource: ProposalAttachmentClientPort | null = null,
) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  return render(<QueryClientProvider client={queryClient}><ProposalPage client={source} spendExecutionClient={spendExecutionClient} attachmentClient={attachmentClientSource} /></QueryClientProvider>);
}

function attachmentClient(): ProposalAttachmentClientPort {
  const names: string[] = [];
  return {
    clientMode: "fetch",
    createBatch: async () => ({ attachment_batch_id: "d8000000-0000-4000-8000-000000000031" }),
    uploadItem: async (_batchId, { file }) => { names.push(file.name); },
    finalizeBatch: async () => ({}),
    lockBatch: async batchId => ({
      attachment_batch_id: batchId,
      items: names.map((name, index) => ({
        attachment_id: `d9000000-0000-4000-8000-00000000003${index + 1}`,
        object_ref: `objref:test:${index + 1}`,
        display_name: name,
        media_type: "application/pdf",
        size_bytes: 5,
        content_sha256: "a".repeat(64),
      })),
    }),
    contentRoute: (batchId, attachmentId) => `/attachments/${batchId}/${attachmentId}`,
  };
}

function client(overrides: Partial<BusinessProposalClientPort> = {}): BusinessProposalClientPort {
  return {
    clientMode: "fetch",
    list: async () => [PROPOSAL],
    get: async () => PROPOSAL,
    create: async () => PROPOSAL,
    revise: async () => PROPOSAL,
    previewApproval: async () => PREVIEW,
    selectApprovalLine: async () => ({}),
    submit: async () => PROPOSAL,
    ...overrides,
  };
}

const PROPOSAL: BusinessProposal = {
  proposal_id: "d1000000-0000-4000-8000-000000000031",
  company_id: "d2000000-0000-4000-8000-000000000031",
  requester_subject_id: "employee-8101",
  state: "DRAFT",
  version: 1,
  current_revision_no: 1,
  approved_envelope_id: null,
  rejection_reason: null,
  journey: {
    schema_version: "eos_business_journey.v1",
    journey_kind: "BUSINESS_PROPOSAL",
    current_stage: "PROPOSAL_DRAFT",
    terminal: false,
    approval_stage_count: 0,
    steps: [
      { order: 1, code: "PROPOSAL_DRAFT", label: "품의서 작성", status: "CURRENT" },
      { order: 2, code: "BUSINESS_APPROVAL", label: "품의 결재", status: "UPCOMING" },
      { order: 3, code: "VOUCHER_PREPARATION", label: "전표 작성", status: "UPCOMING" },
    ],
  },
  current_revision: {
    revision_no: 1,
    revision_id: "d5000000-0000-4000-8000-000000000031",
    document_type: "EXPENSE_PROPOSAL",
    work_code: "FL0004001",
    title: "외부 용역비 사용 품의",
    purpose: "프로젝트 외부 용역비 집행",
    business_justification: "납기 준수를 위해 필요합니다.",
    transaction_type: "EXTERNAL_LABOR",
    requested_amount: "1000000.0000",
    original_currency: "KRW",
    valid_from: "2026-11-26T09:00:00+00:00",
    valid_until: "2026-12-26T09:00:00+00:00",
    scope_type: "PROJECT",
    project_ids: ["d3000000-0000-4000-8000-000000000031"],
    project_codes: ["VO00D260001"],
    attachment_manifest: [],
    content_hash: "sha256:" + "a".repeat(64),
  },
};

const APPROVED_PROPOSAL: BusinessProposal = {
  ...PROPOSAL,
  state: "APPROVED",
  approved_envelope_id: "d7000000-0000-4000-8000-000000000031",
};

const PREVIEW: BusinessProposalApprovalPreview = {
  preview_hash: "sha256:" + "b".repeat(64),
  proposal_id: PROPOSAL.proposal_id,
  revision_no: 1,
  proposal_version: 1,
  effective_at: "2026-11-26T09:00:00+00:00",
  normalized_amount_evidence: { normalized_amount: "1000000.0000", functional_currency: "KRW" },
  required_stages: [{
    stage_order: 1,
    position_type: "TEAM_LEAD",
    candidates: [{
      subject_id: "lead-1",
      display_name: "김 팀장",
      authority_hash: "sha256:" + "c".repeat(64),
    }],
  }],
  lines: {
    schema_version: "eos_approval_line_preview.v1",
    approval: [{
      line_type: "APPROVAL",
      line_order: 1,
      execution_order: 1,
      routing_mode: "ORGANIZATION_LADDER",
      mandatory: true,
      position_type: "TEAM_LEAD",
      authority_role: null,
      reason_code: "ORGANIZATION_HIERARCHY",
      candidates: [{ subject_id: "lead-1", display_name: "김 팀장", authority_hash: "sha256:" + "c".repeat(64) }],
    }],
    consent: [{
      line_type: "CONSENT",
      line_order: 1,
      execution_order: 2,
      routing_mode: "AUTHORITY_ROLE",
      mandatory: true,
      position_type: null,
      authority_role: "finance_approver",
      reason_code: "FINANCE_CONSENT",
      candidates: [{ subject_id: "finance-1", display_name: "최 회계", authority_hash: "sha256:" + "e".repeat(64) }],
    }],
    reference: [{
      line_type: "REFERENCE",
      line_order: 1,
      execution_order: null,
      routing_mode: "REFERENCE",
      mandatory: false,
      position_type: null,
      authority_role: null,
      reason_code: "MANUAL_REFERENCE",
      candidates: [{ subject_id: "observer-1", display_name: "박 참조", authority_hash: "sha256:" + "d".repeat(64) }],
    }],
    limits: { approval: 4, consent: 5, reference: 5 },
  },
};
