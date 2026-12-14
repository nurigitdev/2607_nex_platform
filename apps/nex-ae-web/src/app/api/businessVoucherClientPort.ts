import { projectBusinessJourney, type BusinessJourney } from "./businessJourney";

export type BusinessVoucherState =
  | "DRAFT"
  | "READY_FOR_REVIEW"
  | "RETURNED_FOR_CORRECTION"
  | "APPROVED"
  | "POSTED"
  | "INVALIDATED";

export interface BusinessVoucherLine {
  readonly line_no: number;
  readonly account_code: string;
  readonly account_name: string;
  readonly debit_original: string;
  readonly credit_original: string;
  readonly source_record_line_ref: string;
  readonly description: string | null;
  readonly evidence_hash: string;
  readonly budget_commitment_id?: string | null;
}

export interface BusinessVoucherEvidenceAttachment {
  readonly evidence_id: string;
  readonly display_name: string;
  readonly media_type: string;
  readonly size_bytes: number;
  readonly content_sha256: string;
  readonly content_route: string;
  readonly download_route: string;
}

export interface BusinessVoucherDraft {
  readonly candidate_id: string;
  readonly state: BusinessVoucherState;
  readonly version: number;
  readonly current_revision_no: number;
  readonly candidate_hash: string;
  readonly company_id: string;
  readonly project_code: string;
  readonly recognition_date: string;
  readonly transaction_currency: string;
  readonly source_kind: string;
  readonly source_record_ref: string;
  readonly business_work_code: string;
  readonly document_envelope_id: string;
  readonly journey: BusinessJourney;
  readonly approved_document: {
    readonly approved_document_id: string;
    readonly approved_amount: string;
    readonly remaining_amount: string;
    readonly attachment_manifest_hash: string;
  } | null;
  readonly evidence_attachments: {
    readonly attachment_count: number;
    readonly total_size_bytes: number;
    readonly items: readonly BusinessVoucherEvidenceAttachment[];
  };
  readonly lines: readonly BusinessVoucherLine[];
  readonly balance: {
    readonly debit: string;
    readonly credit: string;
    readonly balanced: boolean;
  };
}

export interface BusinessVoucherClientPort {
  readonly clientMode: "mock" | "fetch";
  readonly list: (states?: readonly BusinessVoucherState[]) => Promise<readonly BusinessVoucherDraft[]>;
  readonly get: (candidateId: string) => Promise<BusinessVoucherDraft>;
  readonly create: (input: {
    readonly envelopeId: string;
    readonly projectCode: string;
    readonly recognitionDate: string;
    readonly sourceKind: string;
    readonly sourceRecordRef: string;
    readonly lines: readonly Omit<BusinessVoucherLine, "line_no" | "account_name">[];
  }) => Promise<BusinessVoucherDraft>;
  readonly revise: (
    draft: BusinessVoucherDraft,
    input: {
      readonly recognitionDate: string;
      readonly lines: readonly BusinessVoucherLine[];
      readonly correctionEvidenceFile?: File | null;
    },
  ) => Promise<BusinessVoucherDraft>;
  readonly validate: (draft: BusinessVoucherDraft) => Promise<Record<string, unknown>>;
  readonly submit: (draft: BusinessVoucherDraft) => Promise<Record<string, unknown>>;
}

export class BusinessVoucherClientError extends Error {
  readonly status: string;
  readonly statusCode: number | null;

  constructor(message: string, status = "BUSINESS_VOUCHER_REQUEST_FAILED", statusCode: number | null = null) {
    super(message);
    this.name = "BusinessVoucherClientError";
    this.status = status;
    this.statusCode = statusCode;
  }
}

export function createBusinessVoucherClient({
  mode,
  baseUrl = "",
  fetchImpl,
}: {
  readonly mode: "mock" | "fetch";
  readonly baseUrl?: string;
  readonly fetchImpl?: typeof globalThis.fetch;
}): BusinessVoucherClientPort {
  if (mode === "mock") return createMockClient();
  if (typeof fetchImpl !== "function") {
    throw new BusinessVoucherClientError("Fetch is unavailable.", "FETCH_UNAVAILABLE");
  }
  const request = async (path: string, init?: RequestInit) => {
    const response = await fetchImpl(`${baseUrl}${path}`, {
      credentials: "include",
      headers: { Accept: "application/json", "Content-Type": "application/json" },
      ...init,
    });
    const payload = await readJson(response);
    if (!response.ok) {
      throw new BusinessVoucherClientError(
        text(payload.detail, "전표 요청을 처리하지 못했습니다."),
        text(payload.error_code, "BUSINESS_VOUCHER_REQUEST_FAILED"),
        response.status,
      );
    }
    return payload;
  };
  const client: BusinessVoucherClientPort = {
    clientMode: "fetch" as const,
    async list(states: readonly BusinessVoucherState[] = []) {
      const query = new URLSearchParams();
      states.forEach(state => query.append("state", state));
      const payload = await request(`/api/v1/business-voucher-drafts${query.size ? `?${query}` : ""}`);
      if (!Array.isArray(payload.items)) throw invalidResponse();
      return payload.items.map(item => projectDraft(item, baseUrl));
    },
    async get(candidateId: string) {
      return projectDraft(await request(`/api/v1/business-voucher-drafts/${encodeURIComponent(candidateId)}`), baseUrl);
    },
    async create(input) {
      return projectDraft(await request("/api/v1/business-voucher-drafts", {
        method: "POST",
        body: JSON.stringify({
          client_command_id: crypto.randomUUID(),
          envelope_id: input.envelopeId,
          project_code: input.projectCode,
          recognition_date: input.recognitionDate,
          source_kind: input.sourceKind,
          source_record_ref: input.sourceRecordRef,
          lines: input.lines,
        }),
      }), baseUrl);
    },
    async revise(draft, input) {
      const commandId = crypto.randomUUID();
      const evidenceAdditions = input.correctionEvidenceFile
        ? [await uploadCorrectionEvidence({
            baseUrl,
            fetchImpl,
            draft,
            file: input.correctionEvidenceFile,
            commandId,
          })]
        : [];
      return projectDraft(await request(`/api/v1/business-voucher-drafts/${encodeURIComponent(draft.candidate_id)}`, {
        method: "PATCH",
        body: JSON.stringify({
          client_command_id: commandId,
          expected_version: draft.version,
          expected_revision: draft.current_revision_no,
          expected_candidate_hash: draft.candidate_hash,
          recognition_date: input.recognitionDate,
          lines: input.lines.map(line => ({
            account_code: line.account_code,
            debit_original: line.debit_original,
            credit_original: line.credit_original,
            source_record_line_ref: line.source_record_line_ref,
            description: line.description,
            evidence_hash: line.evidence_hash,
          })),
          ...(evidenceAdditions.length > 0
            ? { evidence_additions: evidenceAdditions }
            : {}),
        }),
      }), baseUrl);
    },
    async validate(draft) {
      return request(`/api/v1/business-voucher-drafts/${encodeURIComponent(draft.candidate_id)}:validate`, {
        method: "POST",
        body: JSON.stringify({ as_of: new Date().toISOString() }),
      });
    },
    async submit(draft) {
      return request(`/api/v1/business-voucher-drafts/${encodeURIComponent(draft.candidate_id)}:submit-for-accounting`, {
        method: "POST",
        body: JSON.stringify({
          client_command_id: crypto.randomUUID(),
          expected_version: draft.version,
          expected_revision: draft.current_revision_no,
          expected_candidate_hash: draft.candidate_hash,
          confirmed: true,
        }),
      });
    },
  };
  return Object.freeze(client);
}

async function uploadCorrectionEvidence({
  baseUrl,
  fetchImpl,
  draft,
  file,
  commandId,
}: {
  readonly baseUrl: string;
  readonly fetchImpl: typeof globalThis.fetch;
  readonly draft: BusinessVoucherDraft;
  readonly file: File;
  readonly commandId: string;
}) {
  const batchId = crypto.randomUUID();
  const evidenceId = crypto.randomUUID();
  await jsonFetch(fetchImpl, baseUrl, "/api/v1/voucher-attachments/batches", {
    method: "POST",
    body: JSON.stringify({
      attachment_batch_id: batchId,
      conversation_id: draft.candidate_id,
      interaction_id: commandId,
    }),
  });
  const form = new FormData();
  form.append("attachment_id", evidenceId);
  form.append("file", file);
  const uploadedResponse = await fetchImpl(
    `${baseUrl}/api/v1/voucher-attachments/batches/${encodeURIComponent(batchId)}/items`,
    {
      method: "POST",
      credentials: "include",
      headers: { Accept: "application/json" },
      body: form,
    },
  );
  const uploaded = await readJson(uploadedResponse);
  if (!uploadedResponse.ok) throw requestError(uploaded, uploadedResponse.status);
  await jsonFetch(fetchImpl, baseUrl, `/api/v1/voucher-attachments/batches/${encodeURIComponent(batchId)}/finalize`, { method: "POST" });
  await jsonFetch(fetchImpl, baseUrl, `/api/v1/voucher-attachments/batches/${encodeURIComponent(batchId)}/lock`, { method: "POST" });
  if (!isObject(uploaded.attachment) || !isObject(uploaded.resolution)) throw invalidResponse();
  return {
    evidence_id: evidenceId,
    evidence_type: "RECEIPT",
    object_ref: text(uploaded.resolution.object_ref),
    display_name: file.name,
    media_type: text(uploaded.attachment.media_type),
    size_bytes: integer(uploaded.attachment.size_bytes),
    content_sha256: text(uploaded.attachment.content_sha256),
    source_identity: null,
    external_document_no: null,
    issue_date: null,
    evidence_amount: null,
    evidence_currency: null,
  };
}

async function jsonFetch(
  fetchImpl: typeof globalThis.fetch,
  baseUrl: string,
  path: string,
  init: RequestInit,
) {
  const response = await fetchImpl(`${baseUrl}${path}`, {
    credentials: "include",
    headers: { Accept: "application/json", "Content-Type": "application/json" },
    ...init,
  });
  const payload = await readJson(response);
  if (!response.ok) throw requestError(payload, response.status);
  return payload;
}

function requestError(payload: Record<string, unknown>, statusCode: number) {
  return new BusinessVoucherClientError(
    text(payload.detail, "전표 요청을 처리하지 못했습니다."),
    text(payload.error_code, "BUSINESS_VOUCHER_REQUEST_FAILED"),
    statusCode,
  );
}

function createMockClient(): BusinessVoucherClientPort {
  const items: BusinessVoucherDraft[] = [];
  const client: BusinessVoucherClientPort = {
    clientMode: "mock" as const,
    async list(states: readonly BusinessVoucherState[] = []) {
      return items.filter(item => states.length === 0 || states.includes(item.state));
    },
    async get(candidateId: string) {
      const found = items.find(item => item.candidate_id === candidateId);
      if (!found) throw new BusinessVoucherClientError("전표 초안을 찾을 수 없습니다.", "NOT_FOUND", 404);
      return found;
    },
    async create() { throw new BusinessVoucherClientError("Mock draft creation requires a seeded approval."); },
    async revise(draft, input) {
      const next = { ...draft, recognition_date: input.recognitionDate, lines: input.lines };
      items.splice(items.indexOf(draft), 1, next);
      return next;
    },
    async validate() { return { status: "PASS" }; },
    async submit() { return { state: "READY_FOR_REVIEW" }; },
  };
  return Object.freeze(client);
}

function projectDraft(value: unknown, baseUrl: string): BusinessVoucherDraft {
  if (
    !isObject(value)
    || !Array.isArray(value.lines)
    || !isObject(value.balance)
    || !isObject(value.evidence_attachments)
    || !Array.isArray(value.evidence_attachments.items)
  ) throw invalidResponse();
  const evidenceItems = value.evidence_attachments.items.map(item => projectEvidence(item, baseUrl));
  const evidenceCount = integer(value.evidence_attachments.attachment_count);
  const evidenceSize = integer(value.evidence_attachments.total_size_bytes);
  if (
    evidenceCount !== evidenceItems.length
    || evidenceSize !== evidenceItems.reduce((total, item) => total + item.size_bytes, 0)
  ) throw invalidResponse();
  return Object.freeze({
    candidate_id: text(value.candidate_id),
    state: text(value.state) as BusinessVoucherState,
    version: integer(value.version),
    current_revision_no: integer(value.current_revision_no),
    candidate_hash: text(value.candidate_hash),
    company_id: text(value.company_id),
    project_code: text(value.project_code),
    recognition_date: text(value.recognition_date),
    transaction_currency: text(value.transaction_currency),
    source_kind: text(value.source_kind),
    source_record_ref: text(value.source_record_ref),
    business_work_code: text(value.business_work_code),
    document_envelope_id: text(value.document_envelope_id),
    journey: projectBusinessJourney(value.journey),
    approved_document: isObject(value.approved_document) ? {
      approved_document_id: text(value.approved_document.approved_document_id),
      approved_amount: text(value.approved_document.approved_amount),
      remaining_amount: text(value.approved_document.remaining_amount),
      attachment_manifest_hash: text(value.approved_document.attachment_manifest_hash),
    } : null,
    evidence_attachments: {
      attachment_count: evidenceCount,
      total_size_bytes: evidenceSize,
      items: evidenceItems,
    },
    lines: value.lines.map(projectLine),
    balance: {
      debit: text(value.balance.debit),
      credit: text(value.balance.credit),
      balanced: value.balance.balanced === true,
    },
  });
}

function projectEvidence(value: unknown, baseUrl: string): BusinessVoucherEvidenceAttachment {
  if (!isObject(value)) throw invalidResponse();
  const size = integer(value.size_bytes);
  const contentSha256 = text(value.content_sha256);
  if (size < 0 || !/^[0-9a-f]{64}$/.test(contentSha256)) throw invalidResponse();
  return {
    evidence_id: text(value.evidence_id),
    display_name: text(value.display_name),
    media_type: text(value.media_type),
    size_bytes: size,
    content_sha256: contentSha256,
    content_route: resourceRoute(baseUrl, value.content_route),
    download_route: resourceRoute(baseUrl, value.download_route),
  };
}

function resourceRoute(baseUrl: string, value: unknown): string {
  const route = text(value);
  if (!route.startsWith("/api/v1/business-voucher-drafts/")) throw invalidResponse();
  return `${baseUrl.replace(/\/$/, "")}${route}`;
}

function projectLine(value: unknown): BusinessVoucherLine {
  if (!isObject(value)) throw invalidResponse();
  return {
    line_no: integer(value.line_no),
    account_code: text(value.account_code),
    account_name: text(value.account_name),
    debit_original: text(value.debit_original),
    credit_original: text(value.credit_original),
    source_record_line_ref: text(value.source_record_line_ref),
    description: typeof value.description === "string" ? value.description : null,
    evidence_hash: text(value.evidence_hash),
    budget_commitment_id: typeof value.budget_commitment_id === "string"
      ? value.budget_commitment_id
      : null,
  };
}

async function readJson(response: Response): Promise<Record<string, unknown>> {
  try {
    const value: unknown = await response.json();
    if (!isObject(value)) throw invalidResponse();
    return value;
  } catch (error) {
    if (error instanceof BusinessVoucherClientError) throw error;
    throw invalidResponse();
  }
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}
function text(value: unknown, fallback = ""): string { return typeof value === "string" ? value : fallback; }
function integer(value: unknown): number { if (typeof value !== "number" || !Number.isInteger(value)) throw invalidResponse(); return value; }
function invalidResponse() { return new BusinessVoucherClientError("전표 응답 형식이 올바르지 않습니다.", "INVALID_RESPONSE", 502); }
