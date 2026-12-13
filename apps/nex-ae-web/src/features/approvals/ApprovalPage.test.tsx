import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { ApprovalClientPort, ApprovalInbox } from "../../app/api/approvalClientPort";
import {
  buildDefaultMockApprovalInbox,
  createMockApprovalClient,
} from "../../approvalClient.js";
import { ApprovalPage } from "./ApprovalPage";

afterEach(cleanup);

const NOW = () => new Date("2026-11-08T09:00:00Z");

describe("Approval Inbox React surface", () => {
  it("shows a bounded loading state", () => {
    const pending = new Promise<ApprovalInbox>(() => undefined);
    renderPage(clientWith({ listApprovalGates: () => pending }));

    expect(screen.getByRole("status")).toHaveTextContent("승인 요청을 불러오는 중입니다.");
    expect(screen.getByRole("heading", { name: "승인함" })).toBeInTheDocument();
  });

  it("shows an honest empty state and unsupported history tabs", async () => {
    renderPage(clientWith({ listApprovalGates: async () => emptyInbox() }));

    expect(await screen.findByText("대기 중인 승인 요청이 없습니다")).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "완료" })).toBeDisabled();
    expect(screen.getByRole("tab", { name: "반려" })).toBeDisabled();
    expect(screen.getByText("완료·반려 이력은 현재 조회 계약에서 제공되지 않습니다.")).toBeInTheDocument();
  });

  it("renders an error and retries the inbox request", async () => {
    const user = userEvent.setup();
    const listApprovalGates = vi
      .fn<ApprovalClientPort["listApprovalGates"]>()
      .mockRejectedValueOnce(new Error("unavailable"))
      .mockResolvedValueOnce(emptyInbox());
    renderPage(clientWith({ listApprovalGates }));

    expect(await screen.findByRole("alert")).toHaveTextContent("승인 요청을 불러오지 못했습니다.");
    await user.click(screen.getByRole("button", { name: "다시 시도" }));
    expect(await screen.findByText("대기 중인 승인 요청이 없습니다")).toBeInTheDocument();
    expect(listApprovalGates).toHaveBeenCalledTimes(2);
  });

  it("selects a request and renders source-backed detail without inferred values", async () => {
    const user = userEvent.setup();
    renderPage(mockClient());

    expect(await screen.findByRole("heading", { name: "보호된 WRITE 승인" })).toBeInTheDocument();
    expect(screen.getAllByText("정보 미제공", { selector: "dd" }).length).toBeGreaterThan(0);
    expect(screen.getAllByText("상신 2026/10/22 17:00").length).toBeGreaterThan(0);

    await user.click(screen.getByRole("button", { name: /업무 결재 검토/ }));
    expect(await screen.findByRole("heading", { name: "업무 결재 검토" })).toBeInTheDocument();
    expect(screen.getByText("project-p8-s42")).toBeInTheDocument();
    const progress = screen.getByRole("list", { name: "업무 결재 진행 단계" });
    expect(progress).toBeInTheDocument();
    expect(screen.getByText("1단계 현재 결재").closest("li")).toHaveAttribute(
      "aria-current",
      "step",
    );
    expect(screen.getByText("2단계 대기").closest("li")).not.toHaveAttribute(
      "aria-current",
    );
    expect(screen.getByText("요청 역할: TEAM_LEAD")).toBeInTheDocument();
  });

  it("renders admitted requester, Project, amount, and Korean dates", async () => {
    const base = mockClient();
    const getApprovalProjection = vi.fn(async (gateId: string) => ({
      ...(await base.getApprovalProjection(gateId)),
      title: "품의서 결재",
      requester: { status: "AVAILABLE" as const, display_name: "M10-REQUESTER" },
      project: {
        id_status: "AVAILABLE" as const,
        project_id: "project-p8-s42",
        display_status: "AVAILABLE" as const,
        display_name: "T8CBD260001",
      },
      amount: { status: "AVAILABLE" as const, value: "15000000.0000", currency: "KRW" },
      business_date: { status: "AVAILABLE" as const, value: "2026-11-18" },
    }));
    renderPage({ ...base, getApprovalProjection });

    expect(await screen.findByRole("heading", { name: "품의서 결재" })).toBeInTheDocument();
    expect(screen.getByText("M10-REQUESTER")).toBeInTheDocument();
    expect(screen.getByText("T8CBD260001")).toBeInTheDocument();
    expect(screen.getByText("KRW 15,000,000")).toBeInTheDocument();
    expect(screen.getByText("2026/11/18")).toBeInTheDocument();
    expect(screen.getAllByText(/^\d{4}\/\d{2}\/\d{2} \d{2}:\d{2}$/).length).toBeGreaterThan(0);
  });

  it("does not render an unavailable voucher panel for proposal signoff", async () => {
    const base = mockClient();
    const getApprovalProjection = vi.fn(async (gateId: string) => ({
      ...(await base.getApprovalProjection(gateId)),
      approval_domain: "BUSINESS_FORMAL" as const,
      title: "품의서 결재",
      summary: "업무 결재 요청입니다.",
      accounting_document: {
        schema_version: "ae_accounting_document_projection.v1" as const,
        status: "UNAVAILABLE" as const,
        diagnostic_code: "ACCOUNTING_DOCUMENT_UNAVAILABLE",
        header: null,
        lines: [],
        totals: null,
        lineage: null,
      },
    }));
    renderPage({ ...base, getApprovalProjection });

    expect(await screen.findByRole("heading", { name: "품의서 결재" })).toBeInTheDocument();
    expect(screen.getByText("업무 결재 요청입니다.")).toBeInTheDocument();
    expect(screen.queryByText(/권위 있는 전표 원문/)).toBeNull();
  });

  it("preserves the admitted long-form proposal content", async () => {
    const base = mockClient();
    const content = `업무 배경\n${"검토가 필요한 품의 내용입니다. ".repeat(30)}`;
    const getApprovalProjection = vi.fn(async (gateId: string) => {
      const { accounting_document: _accountingDocument, ...projection } =
        await base.getApprovalProjection(gateId);
      return {
        ...projection,
        approval_domain: "BUSINESS_FORMAL" as const,
        title: "프로젝트 장비 구매 품의",
        summary: content,
      };
    });
    renderPage({ ...base, getApprovalProjection });

    expect(
      await screen.findByRole("heading", { name: "프로젝트 장비 구매 품의" }),
    ).toBeInTheDocument();
    expect(screen.getByText(/업무 배경/).textContent).toBe(content.trim());
  });

  it("refetches authoritative detail when the selected request is opened again", async () => {
    const user = userEvent.setup();
    const base = mockClient();
    const getApprovalGate = vi.fn(base.getApprovalGate);
    const getApprovalProjection = vi.fn(base.getApprovalProjection);
    renderPage({ ...base, getApprovalGate, getApprovalProjection });

    expect(await screen.findByRole("heading", { name: "보호된 WRITE 승인" })).toBeInTheDocument();
    expect(getApprovalProjection).toHaveBeenCalledTimes(1);

    await user.click(screen.getByRole("button", { name: /보호된 WRITE 승인/ }));
    await waitFor(() => {
      expect(getApprovalProjection.mock.calls.length).toBeGreaterThanOrEqual(2);
      expect(getApprovalGate.mock.calls.length).toBeGreaterThanOrEqual(2);
    });
  });

  it("shows attachment evidence counts and keeps technical details collapsed", async () => {
    renderPage(mockClient());

    expect(await screen.findByRole("heading", { name: "보호된 WRITE 승인" })).toBeInTheDocument();
    expect(screen.getByText("2개 · 520 KB")).toBeInTheDocument();
    expect(screen.getByText("교통비-영수증.png")).toBeInTheDocument();
    const technicalDetails = screen.getByText("기술 상세").closest("details");
    expect(technicalDetails).not.toBeNull();
    expect(technicalDetails).not.toHaveAttribute("open");
    expect(technicalDetails).toHaveTextContent("NSL");
  });

  it("marks expired approvals and excludes protected context from the surface", async () => {
    const user = userEvent.setup();
    const view = renderPage(mockClient());

    await screen.findByRole("heading", { name: "보호된 WRITE 승인" });
    await user.click(screen.getByRole("button", { name: /만료된 WRITE 승인/ }));
    expect(await screen.findByRole("heading", { name: "만료된 WRITE 승인" })).toBeInTheDocument();
    expect(screen.getAllByText("만료됨").length).toBeGreaterThan(0);
    expect(view.container.textContent).not.toContain("tenant-local");
    expect(view.container.textContent).not.toContain("owner-local");
    expect(view.container.textContent).not.toContain("source_contract");
    expect(view.container.innerHTML).not.toContain("service_token");
    expect(screen.queryByRole("button", { name: /^승인$/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /^반려$/ })).toBeNull();
  });

  it("confirms approval, shows the result, and advances to the next request", async () => {
    const user = userEvent.setup();
    const base = mockClient();
    const submitApprovalDecision = vi.fn(base.submitApprovalDecision);
    renderPage({ ...base, submitApprovalDecision });

    await screen.findByRole("heading", { name: "보호된 WRITE 승인" });
    await user.click(screen.getByRole("button", { name: /^승인$/ }));
    expect(screen.getByRole("alertdialog")).toHaveAccessibleName("이 요청을 승인하시겠습니까?");
    await user.click(screen.getByRole("button", { name: "승인 확정" }));

    const resultHeading = await screen.findByRole("heading", { name: "결정이 기록되었습니다" });
    expect(resultHeading.closest('[role="status"]')).toHaveTextContent("승인됨");
    expect(resultHeading.closest('[role="status"]')).toHaveFocus();
    expect(screen.getByText("승인됨")).toBeInTheDocument();
    expect(submitApprovalDecision).toHaveBeenCalledWith(
      "42000000-0000-4000-8000-000000000001",
      expect.objectContaining({ decision: "APPROVE", decision_comment: null }),
    );
    await user.click(screen.getByRole("button", { name: "다음 요청 검토" }));
    expect(await screen.findByRole("heading", { name: "Agent 공식 작업 승인" })).toBeInTheDocument();
  });

  it("requires an atomic role-pool claim before accounting decision", async () => {
    const user = userEvent.setup();
    const inbox = buildDefaultMockApprovalInbox();
    inbox.gates[0].assignment = {
      routing_mode: "AUTHORITY_ROLE_POOL",
      required_role: "finance_approver",
      claim_state: "UNCLAIMED",
      claimed_by: null,
      claimed_at: null,
    };
    const base = createMockApprovalClient({ inbox, now: NOW }) as unknown as ApprovalClientPort;
    const claimApprovalGate = vi.fn(base.claimApprovalGate);
    renderPage({ ...base, claimApprovalGate });

    await screen.findByRole("heading", { name: "보호된 WRITE 승인" });
    expect(screen.queryByRole("button", { name: /^승인$/ })).toBeNull();
    await user.click(screen.getByRole("button", { name: "담당하기" }));

    await waitFor(() => expect(claimApprovalGate).toHaveBeenCalledTimes(1));
    expect(await screen.findByText(/현재 계정에 배정되었습니다/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^승인$/ })).toBeInTheDocument();
  });

  it("renders a reference delivery without claim or decision controls", async () => {
    const inbox = buildDefaultMockApprovalInbox();
    const reference = inbox.gates[1];
    reference.assignment = {
      routing_mode: "REFERENCE",
      required_role: null,
      claim_state: "UNCLAIMED",
      claimed_by: null,
      claimed_at: null,
    };
    reference.participation_type = "REFERENCE";
    const source = createMockApprovalClient({ inbox, now: NOW }) as unknown as ApprovalClientPort;
    renderPage({ ...source, listApprovalGates: async () => ({ ...(await source.listApprovalGates()), gates: [await source.getApprovalGate(reference.gate_id).then(item => item.gate)], returned_count: 1 }) });

    expect(await screen.findByRole("heading", { name: "Agent 공식 작업 승인" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "참조 알림 상태" })).toHaveTextContent("진행 차단 권한이 없습니다");
    expect(screen.queryByRole("button", { name: "담당하기" })).toBeNull();
    expect(screen.queryByRole("button", { name: /^승인$/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /^반려$/ })).toBeNull();
  });

  it("requires a rejection reason and confirms a rejection accessibly", async () => {
    const user = userEvent.setup();
    const base = mockClient();
    const submitApprovalDecision = vi.fn(base.submitApprovalDecision);
    renderPage({ ...base, submitApprovalDecision });

    await screen.findByRole("heading", { name: "보호된 WRITE 승인" });
    const reject = screen.getByRole("button", { name: /^반려$/ });
    expect(reject).toBeDisabled();
    const reason = screen.getByLabelText(/반려 사유/);
    await user.click(reason);
    await user.tab();
    expect(screen.getByText("반려 사유를 입력해 주세요.")).toBeInTheDocument();
    await user.type(reason, "증빙 금액을 다시 확인해 주세요.");
    expect(reject).toBeEnabled();
    await user.click(reject);
    expect(screen.getByRole("alertdialog")).toHaveAccessibleDescription(
      "입력한 사유가 요청자에게 결정 근거로 전달됩니다.",
    );
    await user.click(screen.getByRole("button", { name: "반려 확정" }));
    expect(await screen.findByText("반려됨")).toBeInTheDocument();
    expect(submitApprovalDecision).toHaveBeenCalledWith(
      "42000000-0000-4000-8000-000000000001",
      expect.objectContaining({
        decision: "REJECT",
        decision_comment: "증빙 금액을 다시 확인해 주세요.",
      }),
    );
  });

  it.each([
    ["APPROVAL_DECISION_CONFLICT", 409, false, "다른 결정이 이미 기록되었습니다."],
    ["APPROVAL_DECISION_UNAUTHORIZED", 403, false, "현재 계정에 승인 권한이 없습니다."],
    ["APPROVAL_SERVER_ERROR", 503, true, "일시적인 오류가 발생했습니다."],
  ])("maps %s decision failures to safe guidance", async (status, httpStatus, retryable, expected) => {
    const user = userEvent.setup();
    const error = Object.assign(new Error("protected backend detail"), {
      status,
      httpStatus,
      retryable,
    });
    const client = clientWith({
      submitApprovalDecision: vi.fn(async () => { throw error; }),
    });
    renderPage(client);

    await screen.findByRole("heading", { name: "보호된 WRITE 승인" });
    await user.click(screen.getByRole("button", { name: /^승인$/ }));
    await user.click(screen.getByRole("button", { name: "승인 확정" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(expected);
    expect(alert).not.toHaveTextContent("protected backend detail");
  });

  it("shows only authoritative risk and exposes safe attachment access routes", async () => {
    const base = mockClient();
    const getApprovalProjection = vi.fn(async (gateId: string) => ({
      ...(await base.getApprovalProjection(gateId)),
      risk: { status: "AVAILABLE" as const, level: "HIGH" as const, explanation: "고액 지출 검토" },
    }));
    renderPage({ ...base, getApprovalProjection });

    await screen.findByRole("heading", { name: "보호된 WRITE 승인" });
    expect(screen.getAllByText("높음")).toHaveLength(2);
    expect(screen.getByText("고액 지출 검토")).toBeInTheDocument();
    expect(screen.queryByText("HIGH")).toBeNull();
    const open = screen.getByRole("link", { name: "교통비-영수증.png 열기" });
    const download = screen.getByRole("link", { name: "교통비-영수증.png 다운로드" });
    expect(open).toHaveAttribute("href", expect.stringMatching(/^\/api\/v1\/approval-gates\//));
    expect(open).toHaveAttribute("target", "_blank");
    expect(download).toHaveAttribute("href", expect.stringContaining("download=true"));
    expect(download).toHaveAttribute("download");
  });

  it("renders an authoritative voucher-shaped accounting document", async () => {
    const user = userEvent.setup();
    const base = mockClient();
    const correctAccountingAccounts = vi.fn(base.correctAccountingAccounts);
    const getApprovalProjection = vi.fn(async (gateId: string) => ({
      ...(await base.getApprovalProjection(gateId)),
      summary: JSON.stringify({ protected_request: "must-not-render" }),
      accounting_document: {
        schema_version: "ae_accounting_document_projection.v1" as const,
        status: "AVAILABLE" as const,
        diagnostic_code: null,
        header: {
          project_code: "T001D260001",
          company_id: "company-1",
          approved_document_ref: "eos.approved-document-envelope:one",
          recognition_date: "2026-11-27",
          currency: "KRW",
          requester_subject_id: "employee-1001",
        },
        lines: [
          { line_no: 1, account_code: "520100", account_name: "외주인건비", description: "외주 인건비", debit: "125000.0000", credit: "0.0000", currency: "KRW" },
          { line_no: 2, account_code: "210200", account_name: "미지급금", description: null, debit: "0.0000", credit: "125000.0000", currency: "KRW" },
        ],
        totals: { debit: "125000.0000", credit: "125000.0000", difference: "0.0000", balanced: true },
        lineage: { candidate_id: "84000000-0000-4000-8000-000000000053", candidate_revision: 3, candidate_hash: `sha256:${"b".repeat(64)}`, approval_case_id: "case-1" },
      },
    }));
    const view = renderPage({ ...base, getApprovalProjection, correctAccountingAccounts });

    expect(await screen.findByRole("heading", { name: "전표 검토" })).toBeInTheDocument();
    expect(screen.getByRole("table")).toHaveTextContent("외주인건비");
    expect(screen.getByRole("table")).toHaveTextContent("미지급금");
    expect(screen.getByRole("table")).toHaveTextContent("차변");
    expect(screen.getByRole("table")).not.toHaveTextContent("KRW 125,000");
    expect(screen.getByText(/Candidate rev\. 3/)).toHaveTextContent("차대변 일치");
    expect(screen.getByText("T001D260001")).toBeInTheDocument();
    expect(screen.getByText("2026/11/27")).toBeInTheDocument();
    expect(view.container.textContent).not.toContain("protected_request");

    const account = screen.getByLabelText("1번 계정과목 코드");
    await user.clear(account);
    await user.type(account, "520200");
    await user.type(screen.getByLabelText(/교정 및 반려 사유/), "계정과목 분류를 정정합니다.");
    await user.click(screen.getByRole("button", { name: "계정과목 교정" }));
    await user.click(screen.getByRole("button", { name: "교정 후 반려" }));
    expect(await screen.findByText("계정과목 교정이 기록되었습니다")).toBeInTheDocument();
    expect(correctAccountingAccounts).toHaveBeenCalledWith(
      "42000000-0000-4000-8000-000000000001",
      expect.objectContaining({
        decision_comment: "계정과목 분류를 정정합니다.",
        account_replacements: [{ line_no: 1, account_code: "520200" }],
      }),
    );
    expect(screen.queryByRole("button", { name: /^승인$/ })).toBeNull();
  });

  it("replaces raw JSON inbox summaries with a bounded user-facing label", async () => {
    const base = mockClient();
    const listApprovalGates = vi.fn(async () => {
      const inbox = await base.listApprovalGates({ limit: 50 });
      return {
        ...inbox,
        gates: inbox.gates.map((gate, index) => index === 0
          ? {
              ...gate,
              title: "Approve NSL WRITE: POST_JOURNAL",
              summary: JSON.stringify({ tool_id: "FINANCE.POST", raw_payload: "hidden" }),
            }
          : gate),
      };
    });
    const view = renderPage({ ...base, listApprovalGates });

    expect(await screen.findByRole("heading", { name: "보호된 WRITE 승인" })).toBeInTheDocument();
    expect(screen.getByText("보호된 업무 실행 요청입니다.")).toBeInTheDocument();
    expect(screen.getByText("보호된 업무 실행 승인")).toBeInTheDocument();
    expect(view.container.textContent).not.toContain("Approve NSL WRITE");
    expect(view.container.textContent).not.toContain("raw_payload");
    expect(view.container.textContent).not.toContain("FINANCE.POST");
  });

  it("shows a Project application name and request code without exposing raw JSON", async () => {
    const base = mockClient();
    const listApprovalGates = vi.fn(async () => {
      const inbox = await base.listApprovalGates({ limit: 50 });
      return {
        ...inbox,
        gates: inbox.gates.map((gate, index) => index === 0
          ? {
              ...gate,
              title: "Project 신청 결재",
              summary: JSON.stringify({
                purpose: "PROJECT_APPLICATION",
                name: "신규 개발 Project",
                project_request_code: "VO00R260001",
                approval_hash: "must-not-render",
              }),
            }
          : gate),
      };
    });
    const view = renderPage({ ...base, listApprovalGates });

    expect(await screen.findByText("신규 개발 Project · 신청코드 VO00R260001")).toBeInTheDocument();
    expect(view.container.textContent).not.toContain("approval_hash");
    expect(view.container.textContent).not.toContain("must-not-render");
  });

  it("renders the authority-bound Project application review material", async () => {
    const base = mockClient();
    const getApprovalProjection = vi.fn(async (gateId: string) => ({
      ...(await base.getApprovalProjection(gateId)),
      project_application: {
        schema_version: "ae_project_application_review_projection.v1" as const,
        project_request_code: "VO00R260001",
        application_revision: 3,
        application_state: "SUBMITTED",
        approval_state: "PENDING",
        name: "신규 개발 Project",
        overview: "고객용 개발 환경과 운영 절차를 구축합니다.",
        purpose_type: "D",
        requester_subject_id: "employee-1001",
        project_owner_subject_id: "employee-1001",
        project_manager_subject_id: "employee-2001",
        company_id: "company-internal",
        nvt_project_id: "nvt-internal",
        start_date: "2026-12-01",
        end_date: "2027-11-30",
        currency: "KRW",
        initial_members: [
          { subject_id: "employee-1001", member_role: "OWNER" },
          { subject_id: "employee-2001", member_role: "MANAGER" },
        ],
        attachment_count: 1,
        budget_intent: {
          schema_version: "ae_project_budget_intent.v1" as const,
          mode: "ROUGH" as const,
          context_kind: "ANNUAL_MOTHER" as const,
          requested_posting_policy: "CHILD_ONLY" as const,
          fiscal_year: 2027,
          effective_from: "2027-01-01",
          effective_until: "2027-12-31",
          rationale: "연간 운영 예산",
          rough: { currency: "KRW", total_amount: "300000000.0000" },
          account_lines: [],
        },
      },
    }));
    renderPage({ ...base, getApprovalProjection });

    expect(await screen.findByRole("heading", { name: "Project 신청 내용" })).toBeInTheDocument();
    expect(screen.getByText("고객용 개발 환경과 운영 절차를 구축합니다.")).toBeInTheDocument();
    expect(screen.getByText("2026/12/01 - 2027/11/30")).toBeInTheDocument();
    expect(screen.getAllByText("employee-2001")).toHaveLength(2);
    expect(screen.getByRole("heading", { name: "초기 예산 계획" })).toBeInTheDocument();
    expect(screen.getByText("연간 운영 예산")).toBeInTheDocument();
    expect(screen.getByText(/300,000,000/)).toBeInTheDocument();
    expect(screen.queryByText("company-internal")).toBeNull();
    expect(screen.queryByText("nvt-internal")).toBeNull();
  });

  it("shows a bounded diagnostic when the accounting join is unavailable", async () => {
    const base = mockClient();
    const getApprovalProjection = vi.fn(async (gateId: string) => ({
      ...(await base.getApprovalProjection(gateId)),
      accounting_document: {
        schema_version: "ae_accounting_document_projection.v1" as const,
        status: "UNAVAILABLE" as const,
        diagnostic_code: "ae.eos_accounting_display_rejected",
        header: null,
        lines: [],
        totals: null,
        lineage: null,
      },
    }));
    renderPage({ ...base, getApprovalProjection });

    expect(await screen.findByText(/권위 있는 전표 원문/)).toHaveTextContent(
      "권위 있는 전표 원문을 확인할 수 없습니다.",
    );
    expect(screen.queryByText("ae.eos_accounting_display_rejected")).toBeNull();
  });

  it("refreshes a pending accounting projection until authority data is available", async () => {
    const base = mockClient();
    const getApprovalProjection = vi
      .fn<ApprovalClientPort["getApprovalProjection"]>()
      .mockImplementationOnce(async gateId => ({
        ...(await base.getApprovalProjection(gateId)),
        accounting_document: {
          schema_version: "ae_accounting_document_projection.v1" as const,
          status: "UNAVAILABLE" as const,
          diagnostic_code: "ae.eos_accounting_display_rejected",
          header: null,
          lines: [],
          totals: null,
          lineage: null,
        },
      }))
      .mockImplementation(async gateId => ({
        ...(await base.getApprovalProjection(gateId)),
        accounting_document: {
          schema_version: "ae_accounting_document_projection.v1" as const,
          status: "AVAILABLE" as const,
          diagnostic_code: null,
          header: {
            project_code: "T001D260001",
            company_id: "company-1",
            approved_document_ref: "eos.approved-document-envelope:one",
            recognition_date: "2026-11-27",
            currency: "KRW",
            requester_subject_id: "employee-1001",
          },
          lines: [
            { line_no: 1, account_code: "520100", account_name: "외주인건비", description: "외주 인건비", debit: "125000.0000", credit: "0.0000", currency: "KRW" },
            { line_no: 2, account_code: "210200", account_name: "미지급금", description: null, debit: "0.0000", credit: "125000.0000", currency: "KRW" },
          ],
          totals: { debit: "125000.0000", credit: "125000.0000", difference: "0.0000", balanced: true },
          lineage: { candidate_id: "84000000-0000-4000-8000-000000000053", candidate_revision: 3, candidate_hash: `sha256:${"b".repeat(64)}`, approval_case_id: "case-1" },
        },
      }));
    renderPage({ ...base, getApprovalProjection });

    expect(await screen.findByText(/권위 있는 전표 원문/)).toBeInTheDocument();
    expect(await screen.findByRole("table", {}, { timeout: 2_500 })).toHaveTextContent("외주인건비");
    expect(getApprovalProjection.mock.calls.length).toBeGreaterThanOrEqual(2);
  });
});

function renderPage(client: ApprovalClientPort) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <ApprovalPage client={client} now={NOW} />
    </QueryClientProvider>,
  );
}

function mockClient() {
  return createMockApprovalClient({ now: NOW }) as unknown as ApprovalClientPort;
}

function clientWith(
  overrides: Partial<ApprovalClientPort>,
): ApprovalClientPort {
  return {
    ...mockClient(),
    ...overrides,
  };
}

function emptyInbox(): ApprovalInbox {
  return {
    gates: [],
    returned_count: 0,
    scan_truncated: false,
  };
}
