import type { ElectronicApprovalDocument, ElectronicApprovalPreview } from "./electronicApprovalClientPort";

export interface LeaveOriginal {
  readonly document_id: string;
  readonly document_revision: number;
  readonly document_content_hash: string;
  readonly title: string;
  readonly days: readonly {
    readonly effect_id: string;
    readonly leave_date: string;
    readonly leave_class: string;
    readonly original_minutes: number;
    readonly committed_cancelled_minutes: number;
    readonly remaining_minutes: number;
    readonly application_state: "APPLIED" | "PENDING";
  }[];
}
export interface LeaveCancellationRequest {
  readonly original_document_id: string;
  readonly original_document_revision: number;
  readonly original_document_content_hash: string;
  readonly targets: readonly { readonly original_effect_id: string; readonly quantity_minutes: number }[];
  readonly reason: string;
}
export interface LeaveCancellationStatus {
  readonly document_id: string;
  readonly approval_state: string;
  readonly effect_state: "NOT_REQUESTED" | "AWAITING_APPROVAL" | "REJECTED" | "AWAITING_EFFECT" | "BLOCKED" | "APPLIED";
  readonly delivery_state: "NOT_REQUESTED" | "PENDING" | "BLOCKED" | "PUBLISHED";
  readonly event_id: string | null;
  readonly event_payload_hash: string | null;
  readonly attempt_count: number;
  readonly error_code: string | null;
  readonly reopen_required: boolean;
  readonly can_retry: boolean;
}
export interface LeaveCancellationReview {
  readonly preview_hash: string;
  readonly ready_to_submit: boolean;
  readonly blocking_codes: readonly string[];
  readonly targets: readonly { readonly quantity_minutes: number; readonly committed_cancelled_minutes: number; readonly original: { readonly effect: { readonly effective_date: string; readonly quantity_minutes: number } } }[];
  readonly approval: ElectronicApprovalPreview;
}
type Selection = readonly { readonly stage_order: number; readonly subject_id: string }[];
type Draft = { readonly document_id: string; readonly revision_id: string; readonly definition_id: string; readonly title: string; readonly payload: LeaveCancellationRequest };
export interface LeaveCancellationClientPort {
  readonly listOriginals: (cursor?: string | null) => Promise<{ readonly items: readonly { readonly document_id: string; readonly title: string }[]; readonly next_cursor: string | null }>;
  readonly getOriginal: (documentId: string) => Promise<LeaveOriginal>;
  readonly create: (command: Draft) => Promise<ElectronicApprovalDocument>;
  readonly revise: (document: ElectronicApprovalDocument, title: string, payload: LeaveCancellationRequest) => Promise<ElectronicApprovalDocument>;
  readonly preview: (documentId: string, selected: Selection) => Promise<LeaveCancellationReview>;
  readonly submit: (document: ElectronicApprovalDocument, review: LeaveCancellationReview, selected: Selection) => Promise<ElectronicApprovalDocument>;
  readonly status: (documentId: string, operator?: boolean) => Promise<LeaveCancellationStatus>;
  readonly retry: (documentId: string, status: LeaveCancellationStatus, reason: string, requestId: string) => Promise<void>;
}

type WireRequest = (path: string, init?: RequestInit) => Promise<Record<string, unknown>>;
function object(value: unknown): value is Record<string, any> { return value !== null && typeof value === "object" && !Array.isArray(value); }
function invalid(): never { throw new Error("휴가 취소 응답이 올바르지 않습니다."); }
function count(value: unknown): value is number { return Number.isSafeInteger(value) && Number(value) >= 0; }

export function createLeaveCancellationClient(request: WireRequest, document: (value: unknown) => ElectronicApprovalDocument, approval: (value: unknown) => ElectronicApprovalPreview): LeaveCancellationClientPort {
  const command = (path: string, payload: unknown, method = "POST") => request(path, { method, body: JSON.stringify(payload) });
  const path = (id: string) => `/api/v1/electronic-approval/leave-cancellations/${encodeURIComponent(id)}`;
  return Object.freeze({
    async listOriginals(cursor?: string | null) {
      const value = await request(`/api/v1/hr/leave-cancellations/originals${cursor ? `?cursor=${encodeURIComponent(cursor)}` : ""}`);
      if (!Array.isArray(value.items) || value.items.length > 50 || (value.next_cursor !== null && typeof value.next_cursor !== "string")) invalid();
      return { items: value.items.map(item => { if (!object(item) || typeof item.document_id !== "string" || typeof item.title !== "string") invalid(); return { document_id: item.document_id, title: item.title }; }), next_cursor: value.next_cursor as string | null };
    },
    async getOriginal(id: string) {
      const value = await request(`/api/v1/hr/leave-cancellations/originals/${encodeURIComponent(id)}`);
      if (value.document_id !== id || typeof value.title !== "string" || !count(value.document_revision) || typeof value.document_content_hash !== "string" || !Array.isArray(value.days) || value.days.length < 1 || value.days.length > 366) invalid();
      for (const day of value.days) {
        if (!object(day) || typeof day.effect_id !== "string" || typeof day.leave_date !== "string" || !count(day.original_minutes) || !count(day.committed_cancelled_minutes) || !count(day.remaining_minutes) || day.original_minutes !== day.committed_cancelled_minutes + day.remaining_minutes || !["APPLIED", "PENDING"].includes(day.application_state)) invalid();
      }
      return value as unknown as LeaveOriginal;
    },
    async create(payload: Draft) { return document(await command("/api/v1/electronic-approval/leave-cancellations", payload)); },
    async revise(current: ElectronicApprovalDocument, title: string, payload: LeaveCancellationRequest) { return document(await command(path(current.document_id), { revision_id: crypto.randomUUID(), title, payload, expected_version: current.version, expected_revision: current.current_revision_no }, "PATCH")); },
    async preview(id: string, selected: Selection) {
      const value = await command(`/api/v1/electronic-approval/documents/${encodeURIComponent(id)}:preview-cancellation`, { selected_approvers: selected });
      const preview = value.preview;
      if (!object(preview) || typeof preview.preview_hash !== "string" || typeof preview.ready_to_submit !== "boolean" || !Array.isArray(preview.blocking_codes) || !Array.isArray(preview.targets) || preview.targets.some(item => !object(item) || !count(item.quantity_minutes) || !count(item.committed_cancelled_minutes) || !object(item.original) || !object(item.original.effect) || typeof item.original.effect.effective_date !== "string")) invalid();
      const line = approval(value.approval_preview);
      if (line.document_id !== id) invalid();
      return { ...preview, approval: line } as unknown as LeaveCancellationReview;
    },
    async submit(current: ElectronicApprovalDocument, review: LeaveCancellationReview, selected: Selection) { return document(await command(`${path(current.document_id)}:submit`, { expected_version: current.version, expected_revision: current.current_revision_no, content_hash: current.current_revision.content_hash, preview_hash: review.preview_hash, selected_approvers: selected })); },
    async status(id: string, operator = false) {
      const value = await request(`/api/v1/hr/leave-cancellations/${encodeURIComponent(id)}${operator ? "/effect-status" : ""}`);
      if (value.document_id !== id || !["NOT_REQUESTED", "AWAITING_APPROVAL", "REJECTED", "AWAITING_EFFECT", "BLOCKED", "APPLIED"].includes(String(value.effect_state)) || !["NOT_REQUESTED", "PENDING", "BLOCKED", "PUBLISHED"].includes(String(value.delivery_state)) || !count(value.attempt_count) || typeof value.can_retry !== "boolean" || typeof value.reopen_required !== "boolean") invalid();
      return value as unknown as LeaveCancellationStatus;
    },
    async retry(id: string, status: LeaveCancellationStatus, reason: string, requestId: string) {
      if (!status.can_retry || !status.event_id || !status.event_payload_hash || !reason.trim()) throw new Error("복구 권한과 사유를 확인하세요.");
      const value = await command(`/api/v1/hr/leave-cancellations/${encodeURIComponent(id)}:retry-effect`, { request_id: requestId, event_id: status.event_id, event_payload_hash: status.event_payload_hash, expected_attempt_count: status.attempt_count, reason: reason.trim() });
      if (value.document_id !== id || value.request_id !== requestId || value.event_id !== status.event_id || value.event_payload_hash !== status.event_payload_hash || value.attempt_count !== status.attempt_count || value.accepted_state !== "PENDING") invalid();
    },
  });
}
