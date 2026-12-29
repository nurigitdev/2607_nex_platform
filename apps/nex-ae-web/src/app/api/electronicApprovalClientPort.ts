import { createLeaveCancellationClient, type LeaveCancellationClientPort } from "./leaveCancellationClientPort";

export type ElectronicApprovalState = "DRAFT" | "SUBMITTED" | "APPROVED" | "REJECTED" | "CANCELLED";
export type TemplateControl = "TEXT" | "MULTILINE_TEXT" | "DATE" | "DATE_RANGE" | "NUMBER" | "MONEY" | "SELECT" | "EMPLOYEE" | "COMPANY" | "PROJECT";

export interface ElectronicApprovalField {
  readonly key: string;
  readonly label: string;
  readonly control: TemplateControl;
  readonly required: boolean;
  readonly options?: readonly string[];
}

export interface ElectronicApprovalDefinition {
  readonly definition_id: string;
  readonly document_type_code: string;
  readonly display_name_ko: string;
  readonly aggregate_class: string;
  readonly amount_policy: "REQUIRED" | "OPTIONAL" | "FORBIDDEN";
  readonly project_policy: "REQUIRED" | "OPTIONAL" | "FORBIDDEN";
  readonly privacy_classification: string;
  readonly definition_digest: string;
  readonly template_definition: {
    readonly template_kind: "FIELD_LIST";
    readonly title: { readonly default: string; readonly editable: boolean; readonly required: boolean };
    readonly fields: readonly ElectronicApprovalField[];
  };
}

export interface ElectronicApprovalDocument {
  readonly document_id: string;
  readonly definition_id: string;
  readonly document_type_code: string;
  readonly company_id: string;
  readonly state: ElectronicApprovalState;
  readonly rejection_reason: string | null;
  readonly version: number;
  readonly current_revision_no: number;
  readonly current_revision: {
    readonly revision_id: string;
    readonly title: string;
    readonly project_code: string | null;
    readonly payload: Readonly<Record<string, unknown>>;
    readonly content_hash: string;
  };
}

export interface ElectronicApprovalPreview {
  readonly preview_hash: string;
  readonly document_id: string;
  readonly revision_no: number;
  readonly document_version: number;
  readonly effective_at: string;
  readonly required_stages: readonly {
    readonly stage_order: number;
    readonly line_type?: "APPROVAL" | "CONSENT";
    readonly authority_role?: string | null;
    readonly position_type: string;
    readonly candidates: readonly {
      readonly subject_id: string;
      readonly display_name: string;
      readonly authority_hash: string;
    }[];
  }[];
}

export interface ElectronicApprovalDraftCommand {
  readonly document_id: string;
  readonly revision_id: string;
  readonly definition_id: string;
  readonly company_id?: string;
  readonly company_code?: string;
  readonly title: string;
  readonly project_code: string | null;
  readonly payload: Readonly<Record<string, unknown>>;
  readonly attachment_manifest: readonly Record<string, unknown>[];
  readonly expected_version?: number;
  readonly expected_revision?: number;
}

export interface ElectronicApprovalClientPort {
  readonly leaveCancellation?: LeaveCancellationClientPort;
  readonly clientMode: "mock" | "fetch";
  readonly listCatalog: () => Promise<readonly ElectronicApprovalDefinition[]>;
  readonly listDocuments: (states?: readonly ElectronicApprovalState[]) => Promise<readonly ElectronicApprovalDocument[]>;
  readonly create: (command: ElectronicApprovalDraftCommand) => Promise<ElectronicApprovalDocument>;
  readonly revise: (documentId: string, command: ElectronicApprovalDraftCommand) => Promise<ElectronicApprovalDocument>;
  readonly previewApproval: (documentId: string, effectiveAt: string) => Promise<ElectronicApprovalPreview>;
  readonly submit: (
    document: ElectronicApprovalDocument,
    preview: ElectronicApprovalPreview,
    selectedApprovers: readonly { readonly stage_order: number; readonly subject_id: string }[],
  ) => Promise<ElectronicApprovalDocument>;
}

export class ElectronicApprovalClientError extends Error {
  readonly status: string;
  readonly statusCode: number | null;

  constructor(message: string, status = "ELECTRONIC_APPROVAL_REQUEST_FAILED", statusCode: number | null = null) {
    super(message);
    this.name = "ElectronicApprovalClientError";
    this.status = status;
    this.statusCode = statusCode;
  }
}

export function createElectronicApprovalClient({
  mode,
  baseUrl = "",
  fetchImpl,
}: {
  readonly mode: "mock" | "fetch";
  readonly baseUrl?: string;
  readonly fetchImpl?: typeof globalThis.fetch;
}): ElectronicApprovalClientPort {
  if (mode === "mock") return createMockClient();
  if (typeof fetchImpl !== "function") throw new ElectronicApprovalClientError("Fetch is unavailable.", "FETCH_UNAVAILABLE");
  const request = async (path: string, init?: RequestInit) => {
    const response = await fetchImpl(`${baseUrl}${path}`, {
      credentials: "include",
      headers: { Accept: "application/json", "Content-Type": "application/json" },
      ...init,
    });
    const payload = await readJson(response);
    if (!response.ok) {
      throw new ElectronicApprovalClientError(
        text(payload.detail, "전자결재 요청을 처리하지 못했습니다."),
        text(payload.error_code, "ELECTRONIC_APPROVAL_REQUEST_FAILED"),
        response.status,
      );
    }
    return payload;
  };
  const client: ElectronicApprovalClientPort = {
    clientMode: "fetch" as const,
    leaveCancellation: createLeaveCancellationClient(request, projectDocument, projectPreview),
    async listCatalog() {
      const payload = await request("/api/v1/electronic-approval/catalog?renderer_version=2");
      if (!Array.isArray(payload.items)) throw invalidResponse();
      return payload.items.map(projectDefinition);
    },
    async listDocuments(states: readonly ElectronicApprovalState[] = []) {
      const query = new URLSearchParams();
      states.forEach(state => query.append("state", state));
      const payload = await request(`/api/v1/electronic-approval/documents${query.size ? `?${query}` : ""}`);
      if (!Array.isArray(payload.items)) throw invalidResponse();
      return payload.items.map(projectDocument);
    },
    async create(command) {
      return projectDocument(await request("/api/v1/electronic-approval/documents", {
        method: "POST", body: JSON.stringify(command),
      }));
    },
    async revise(documentId, command) {
      return projectDocument(await request(`/api/v1/electronic-approval/documents/${encodeURIComponent(documentId)}`, {
        method: "PATCH", body: JSON.stringify(command),
      }));
    },
    async previewApproval(documentId, effectiveAt) {
      return projectPreview(await request(`/api/v1/electronic-approval/documents/${encodeURIComponent(documentId)}:preview-approval`, {
        method: "POST", body: JSON.stringify({ effective_at: effectiveAt }),
      }));
    },
    async submit(document, preview, selectedApprovers) {
      return projectDocument(await request(`/api/v1/electronic-approval/documents/${encodeURIComponent(document.document_id)}:submit`, {
        method: "POST",
        body: JSON.stringify({
          expected_version: document.version,
          expected_revision: document.current_revision_no,
          content_hash: document.current_revision.content_hash,
          effective_at: preview.effective_at,
          preview_hash: preview.preview_hash,
          selected_approvers: selectedApprovers,
        }),
      }));
    },
  };
  return Object.freeze(client);
}

function createMockClient(): ElectronicApprovalClientPort {
  const documents: ElectronicApprovalDocument[] = [];
  const definition: ElectronicApprovalDefinition = {
    definition_id: "85000000-0000-4000-8000-000000000001",
    document_type_code: "GENERAL.MEMO.PROPOSE",
    display_name_ko: "기안서",
    aggregate_class: "NON_FINANCIAL_APPROVAL",
    amount_policy: "FORBIDDEN",
    project_policy: "OPTIONAL",
    privacy_classification: "INTERNAL",
    definition_digest: `sha256:${"a".repeat(64)}`,
    template_definition: {
      template_kind: "FIELD_LIST",
      title: { default: "기안서", editable: true, required: true },
      fields: [{ key: "details", label: "내용", control: "MULTILINE_TEXT", required: true }],
    },
  };
  const client: ElectronicApprovalClientPort = {
    clientMode: "mock" as const,
    async listCatalog() { return [definition]; },
    async listDocuments(states: readonly ElectronicApprovalState[] = []) {
      return documents.filter(item => !states.length || states.includes(item.state));
    },
    async create(command) {
      const value = documentFromCommand(command, 1, 1);
      documents.push(value);
      return value;
    },
    async revise(documentId, command) {
      const current = documents.find(item => item.document_id === documentId);
      if (!current) throw new ElectronicApprovalClientError("문서를 찾을 수 없습니다.", "NOT_FOUND", 404);
      const value = documentFromCommand(command, current.version + 1, current.current_revision_no + 1);
      documents.splice(documents.indexOf(current), 1, value);
      return value;
    },
    async previewApproval(documentId, effectiveAt) {
      return {
        preview_hash: `sha256:${"b".repeat(64)}`,
        document_id: documentId,
        revision_no: 1,
        document_version: 1,
        effective_at: effectiveAt,
        required_stages: [{
          stage_order: 1,
          position_type: "TEAM_LEAD",
          candidates: [{ subject_id: "manager-1", display_name: "팀장", authority_hash: `sha256:${"c".repeat(64)}` }],
        }],
      };
    },
    async submit(document) { return { ...document, state: "SUBMITTED", version: document.version + 1 }; },
  };
  return Object.freeze(client);
}

function documentFromCommand(command: ElectronicApprovalDraftCommand, version: number, revisionNo: number): ElectronicApprovalDocument {
  return {
    document_id: command.document_id,
    definition_id: command.definition_id,
    document_type_code: "GENERAL.MEMO.PROPOSE",
    company_id: command.company_id ?? "mock-company",
    state: "DRAFT",
    rejection_reason: null,
    version,
    current_revision_no: revisionNo,
    current_revision: {
      revision_id: command.revision_id,
      title: command.title,
      project_code: command.project_code,
      payload: command.payload,
      content_hash: `sha256:${"d".repeat(64)}`,
    },
  };
}

function projectDefinition(value: unknown): ElectronicApprovalDefinition {
  if (!isObject(value) || !isObject(value.template_definition) || !isObject(value.template_definition.title) || !Array.isArray(value.template_definition.fields)) throw invalidResponse();
  return {
    definition_id: text(value.definition_id),
    document_type_code: text(value.document_type_code),
    display_name_ko: text(value.display_name_ko),
    aggregate_class: text(value.aggregate_class),
    amount_policy: text(value.amount_policy) as ElectronicApprovalDefinition["amount_policy"],
    project_policy: text(value.project_policy) as ElectronicApprovalDefinition["project_policy"],
    privacy_classification: text(value.privacy_classification),
    definition_digest: text(value.definition_digest),
    template_definition: {
      template_kind: "FIELD_LIST",
      title: {
        default: text(value.template_definition.title.default),
        editable: Boolean(value.template_definition.title.editable),
        required: Boolean(value.template_definition.title.required),
      },
      fields: value.template_definition.fields.map(projectField),
    },
  };
}

function projectField(value: unknown): ElectronicApprovalField {
  if (!isObject(value)) throw invalidResponse();
  return {
    key: text(value.key), label: text(value.label), control: text(value.control) as TemplateControl,
    required: Boolean(value.required), options: Array.isArray(value.options) ? value.options.map(item => text(item)) : undefined,
  };
}

function projectDocument(value: unknown): ElectronicApprovalDocument {
  if (!isObject(value) || !isObject(value.current_revision)) throw invalidResponse();
  return {
    document_id: text(value.document_id),
    definition_id: text(value.definition_id),
    document_type_code: text(value.document_type_code),
    company_id: text(value.company_id),
    state: text(value.state) as ElectronicApprovalState,
    rejection_reason: typeof value.rejection_reason === "string" ? value.rejection_reason : null,
    version: integer(value.version),
    current_revision_no: integer(value.current_revision_no),
    current_revision: {
      revision_id: text(value.current_revision.revision_id),
      title: text(value.current_revision.title),
      project_code: typeof value.current_revision.project_code === "string" ? value.current_revision.project_code : null,
      payload: isObject(value.current_revision.payload) ? value.current_revision.payload : {},
      content_hash: text(value.current_revision.content_hash),
    },
  };
}

function projectPreview(value: unknown): ElectronicApprovalPreview {
  if (!isObject(value) || !Array.isArray(value.required_stages)) throw invalidResponse();
  return {
    preview_hash: text(value.preview_hash), document_id: text(value.document_id),
    revision_no: integer(value.revision_no), document_version: integer(value.document_version), effective_at: text(value.effective_at),
    required_stages: value.required_stages.map(stage => {
      if (!isObject(stage) || !Array.isArray(stage.candidates)) throw invalidResponse();
      return {
        stage_order: integer(stage.stage_order), position_type: text(stage.position_type),
        ...(stage.line_type === "APPROVAL" || stage.line_type === "CONSENT" ? { line_type: stage.line_type } : {}),
        ...(typeof stage.authority_role === "string" ? { authority_role: stage.authority_role } : {}),
        candidates: stage.candidates.map(candidate => {
          if (!isObject(candidate)) throw invalidResponse();
          return { subject_id: text(candidate.subject_id), display_name: text(candidate.display_name), authority_hash: text(candidate.authority_hash) };
        }),
      };
    }),
  };
}

function invalidResponse() { return new ElectronicApprovalClientError("전자결재 응답이 올바르지 않습니다.", "ELECTRONIC_APPROVAL_RESPONSE_INVALID"); }
function text(value: unknown, fallback = "") { return typeof value === "string" && value.trim() ? value.trim() : fallback; }
function integer(value: unknown) { if (!Number.isInteger(value)) throw invalidResponse(); return Number(value); }
function isObject(value: unknown): value is Record<string, any> { return Boolean(value) && typeof value === "object" && !Array.isArray(value); }
async function readJson(response: Response): Promise<Record<string, unknown>> { try { const value: unknown = await response.json(); return isObject(value) ? value : {}; } catch { return {}; } }
