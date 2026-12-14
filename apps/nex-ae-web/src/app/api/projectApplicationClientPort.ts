export type ProjectApplicationState = "DRAFT" | "SUBMITTED" | "APPROVED" | "REJECTED";
export type ProjectApplicationPurpose = "D" | "M" | "S" | "O" | "I" | "G";
export type ProjectApplicationMemberRole = "OWNER" | "MANAGER" | "MEMBER" | "VIEWER";

export interface ProjectApplicationMember {
  readonly subjectId: string;
  readonly memberRole: ProjectApplicationMemberRole;
}

export interface ProjectApplicationAttachmentItem {
  readonly attachment_id: string;
  readonly display_name: string;
  readonly media_type: string;
  readonly size_bytes: number;
  readonly content_sha256: string;
}

export interface ProjectApplicationAttachmentManifest {
  readonly schema_version: "ae_project_application_attachment_manifest.v1";
  readonly attachment_batch_id: string;
  readonly attachment_manifest_hash: string;
  readonly attachment_count: number;
  readonly total_size_bytes: number;
  readonly items: readonly ProjectApplicationAttachmentItem[];
}

export interface ProjectApplicationRejectionReceipt {
  readonly rejectedAt: string;
  readonly rejectionReason: string;
  readonly stageOrder: number;
}

export interface ProjectHandoffReadiness {
  readonly projectCode: string;
  readonly projectStatus: "ACTIVE" | "INACTIVE" | "CLOSING" | "CLOSED";
  readonly projectVersion: number;
  readonly authorizationSyncState: "PENDING" | "IN_SYNC" | "FAILED";
  readonly agentSyncState: "PENDING" | "IN_SYNC" | "FAILED";
  readonly budgetReadiness: "LEGACY_NOT_DECLARED" | "BUDGET_DETAIL_REQUIRED" | "INITIAL_FINALIZATION_PENDING" | "BUDGET_APPROVED" | "BUDGET_AMENDMENT_PENDING" | "BUDGET_BLOCKED";
  readonly budgetBlockReason: string | null;
  readonly spendingAuthority: "AVAILABLE" | "BLOCKED";
  readonly downstreamReady: boolean;
}

export interface ProjectBudgetIntentLine {
  readonly line_no: number;
  readonly account_code: string;
  readonly currency: string;
  readonly amount: string;
  readonly partition_intent: "MOTHER_DIRECT" | "UNALLOCATED_POOL" | null;
  readonly effective_from: string;
  readonly effective_until: string | null;
  readonly rationale: string;
}

export interface ProjectBudgetIntent {
  readonly schema_version: "ae_project_budget_intent.v1";
  readonly mode: "ROUGH" | "ACCOUNT_DETAILED";
  readonly context_kind: "ANNUAL_MOTHER" | "CHILD_PROJECT";
  readonly requested_posting_policy: "CHILD_ONLY" | "MOTHER_AND_CHILD" | null;
  readonly fiscal_year: number;
  readonly effective_from: string;
  readonly effective_until: string | null;
  readonly rationale: string;
  readonly rough: { readonly currency: string; readonly total_amount: string } | null;
  readonly account_lines: readonly ProjectBudgetIntentLine[];
  readonly intent_hash: string;
}

export interface ProjectBudgetIntentInput {
  readonly schema_version: "eos_project_budget_intent.v1";
  readonly mode: "ROUGH" | "ACCOUNT_DETAILED";
  readonly requested_posting_policy: "CHILD_ONLY" | "MOTHER_AND_CHILD" | null;
  readonly fiscal_year: number;
  readonly effective_from: string;
  readonly effective_until: string | null;
  readonly rationale: string;
  readonly rough: { readonly currency: string; readonly total_amount: string } | null;
  readonly account_lines: readonly {
    readonly line_no: number;
    readonly account_code: string;
    readonly currency: string;
    readonly amount: string;
    readonly partition_intent: "MOTHER_DIRECT" | "UNALLOCATED_POOL" | null;
    readonly effective_from: string;
    readonly effective_until: string | null;
    readonly rationale: string;
  }[];
}

export interface ProjectApplication {
  readonly projectRequestCode: string;
  readonly approvedProjectCode: string | null;
  readonly handoffReadiness: ProjectHandoffReadiness | null;
  readonly state: ProjectApplicationState;
  readonly purposeType: ProjectApplicationPurpose;
  readonly applicantSubjectId: string;
  readonly projectOwnerSubjectId: string;
  readonly projectManagerSubjectId: string;
  readonly currentRevision: number;
  readonly version: number;
  readonly name: string;
  readonly initialMembers: readonly ProjectApplicationMember[];
  readonly referenceSubjectIds: readonly string[];
  readonly parentProjectId: string | null;
  readonly nvtProjectId: string | null;
  readonly companyId: string;
  readonly startDate: string | null;
  readonly endDate: string | null;
  readonly currency: string;
  readonly overview: string;
  readonly attachmentManifest: ProjectApplicationAttachmentManifest | null;
  readonly budgetIntent: ProjectBudgetIntent | null;
  readonly rejectionReceipt: ProjectApplicationRejectionReceipt | null;
  readonly createdAt: string | null;
  readonly updatedAt: string | null;
  readonly submittedAt: string | null;
  readonly decidedAt: string | null;
}

export interface NvtProjectReference {
  readonly nvtProjectId: string;
  readonly nvtProjectCode: string;
  readonly name: string;
}

export interface ProjectCompanyReference {
  readonly companyId: string;
  readonly companyCode: string;
  readonly name: string;
  readonly functionalCurrency: string;
}

export interface ProjectApplicationSubjectReference {
  readonly subjectId: string;
  readonly accountId: string;
  readonly displayName: string;
  readonly departmentCode: string;
  readonly departmentName: string;
}

export interface ProjectApplicationDraftInput {
  readonly purpose_type: ProjectApplicationPurpose;
  readonly name: string;
  readonly project_manager_subject_id: string;
  readonly initial_members: readonly {
    readonly subject_id: string;
    readonly member_role: ProjectApplicationMemberRole;
  }[];
  readonly reference_subject_ids: readonly string[];
  readonly start_date: string | null;
  readonly end_date: string | null;
  readonly currency: string;
  readonly overview: string;
  readonly attachment_manifest: ProjectApplicationAttachmentManifest | null;
  readonly budget_intent?: ProjectBudgetIntentInput;
}

export interface ProjectApplicationApprovalReceipt {
  readonly projectRequestCode: string;
  readonly approvalCaseId: string;
  readonly applicationRevision: number;
  readonly applicationState: "SUBMITTED" | "APPROVED" | "REJECTED";
  readonly approvalState: "PENDING" | "APPROVED" | "REJECTED";
  readonly activeStageOrder: number | null;
  readonly stageCount: number;
  readonly approvalLineSummary?: ProjectApplicationApprovalLineSummary;
}

export interface ProjectApplicationApprovalLineSummary {
  readonly lineRevisionId: string;
  readonly semanticHash: string;
  readonly counts: Readonly<{ approval: number; consent: number; reference: number }>;
  readonly referenceSubjectIds: readonly string[];
  readonly referenceDeliveryCount: number;
}

export interface ProjectApplicationClientPort {
  readonly clientMode: "mock" | "fetch";
  readonly list: (state?: ProjectApplicationState, view?: "BUDGET_DETAIL_REVIEW") => Promise<readonly ProjectApplication[]>;
  readonly listNvtProjects: () => Promise<readonly NvtProjectReference[]>;
  readonly listCompanies: () => Promise<readonly ProjectCompanyReference[]>;
  readonly listSubjects: () => Promise<readonly ProjectApplicationSubjectReference[]>;
  readonly uploadAttachments: (
    projectRequestCode: string,
    files: readonly File[],
  ) => Promise<ProjectApplicationAttachmentManifest>;
  readonly create: (input: ProjectApplicationDraftInput) => Promise<ProjectApplication>;
  readonly revise: (
    projectRequestCode: string,
    expectedVersion: number,
    input: ProjectApplicationDraftInput,
  ) => Promise<ProjectApplication>;
  readonly submit: (
    projectRequestCode: string,
    expectedVersion: number,
  ) => Promise<ProjectApplication>;
  readonly requestApproval: (
    projectRequestCode: string,
    expectedVersion: number,
  ) => Promise<ProjectApplicationApprovalReceipt>;
  readonly admitBudgetDetail: (
    projectRequestCode: string,
    budgetIntent: ProjectBudgetIntentInput,
  ) => Promise<{
    readonly projectRequestCode: string;
    readonly projectCode: string;
    readonly budgetReadiness: "BUDGET_APPROVED";
    readonly spendingAuthority: "AVAILABLE" | "BLOCKED";
    readonly detailAdmissionHash: string;
  }>;
}

export class ProjectApplicationClientError extends Error {
  readonly status: string;
  readonly statusCode: number | null;
  readonly retryable: boolean;

  constructor(
    message: string,
    status = "PROJECT_APPLICATION_REQUEST_FAILED",
    statusCode: number | null = null,
    retryable = false,
  ) {
    super(message);
    this.name = "ProjectApplicationClientError";
    this.status = status;
    this.statusCode = statusCode;
    this.retryable = retryable;
  }
}

export function createProjectApplicationClient({
  mode,
  baseUrl = "",
  fetchImpl,
  applications = [],
  nvtProjects = [],
  companies = [],
  subjects = [],
}: {
  readonly mode: "mock" | "fetch";
  readonly baseUrl?: string;
  readonly fetchImpl?: typeof globalThis.fetch;
  readonly applications?: readonly ProjectApplication[];
  readonly nvtProjects?: readonly NvtProjectReference[];
  readonly companies?: readonly ProjectCompanyReference[];
  readonly subjects?: readonly ProjectApplicationSubjectReference[];
}): ProjectApplicationClientPort {
  if (mode === "mock") {
    let values = applications.map(value => Object.freeze({ ...value }));
    return Object.freeze({
      clientMode: "mock" as const,
      async list(state?: ProjectApplicationState, view?: "BUDGET_DETAIL_REVIEW") {
        if (view === "BUDGET_DETAIL_REVIEW") {
          return values.filter(value => value.handoffReadiness?.budgetReadiness === "BUDGET_DETAIL_REQUIRED");
        }
        return values.filter(value => !state || value.state === state);
      },
      async listNvtProjects() {
        return nvtProjects.map(value => Object.freeze({ ...value }));
      },
      async listCompanies() {
        return companies.map(value => Object.freeze({ ...value }));
      },
      async listSubjects() {
        return subjects.map(value => Object.freeze({ ...value }));
      },
      async uploadAttachments(_code: string, files: readonly File[]) {
        if (!files.length) throw new ProjectApplicationClientError("첨부할 파일을 선택해 주세요.", "PROJECT_ATTACHMENT_EMPTY", 422);
        const items = files.map((file, index) => Object.freeze({
          attachment_id: `00000000-0000-4000-8000-${String(index + 1).padStart(12, "0")}`,
          display_name: file.name,
          media_type: file.type,
          size_bytes: file.size,
          content_sha256: `sha256:${"0".repeat(64)}`,
        }));
        return Object.freeze({
          schema_version: "ae_project_application_attachment_manifest.v1" as const,
          attachment_batch_id: "00000000-0000-4000-8000-000000000099",
          attachment_manifest_hash: `sha256:${"1".repeat(64)}`,
          attachment_count: items.length,
          total_size_bytes: items.reduce((sum, item) => sum + item.size_bytes, 0),
          items: Object.freeze(items),
        });
      },
      async create(input: ProjectApplicationDraftInput) {
        const value = mockApplication(input, values.length + 1);
        values = [value, ...values];
        return value;
      },
      async revise(code: string, expectedVersion: number, input: ProjectApplicationDraftInput) {
        const existing = values.find(value => value.projectRequestCode === code);
        if (!existing || !["DRAFT", "REJECTED"].includes(existing.state) || existing.version !== expectedVersion) {
          throw new ProjectApplicationClientError("수정 가능한 Project 신청이 아닙니다.", "PROJECT_APPLICATION_CONFLICT", 409);
        }
        const value = Object.freeze({
          ...existing,
          ...projectDraftFields(input),
          state: "DRAFT" as const,
          currentRevision: existing.currentRevision + 1,
          version: existing.version + 1,
          approvedProjectCode: null,
          handoffReadiness: null,
          rejectionReceipt: null,
          submittedAt: null,
          decidedAt: null,
        });
        values = values.map(item => item.projectRequestCode === code ? value : item);
        return value;
      },
      async submit(code: string, expectedVersion: number) {
        const existing = values.find(value => value.projectRequestCode === code);
        if (!existing || existing.state !== "DRAFT" || existing.version !== expectedVersion) {
          throw new ProjectApplicationClientError("상신 가능한 Project 신청이 아닙니다.", "PROJECT_APPLICATION_CONFLICT", 409);
        }
        const value = Object.freeze({ ...existing, state: "SUBMITTED" as const, version: existing.version + 1, submittedAt: new Date().toISOString() });
        values = values.map(item => item.projectRequestCode === code ? value : item);
        return value;
      },
      async requestApproval(code: string, expectedVersion: number) {
        const existing = values.find(value => value.projectRequestCode === code);
        if (!existing || existing.state !== "SUBMITTED" || existing.version !== expectedVersion) {
          throw new ProjectApplicationClientError("결재 요청 가능한 Project 신청이 아닙니다.", "PROJECT_APPLICATION_CONFLICT", 409);
        }
        return Object.freeze({
          projectRequestCode: code,
          approvalCaseId: existing.currentRevision === 1
            ? "00000000-0000-4000-8000-000000000001"
            : "00000000-0000-4000-8000-000000000002",
          applicationRevision: existing.currentRevision,
          applicationState: "SUBMITTED" as const,
          approvalState: "PENDING" as const,
          activeStageOrder: 1,
          stageCount: 2,
        });
      },
      async admitBudgetDetail(code: string, budgetIntent: ProjectBudgetIntentInput) {
        const existing = values.find(value => value.projectRequestCode === code);
        if (!existing || existing.handoffReadiness?.budgetReadiness !== "BUDGET_DETAIL_REQUIRED") {
          throw new ProjectApplicationClientError("상세 예산을 입력할 수 있는 Project가 아닙니다.", "PROJECT_BUDGET_DETAIL_CONFLICT", 409);
        }
        const detailAdmissionHash = `sha256:${"2".repeat(64)}`;
        values = values.map(value => value.projectRequestCode === code ? Object.freeze({
          ...value,
          budgetIntent: mockProjectedBudgetIntent(budgetIntent, detailAdmissionHash),
          handoffReadiness: Object.freeze({
            ...value.handoffReadiness!,
            budgetReadiness: "BUDGET_APPROVED" as const,
            budgetBlockReason: null,
            spendingAuthority: "AVAILABLE" as const,
          }),
        }) : value);
        return Object.freeze({ projectRequestCode: code, projectCode: existing.approvedProjectCode!, budgetReadiness: "BUDGET_APPROVED" as const, spendingAuthority: "AVAILABLE" as const, detailAdmissionHash });
      },
    });
  }
  if (typeof fetchImpl !== "function") throw new ProjectApplicationClientError("Fetch is unavailable.", "FETCH_UNAVAILABLE");
  const request = async (method: string, path: string, body?: unknown) => {
    const response = await fetchImpl(`${baseUrl}${path}`, {
      method,
      credentials: "include",
      headers: { Accept: "application/json", ...(body === undefined ? {} : { "Content-Type": "application/json" }) },
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    });
    const payload = await readJson(response);
    if (!response.ok) throw requestError(response, payload);
    return payload;
  };
  const uploadFile = async (path: string, file: File) => {
    requireAttachmentFile(file);
    const form = new FormData();
    form.append("attachment_id", crypto.randomUUID());
    form.append("file", file, file.name);
    const response = await fetchImpl(`${baseUrl}${path}`, {
      method: "POST",
      credentials: "include",
      headers: { Accept: "application/json" },
      body: form,
    });
    const payload = await readJson(response);
    if (!response.ok) throw requestError(response, payload);
    return payload;
  };
  return Object.freeze({
    clientMode: "fetch" as const,
    async list(state?: ProjectApplicationState, view?: "BUDGET_DETAIL_REVIEW") {
      const params = new URLSearchParams({ limit: "100" });
      if (state) params.set("state", state);
      if (view) params.set("view", view);
      const payload = await request("GET", `/api/v1/project-applications?${params.toString()}`);
      if (payload.schema_version !== "ae_project_application_list.v1" || !Array.isArray(payload.items)) throw invalidResponse();
      return payload.items.map(projectApplication);
    },
    async listNvtProjects() {
      const payload = await request("GET", "/api/v1/project-application-references/nvt-projects");
      if (payload.schema_version !== "ae_project_application_nvt_reference_list.v1" || !Array.isArray(payload.items)) throw invalidResponse();
      return payload.items.map(projectNvtReference);
    },
    async listCompanies() {
      const payload = await request("GET", "/api/v1/project-application-references/legal-entities");
      if (payload.schema_version !== "ae_project_application_company_reference_list.v1" || !Array.isArray(payload.items)) throw invalidResponse();
      return payload.items.map(projectCompanyReference);
    },
    async listSubjects() {
      const payload = await request("GET", "/api/v1/project-application-references/subjects");
      if (payload.schema_version !== "ae_project_application_subject_directory.v1" || !Array.isArray(payload.items)) throw invalidResponse();
      return payload.items.map(projectApplicationSubjectReference);
    },
    async uploadAttachments(code: string, files: readonly File[]) {
      if (!files.length) throw new ProjectApplicationClientError("첨부할 파일을 선택해 주세요.", "PROJECT_ATTACHMENT_EMPTY", 422);
      const path = `/api/v1/project-applications/${segment(code)}/attachments/batches`;
      const batch = await request("POST", path, {});
      const batchId = requiredUuid(batch.attachment_batch_id);
      for (const file of files) await uploadFile(`${path}/${encodeURIComponent(batchId)}/items`, file);
      return projectApplicationAttachmentManifest(await request("POST", `${path}/${encodeURIComponent(batchId)}/lock`, {}));
    },
    async create(input: ProjectApplicationDraftInput) {
      return projectApplication(await request("POST", "/api/v1/project-applications", input));
    },
    async revise(code: string, expectedVersion: number, input: ProjectApplicationDraftInput) {
      return projectApplication(await request("PATCH", `/api/v1/project-applications/${segment(code)}`, { ...input, expected_version: expectedVersion }));
    },
    async submit(code: string, expectedVersion: number) {
      return projectApplication(await request("POST", `/api/v1/project-applications/${segment(code)}:submit`, { expected_version: expectedVersion }));
    },
    async requestApproval(code: string, expectedVersion: number) {
      return projectApplicationApprovalReceipt(await request(
        "POST",
        `/api/v1/project-applications/${segment(code)}:request-approval`,
        { expected_version: expectedVersion },
      ));
    },
    async admitBudgetDetail(code: string, budgetIntent: ProjectBudgetIntentInput) {
      const value = await request(
        "POST",
        `/api/v1/project-applications/${segment(code)}:admit-budget-detail`,
        { budget_intent: budgetIntent },
      );
      if (value.schema_version !== "ae_project_initial_budget_detail_admission.v1") throw invalidResponse();
      return Object.freeze({
        projectRequestCode: requiredRequestCode(value.project_request_code),
        projectCode: requiredProjectCode(value.project_code),
        budgetReadiness: requiredEnum(value.budget_readiness, ["BUDGET_APPROVED"] as const),
        spendingAuthority: requiredEnum(value.spending_authority, ["AVAILABLE", "BLOCKED"] as const),
        detailAdmissionHash: requiredHashRef(value.detail_admission_hash),
      });
    },
  });
}

export function projectApplicationApprovalReceipt(value: unknown): ProjectApplicationApprovalReceipt {
  if (!isObject(value) || value.schema_version !== "eos_project_application_approval_receipt.v1") throw invalidResponse();
  const activeStageOrder = value.active_stage_order === null ? null : positiveInteger(value.active_stage_order);
  return Object.freeze({
    projectRequestCode: requiredRequestCode(value.project_request_code),
    approvalCaseId: requiredUuid(value.approval_case_id),
    applicationRevision: positiveInteger(value.application_revision),
    applicationState: requiredEnum(value.application_state, ["SUBMITTED", "APPROVED", "REJECTED"] as const),
    approvalState: requiredEnum(value.approval_state, ["PENDING", "APPROVED", "REJECTED"] as const),
    activeStageOrder,
    stageCount: positiveInteger(value.stage_count),
    approvalLineSummary: projectApplicationApprovalLineSummary(value.approval_line_summary),
  });
}

function projectApplicationApprovalLineSummary(value: unknown): ProjectApplicationApprovalLineSummary | undefined {
  if (value === null || value === undefined) return undefined;
  if (!isObject(value) || value.schema_version !== "ae_project_application_approval_line_summary.v1" || !isObject(value.counts)) throw invalidResponse();
  const counts = Object.freeze({
    approval: nonNegativeInteger(value.counts.approval),
    consent: nonNegativeInteger(value.counts.consent),
    reference: nonNegativeInteger(value.counts.reference),
  });
  const references = Object.freeze(array(value.reference_subject_ids).map(requiredText));
  const deliveryCount = nonNegativeInteger(value.reference_delivery_count);
  if (references.length !== counts.reference || deliveryCount !== references.length || new Set(references).size !== references.length) throw invalidResponse();
  return Object.freeze({
    lineRevisionId: requiredUuid(value.line_revision_id),
    semanticHash: requiredHashRef(value.semantic_hash),
    counts,
    referenceSubjectIds: references,
    referenceDeliveryCount: deliveryCount,
  });
}

export function projectApplication(value: unknown): ProjectApplication {
  if (!isObject(value)) throw invalidResponse();
  return Object.freeze({
    projectRequestCode: requiredRequestCode(value.project_request_code),
    approvedProjectCode: nullableProjectCode(value.approved_project_code),
    handoffReadiness: projectHandoffReadiness(
      value.handoff_readiness,
      value.state,
      value.approved_project_code,
    ),
    state: requiredEnum(value.state, APPLICATION_STATES),
    purposeType: requiredEnum(value.purpose_type, PURPOSE_TYPES),
    applicantSubjectId: requiredText(value.applicant_subject_id),
    projectOwnerSubjectId: requiredText(value.project_owner_subject_id),
    projectManagerSubjectId: requiredText(value.project_manager_subject_id),
    currentRevision: positiveInteger(value.current_revision),
    version: positiveInteger(value.version),
    name: requiredText(value.name),
    initialMembers: array(value.initial_members).map(projectMember),
    referenceSubjectIds: Object.freeze(array(value.reference_subject_ids).map(requiredText)),
    parentProjectId: nullableUuid(value.parent_project_id),
    nvtProjectId: nullableUuid(value.nvt_project_id),
    companyId: requiredUuid(value.company_id),
    startDate: nullableDate(value.start_date),
    endDate: nullableDate(value.end_date),
    currency: requiredCurrency(value.currency),
    overview: optionalText(value.overview),
    attachmentManifest: value.attachment_manifest === null || value.attachment_manifest === undefined
      ? null
      : projectApplicationAttachmentManifest(value.attachment_manifest),
    budgetIntent: value.budget_intent === null || value.budget_intent === undefined
      ? null
      : projectBudgetIntent(value.budget_intent),
    rejectionReceipt: projectApplicationRejectionReceipt(value.rejection_receipt, value.state, value.decided_at),
    createdAt: nullableText(value.created_at),
    updatedAt: nullableText(value.updated_at),
    submittedAt: nullableText(value.submitted_at),
    decidedAt: nullableText(value.decided_at),
  });
}

export function projectNvtReference(value: unknown): NvtProjectReference {
  if (!isObject(value)) throw invalidResponse();
  return Object.freeze({
    nvtProjectId: requiredUuid(value.nvt_project_id),
    nvtProjectCode: requiredText(value.nvt_project_code),
    name: requiredText(value.name),
  });
}

export function projectCompanyReference(value: unknown): ProjectCompanyReference {
  if (!isObject(value)) throw invalidResponse();
  return Object.freeze({
    companyId: requiredUuid(value.company_id),
    companyCode: requiredText(value.company_code),
    name: requiredText(value.name),
    functionalCurrency: requiredCurrency(value.functional_currency),
  });
}

export function projectApplicationSubjectReference(value: unknown): ProjectApplicationSubjectReference {
  if (!isObject(value)) throw invalidResponse();
  return Object.freeze({
    subjectId: requiredText(value.subject_id),
    accountId: requiredText(value.account_id),
    displayName: requiredText(value.display_name),
    departmentCode: requiredText(value.department_code),
    departmentName: requiredText(value.department_name),
  });
}

const APPLICATION_STATES = ["DRAFT", "SUBMITTED", "APPROVED", "REJECTED"] as const;
const PURPOSE_TYPES = ["D", "M", "S", "O", "I", "G"] as const;
const MEMBER_ROLES = ["OWNER", "MANAGER", "MEMBER", "VIEWER"] as const;

function projectMember(value: unknown): ProjectApplicationMember {
  if (!isObject(value)) throw invalidResponse();
  return Object.freeze({ subjectId: requiredText(value.subject_id), memberRole: requiredEnum(value.member_role, MEMBER_ROLES) });
}

function projectHandoffReadiness(
  value: unknown,
  applicationState: unknown,
  approvedProjectCode: unknown,
): ProjectHandoffReadiness | null {
  if (applicationState !== "APPROVED") {
    if (value !== null && value !== undefined) throw invalidResponse();
    return null;
  }
  if (!isObject(value) || value.schema_version !== "ae_project_handoff_readiness.v1") throw invalidResponse();
  const projectCode = requiredProjectCode(value.project_code);
  if (projectCode !== requiredProjectCode(approvedProjectCode)) throw invalidResponse();
  const projectStatus = requiredEnum(value.project_status, ["ACTIVE", "INACTIVE", "CLOSING", "CLOSED"] as const);
  const authorizationSyncState = requiredEnum(value.authorization_sync_state, ["PENDING", "IN_SYNC", "FAILED"] as const);
  const agentSyncState = requiredEnum(value.agent_sync_state, ["PENDING", "IN_SYNC", "FAILED"] as const);
  const budgetReadiness = requiredEnum(value.budget_readiness ?? "LEGACY_NOT_DECLARED", ["LEGACY_NOT_DECLARED", "BUDGET_DETAIL_REQUIRED", "INITIAL_FINALIZATION_PENDING", "BUDGET_APPROVED", "BUDGET_AMENDMENT_PENDING", "BUDGET_BLOCKED"] as const);
  const spendingAuthority = requiredEnum(value.spending_authority ?? "BLOCKED", ["AVAILABLE", "BLOCKED"] as const);
  if (budgetReadiness !== "BUDGET_APPROVED" && spendingAuthority !== "BLOCKED") throw invalidResponse();
  const downstreamReady = requiredBoolean(value.downstream_ready);
  const expectedReady = projectStatus === "ACTIVE" && authorizationSyncState === "IN_SYNC" && agentSyncState === "IN_SYNC";
  if (downstreamReady !== expectedReady) throw invalidResponse();
  return Object.freeze({
    projectCode,
    projectStatus,
    projectVersion: positiveInteger(value.project_version),
    authorizationSyncState,
    agentSyncState,
    budgetReadiness,
    budgetBlockReason: nullableText(value.budget_block_reason),
    spendingAuthority,
    downstreamReady,
  });
}

function projectBudgetIntent(value: unknown): ProjectBudgetIntent {
  if (!isObject(value) || value.schema_version !== "ae_project_budget_intent.v1") throw invalidResponse();
  const mode = requiredEnum(value.mode, ["ROUGH", "ACCOUNT_DETAILED"] as const);
  const rough = value.rough === null ? null : (() => {
    if (!isObject(value.rough)) throw invalidResponse();
    return Object.freeze({ currency: requiredCurrency(value.rough.currency), total_amount: requiredDecimal(value.rough.total_amount) });
  })();
  const accountLines = array(value.account_lines).map((item, index) => {
    if (!isObject(item)) throw invalidResponse();
    const partition = item.partition_intent === null ? null : requiredEnum(item.partition_intent, ["MOTHER_DIRECT", "UNALLOCATED_POOL"] as const);
    const line = Object.freeze({
      line_no: positiveInteger(item.line_no),
      account_code: requiredText(item.account_code),
      currency: requiredCurrency(item.currency),
      amount: requiredDecimal(item.amount),
      partition_intent: partition,
      effective_from: requiredDate(item.effective_from),
      effective_until: nullableDate(item.effective_until),
      rationale: requiredText(item.rationale),
    });
    if (line.line_no !== index + 1) throw invalidResponse();
    return line;
  });
  if ((mode === "ROUGH") !== (rough !== null) || (mode === "ROUGH" && accountLines.length) || (mode === "ACCOUNT_DETAILED" && !accountLines.length)) throw invalidResponse();
  return Object.freeze({
    schema_version: "ae_project_budget_intent.v1" as const,
    mode,
    context_kind: requiredEnum(value.context_kind, ["ANNUAL_MOTHER", "CHILD_PROJECT"] as const),
    requested_posting_policy: value.requested_posting_policy === null ? null : requiredEnum(value.requested_posting_policy, ["CHILD_ONLY", "MOTHER_AND_CHILD"] as const),
    fiscal_year: positiveInteger(value.fiscal_year),
    effective_from: requiredDate(value.effective_from),
    effective_until: nullableDate(value.effective_until),
    rationale: requiredText(value.rationale),
    rough,
    account_lines: Object.freeze(accountLines),
    intent_hash: requiredHashRef(value.intent_hash),
  });
}

function mockApplication(input: ProjectApplicationDraftInput, sequence: number): ProjectApplication {
  return Object.freeze({
    projectRequestCode: `MOCKR26${String(sequence).padStart(4, "0")}`,
    approvedProjectCode: null,
    handoffReadiness: null,
    state: "DRAFT",
    applicantSubjectId: "mock-user",
    currentRevision: 1,
    version: 1,
    createdAt: new Date().toISOString(),
    updatedAt: new Date().toISOString(),
    submittedAt: null,
    decidedAt: null,
    ...projectDraftFields(input),
  });
}

function projectDraftFields(input: ProjectApplicationDraftInput) {
  return {
    purposeType: input.purpose_type,
    name: input.name,
    projectOwnerSubjectId: "mock-user",
    projectManagerSubjectId: input.project_manager_subject_id,
    initialMembers: Object.freeze(input.initial_members.map(value => Object.freeze({ subjectId: value.subject_id, memberRole: value.member_role }))),
    referenceSubjectIds: Object.freeze([...input.reference_subject_ids]),
    parentProjectId: null,
    nvtProjectId: "00000000-0000-4000-8000-000000000001",
    companyId: "00000000-0000-4000-8000-000000000002",
    startDate: input.start_date,
    endDate: input.end_date,
    currency: input.currency,
    overview: input.overview,
    attachmentManifest: input.attachment_manifest,
    budgetIntent: input.budget_intent ? mockProjectedBudgetIntent(input.budget_intent, `sha256:${"1".repeat(64)}`) : null,
    rejectionReceipt: null,
  };
}

function mockProjectedBudgetIntent(input: ProjectBudgetIntentInput, intentHash: string): ProjectBudgetIntent {
  return Object.freeze({
    ...input,
    schema_version: "ae_project_budget_intent.v1" as const,
    context_kind: "CHILD_PROJECT" as const,
    account_lines: Object.freeze(input.account_lines.map(item => Object.freeze({ ...item }))),
    rough: input.rough ? Object.freeze({ ...input.rough }) : null,
    intent_hash: intentHash,
  });
}

function projectApplicationAttachmentManifest(value: unknown): ProjectApplicationAttachmentManifest {
  if (!isObject(value) || value.schema_version !== "ae_project_application_attachment_manifest.v1" || !hasExactKeys(value, ["schema_version", "attachment_batch_id", "attachment_manifest_hash", "attachment_count", "total_size_bytes", "items"])) throw invalidResponse();
  const items = array(value.items).map(item => {
    if (!isObject(item) || !hasExactKeys(item, ["attachment_id", "display_name", "media_type", "size_bytes", "content_sha256"])) throw invalidResponse();
    return Object.freeze({
      attachment_id: requiredUuid(item.attachment_id),
      display_name: requiredText(item.display_name),
      media_type: requiredText(item.media_type),
      size_bytes: nonNegativeInteger(item.size_bytes),
      content_sha256: requiredSha256Digest(item.content_sha256),
    });
  });
  const count = nonNegativeInteger(value.attachment_count);
  const total = nonNegativeInteger(value.total_size_bytes);
  if (count !== items.length || total !== items.reduce((sum, item) => sum + item.size_bytes, 0)) throw invalidResponse();
  return Object.freeze({
    schema_version: "ae_project_application_attachment_manifest.v1" as const,
    attachment_batch_id: requiredUuid(value.attachment_batch_id),
    attachment_manifest_hash: requiredHashRef(value.attachment_manifest_hash),
    attachment_count: count,
    total_size_bytes: total,
    items: Object.freeze(items),
  });
}

function projectApplicationRejectionReceipt(
  value: unknown,
  state: unknown,
  decidedAt: unknown,
): ProjectApplicationRejectionReceipt | null {
  if (state !== "REJECTED") {
    if (value !== null && value !== undefined) throw invalidResponse();
    return null;
  }
  if (!isObject(value) || requiredText(value.rejected_at) !== requiredText(decidedAt)) throw invalidResponse();
  return Object.freeze({
    rejectedAt: requiredText(value.rejected_at),
    rejectionReason: requiredText(value.rejection_reason),
    stageOrder: positiveInteger(value.stage_order),
  });
}

function requireAttachmentFile(file: File) {
  const allowed = new Set(["application/pdf", "image/jpeg", "image/png", "image/webp", "application/zip", "application/x-zip-compressed", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "application/vnd.openxmlformats-officedocument.presentationml.presentation", "application/x-hwp", "application/vnd.hancom.hwp"]);
  if (!file.name.trim() || file.name.includes("/") || file.name.includes("\\") || !allowed.has(file.type) || file.size < 1 || file.size > 25 * 1024 * 1024) {
    throw new ProjectApplicationClientError("첨부 파일 형식 또는 크기가 올바르지 않습니다.", "PROJECT_ATTACHMENT_INVALID", 422);
  }
}

function requestError(response: Response, payload: Record<string, unknown>) {
  return new ProjectApplicationClientError(
    typeof payload.detail === "string" ? payload.detail : "Project 신청 요청을 처리하지 못했습니다.",
    safeCode(payload.error_code),
    response.status,
    Boolean(payload.retryable || response.status >= 500),
  );
}

function invalidResponse() {
  return new ProjectApplicationClientError("Project 신청 응답이 올바르지 않습니다.", "PROJECT_APPLICATION_RESPONSE_INVALID");
}

function requiredText(value: unknown) {
  if (typeof value !== "string" || !value.trim()) throw invalidResponse();
  return value.trim();
}

function nullableText(value: unknown) {
  return value === null || value === undefined ? null : requiredText(value);
}

function requiredUuid(value: unknown) {
  const result = requiredText(value);
  if (!/^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(result)) throw invalidResponse();
  return result;
}

function nullableUuid(value: unknown) {
  return value === null || value === undefined ? null : requiredUuid(value);
}

function requiredRequestCode(value: unknown) {
  const result = requiredText(value).toUpperCase();
  if (!/^[A-Z0-9]{4}R\d{6}$/.test(result)) throw invalidResponse();
  return result;
}

function requiredProjectCode(value: unknown) {
  const result = requiredText(value).toUpperCase();
  if (!/^[A-Z0-9]{4}[DMSOIG]\d{6}$/.test(result)) throw invalidResponse();
  return result;
}

function requiredBoolean(value: unknown) {
  if (typeof value !== "boolean") throw invalidResponse();
  return value;
}

function nullableProjectCode(value: unknown) {
  if (value === null || value === undefined) return null;
  const result = requiredText(value).toUpperCase();
  if (!/^[A-Z0-9]{4}[DMSOIG]\d{6}$/.test(result)) throw invalidResponse();
  return result;
}

function requiredCurrency(value: unknown) {
  const result = requiredText(value).toUpperCase();
  if (!/^[A-Z]{3}$/.test(result)) throw invalidResponse();
  return result;
}

function nullableDate(value: unknown) {
  if (value === null || value === undefined) return null;
  const result = requiredText(value);
  if (!/^\d{4}-\d{2}-\d{2}$/.test(result)) throw invalidResponse();
  return result;
}

function requiredDate(value: unknown) {
  const result = nullableDate(value);
  if (result === null) throw invalidResponse();
  return result;
}

function requiredDecimal(value: unknown) {
  const result = requiredText(value);
  if (!/^(?:0|[1-9]\d{0,15})(?:\.\d{1,4})?$/.test(result)) throw invalidResponse();
  return result;
}

function positiveInteger(value: unknown) {
  if (!Number.isInteger(value) || Number(value) < 1) throw invalidResponse();
  return Number(value);
}

function nonNegativeInteger(value: unknown) {
  if (!Number.isInteger(value) || Number(value) < 0) throw invalidResponse();
  return Number(value);
}

function requiredHashRef(value: unknown) {
  const result = requiredText(value);
  if (!/^sha256:[0-9a-f]{64}$/.test(result)) throw invalidResponse();
  return result;
}

function requiredSha256Digest(value: unknown) {
  const result = requiredText(value);
  if (!/^[0-9a-f]{64}$/.test(result)) throw invalidResponse();
  return result;
}

function optionalText(value: unknown) {
  return value === null || value === undefined ? "" : String(value).trim();
}

function requiredEnum<const T extends readonly string[]>(value: unknown, allowed: T): T[number] {
  const result = requiredText(value).toUpperCase();
  if (!allowed.includes(result)) throw invalidResponse();
  return result as T[number];
}

function array(value: unknown): readonly unknown[] {
  if (!Array.isArray(value)) throw invalidResponse();
  return value;
}

function isObject(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === "object" && !Array.isArray(value);
}

function hasExactKeys(value: Record<string, unknown>, expected: readonly string[]) {
  const actual = Object.keys(value).sort();
  return actual.length === expected.length && actual.every((key, index) => key === [...expected].sort()[index]);
}

function safeCode(value: unknown) {
  const result = typeof value === "string" ? value.trim().toUpperCase() : "";
  return /^[A-Z][A-Z0-9_.-]{0,95}$/.test(result) ? result : "PROJECT_APPLICATION_REQUEST_FAILED";
}

function segment(value: string) {
  return encodeURIComponent(value.trim().toUpperCase());
}

async function readJson(response: Response): Promise<Record<string, unknown>> {
  try {
    const value: unknown = await response.json();
    return isObject(value) ? value : {};
  } catch {
    return {};
  }
}
