import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ElectronicApprovalClientPort, ElectronicApprovalDocument, ElectronicApprovalPreview } from "../../app/api/electronicApprovalClientPort";
import type { LeaveCancellationClientPort, LeaveCancellationReview, LeaveCancellationStatus } from "../../app/api/leaveCancellationClientPort";
import { LeaveCancellationEditor, LeaveCancellationRecovery } from "./LeaveCancellationEditor";

afterEach(cleanup);
const HASH = `sha256:${"a".repeat(64)}`;
const ORIGINAL = { document_id: "original", document_revision: 1, document_content_hash: HASH, title: "연차 신청",
  days: [{ effect_id: "day-one", leave_date: "2026-12-30", leave_class: "ANNUAL_LEAVE", original_minutes: 480, committed_cancelled_minutes: 0, remaining_minutes: 480, application_state: "APPLIED" as const }] };
const PAYLOAD = { original_document_id: ORIGINAL.document_id, original_document_revision: 1, original_document_content_hash: HASH, targets: [{ original_effect_id: "day-one", quantity_minutes: 120 }], reason: "계획 변경" };
const DOC: ElectronicApprovalDocument = { document_id: "cancellation", definition_id: "definition", document_type_code: "HR.LEAVE.CANCEL", company_id: "company", state: "DRAFT", rejection_reason: null, version: 1, current_revision_no: 1,
  current_revision: { revision_id: "rev", title: "휴가 취소", project_code: null, payload: PAYLOAD, content_hash: HASH } };
const APPROVAL: ElectronicApprovalPreview = { document_id: DOC.document_id, preview_hash: HASH, revision_no: 1, document_version: 1, effective_at: "2026-12-29T00:00:00Z", required_stages: [
  { stage_order: 1, position_type: "TEAM_LEAD", line_type: "APPROVAL", candidates: [{ subject_id: "lead", display_name: "팀장", authority_hash: HASH }] },
  { stage_order: 2, position_type: "", line_type: "CONSENT", authority_role: "hr_approver", candidates: [] },
] };
const REVIEW: LeaveCancellationReview = { preview_hash: HASH, ready_to_submit: true, blocking_codes: [], approval: APPROVAL, targets: [{ quantity_minutes: 120, committed_cancelled_minutes: 0, original: { effect: { effective_date: "2026-12-30", quantity_minutes: 480 } } }] };
const STATUS: LeaveCancellationStatus = { document_id: DOC.document_id, approval_state: "APPROVED", effect_state: "AWAITING_EFFECT", delivery_state: "PENDING", event_id: "event", event_payload_hash: HASH, attempt_count: 1, error_code: null, reopen_required: false, can_retry: false };
function port(changes: Partial<LeaveCancellationClientPort> = {}): LeaveCancellationClientPort {
  return { listOriginals: async () => ({ items: [{ document_id: ORIGINAL.document_id, title: ORIGINAL.title }], next_cursor: null }), getOriginal: async () => ORIGINAL,
    create: async () => DOC, revise: async () => DOC, preview: async () => REVIEW, submit: async () => ({ ...DOC, state: "SUBMITTED" }), status: async () => STATUS, retry: async () => {}, ...changes };
}
function editor(cancellation: LeaveCancellationClientPort, document: ElectronicApprovalDocument | null = DOC, queryClient?: QueryClient) {
  const client: ElectronicApprovalClientPort = { clientMode: "fetch", leaveCancellation: cancellation, listCatalog: async () => [], listDocuments: async () => [], create: async () => DOC, revise: async () => DOC, previewApproval: async () => APPROVAL, submit: async () => DOC };
  return render(<QueryClientProvider client={queryClient ?? new QueryClient({ defaultOptions: { queries: { retry: false } } })}><LeaveCancellationEditor client={client} definition={{ definition_id: "definition", display_name_ko: "휴가 취소 신청서" }} document={document} onChanged={async () => {}} /></QueryClientProvider>);
}

describe("cancellation review UI component, not installed acceptance", () => {
  it("uses original selectors/minutes and a reason, never company/actor authority", async () => {
    const user = userEvent.setup();
    const create = vi.fn(async () => DOC);
    editor(port({ create }), null);
    await screen.findByRole("option", { name: ORIGINAL.title });
    await user.selectOptions(screen.getByLabelText("승인된 원본 휴가"), ORIGINAL.document_id);
    await user.click(await screen.findByLabelText("2026/12/30 취소 선택"));
    await user.type(screen.getByLabelText(/취소 사유/), "일정 변경");
    await user.click(screen.getByRole("button", { name: "초안 저장" }));
    await waitFor(() => expect(create).toHaveBeenCalledTimes(1));
    expect(create.mock.calls[0][0]).toMatchObject({ definition_id: "definition", payload: { targets: [{ original_effect_id: "day-one", quantity_minutes: 480 }], reason: "일정 변경" } });
    expect(create.mock.calls[0][0]).not.toHaveProperty("company_id");
    expect(screen.queryByLabelText("Project Code")).not.toBeInTheDocument();
  });
  it("keeps mandatory HR consent while selecting only organizational approval", async () => {
    const user = userEvent.setup();
    const submit = vi.fn(async () => ({ ...DOC, state: "SUBMITTED" as const }));
    editor(port({ submit }));
    expect(screen.getByRole("button", { name: "취소 상신" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "결재선 조회" }));
    expect(await screen.findByText("2단계 · 인사 담당 합의")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "취소 내용 확인" }));
    await screen.findByText("취소 내용 확인 완료");
    await user.click(screen.getByRole("button", { name: "취소 상신" }));
    await waitFor(() => expect(submit).toHaveBeenCalledWith(DOC, REVIEW, [{ stage_order: 1, subject_id: "lead" }]));
  });
  it("invalidates confirmation after edits and never treats approval as restoration", async () => {
    const user = userEvent.setup();
    editor(port());
    await user.click(screen.getByRole("button", { name: "결재선 조회" }));
    await screen.findByLabelText("1단계 결재자");
    await user.click(screen.getByRole("button", { name: "취소 내용 확인" }));
    await screen.findByText("취소 내용 확인 완료");
    await user.type(screen.getByLabelText(/취소 사유/), " 추가");
    expect(screen.getByRole("button", { name: "취소 상신" })).toBeDisabled();
    expect(await screen.findByText("반영: 승인됨 · 반영 대기")).toBeInTheDocument();
    expect(screen.queryByText("반영: 반영 완료")).not.toBeInTheDocument();
  });
  it("keeps blocked months and unapplied originals fail-closed", async () => {
    editor(port({ getOriginal: async () => ({ ...ORIGINAL, days: [{ ...ORIGINAL.days[0], application_state: "PENDING" }] }), status: async () => ({ ...STATUS, effect_state: "BLOCKED", delivery_state: "BLOCKED", reopen_required: true }) }));
    expect(await screen.findByLabelText("2026/12/30 취소 선택")).toBeDisabled();
    expect(await screen.findByText("담당자의 명시적인 월 재개 후 반영 복구가 필요합니다.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "동일 요청 반영 재시도" })).not.toBeInTheDocument();
  });
  it("replays the same explicit recovery identity after an ACK error", async () => {
    const user = userEvent.setup();
    const retry = vi.fn().mockResolvedValue(undefined).mockRejectedValueOnce(new Error("응답 확인 필요"));
    const status = { ...STATUS, effect_state: "APPLIED" as const, delivery_state: "BLOCKED" as const, can_retry: true };
    render(<LeaveCancellationRecovery port={port({ retry, status: async () => status })} />);
    await user.type(screen.getByLabelText("취소 문서 참조"), DOC.document_id);
    await user.click(screen.getByRole("button", { name: "반영 상태 조회" }));
    const button = await screen.findByRole("button", { name: "동일 요청 반영 재시도" });
    expect(button).toBeDisabled();
    await user.type(screen.getByLabelText(/복구 사유/), "전달 응답 확인");
    await user.click(button);
    await screen.findByText("응답 확인 필요");
    await user.click(button);
    await waitFor(() => expect(retry).toHaveBeenCalledTimes(2));
    expect(retry.mock.calls[0][3]).toBe(retry.mock.calls[1][3]);
    expect(screen.getByText("반영은 완료되었으며 전달 확인이 필요합니다.")).toBeInTheDocument();
    await screen.findByText("동일 요청의 반영 재시도를 접수했습니다.");
    await waitFor(() => expect(button).toBeEnabled());
    await user.click(button);
    await waitFor(() => expect(retry).toHaveBeenCalledTimes(3));
    expect(retry.mock.calls[2][3]).not.toBe(retry.mock.calls[1][3]);
  });
});
