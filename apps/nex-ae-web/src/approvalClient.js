export const WC_APPROVAL_INBOX_SCHEMA_VERSION = "wc_approval_inbox.v1";
export const WC_APPROVAL_GATE_DETAIL_SCHEMA_VERSION =
  "wc_approval_gate_detail.v1";
export const WC_APPROVAL_DECISION_REQUEST_SCHEMA_VERSION =
  "wc_approval_decision_request.v1";
export const WC_APPROVAL_CLAIM_REQUEST_SCHEMA_VERSION =
  "wc_approval_claim_request.v1";
export const HUMAN_GATE_VIEW_SCHEMA_VERSION = "human_gate_view.p8.v1";
export const AE_USER_APPROVAL_PROJECTION_SCHEMA_VERSION =
  "ae_user_approval_projection.v1";

export const APPROVAL_DOMAINS = [
  "NSL_WRITE",
  "AGENT_FORMAL",
  "BUSINESS_FORMAL"
];

const GATE_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const DECISIONS = new Set(["APPROVE", "REJECT"]);
const SOURCE_STATUSES = new Set(["AVAILABLE", "OPEN"]);
const HASH_REF = /^sha256:[0-9a-f]{64}$/;
const AMOUNT = /^-?(0|[1-9][0-9]*)(\.[0-9]{1,4})?$/;
const CURRENCY = /^[A-Z]{3}$/;
const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;
const TIMEZONE_SUFFIX = /(?:Z|[+-]\d{2}:\d{2})$/i;
const SENSITIVE_KEY_PARTS = [
  "access_token",
  "api_key",
  "authorization_header",
  "credential",
  "database_url",
  "password",
  "protected_request",
  "raw_payload",
  "raw_authorization",
  "raw_prompt",
  "resume_target_ref",
  "semantic_hash",
  "service_token",
  "source_ref",
  "storage_path"
];

export class ApprovalClientError extends Error {
  constructor(
    message,
    { status = "APPROVAL_CLIENT_ERROR", httpStatus = 0, retryable = false } = {}
  ) {
    super(message);
    this.name = "ApprovalClientError";
    this.status = status;
    this.httpStatus = httpStatus;
    this.retryable = retryable;
  }
}

export function approvalInboxRoute(limit = 50) {
  const admitted = boundedLimit(limit);
  return `/api/v1/approval-gates?limit=${admitted}`;
}

export function approvalGateRoute(gateId) {
  return `/api/v1/approval-gates/${encodeURIComponent(requiredGateId(gateId))}`;
}

export function approvalDecisionRoute(gateId) {
  return `${approvalGateRoute(gateId)}/decisions`;
}

export function approvalClaimRoute(gateId) {
  return `${approvalGateRoute(gateId)}/claim`;
}

export function approvalProjectionRoute(gateId) {
  return `${approvalGateRoute(gateId)}/user-projection`;
}

export function approvalAccountCorrectionRoute(gateId) {
  return `${approvalGateRoute(gateId)}/account-corrections`;
}

export function buildApprovalDecisionRequest({
  decision,
  decisionComment = null,
  correlationId = null,
  causationId = null
} = {}) {
  if (!DECISIONS.has(decision)) {
    throw new ApprovalClientError("Approval decision action is invalid.", {
      status: "APPROVAL_DECISION_INVALID"
    });
  }
  const comment = optionalText(decisionComment);
  if (comment != null && comment.length > 2000) {
    throw new ApprovalClientError("Approval decision comment is too long.", {
      status: "APPROVAL_DECISION_COMMENT_INVALID"
    });
  }
  return {
    schema_version: WC_APPROVAL_DECISION_REQUEST_SCHEMA_VERSION,
    decision,
    decision_comment: comment,
    correlation_id: optionalText(correlationId),
    causation_id: optionalText(causationId)
  };
}

export function createFetchApprovalClient({ baseUrl = "", fetchImpl } = {}) {
  const request = requiredFetch(fetchImpl);
  const normalizedBaseUrl = normalizeBaseUrl(baseUrl);
  return {
    clientMode: "fetch",
    resolveResourceRoute(route) {
      return `${normalizedBaseUrl}${requiredResourceRoute(route)}`;
    },
    async listApprovalGates({ limit = 50 } = {}) {
      const route = approvalInboxRoute(limit);
      const payload = await fetchJson(request, `${normalizedBaseUrl}${route}`);
      return normalizeApprovalInbox(payload, { clientMode: "fetch", route });
    },
    async getApprovalGate(gateId) {
      const route = approvalGateRoute(gateId);
      const payload = await fetchJson(request, `${normalizedBaseUrl}${route}`);
      return normalizeApprovalGateDetail(payload, { clientMode: "fetch", route });
    },
    async getApprovalProjection(gateId) {
      const route = approvalProjectionRoute(gateId);
      const payload = await fetchJson(request, `${normalizedBaseUrl}${route}`);
      return normalizeUserApprovalProjection(payload, {
        clientMode: "fetch",
        route
      });
    },
    async submitApprovalDecision(gateId, requestPayload) {
      const route = approvalDecisionRoute(gateId);
      const payload = await fetchJson(request, `${normalizedBaseUrl}${route}`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        credentials: "same-origin",
        body: JSON.stringify(normalizeDecisionRequest(requestPayload))
      });
      return normalizeApprovalDecision(payload, { clientMode: "fetch", route });
    },
    async claimApprovalGate(gateId, clientCommandId) {
      const route = approvalClaimRoute(gateId);
      const payload = await fetchJson(request, `${normalizedBaseUrl}${route}`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        credentials: "same-origin",
        body: JSON.stringify({
          schema_version: WC_APPROVAL_CLAIM_REQUEST_SCHEMA_VERSION,
          client_command_id: requiredGateId(clientCommandId)
        })
      });
      return normalizeApprovalClaim(payload);
    },
    async correctAccountingAccounts(gateId, requestPayload) {
      const route = approvalAccountCorrectionRoute(gateId);
      const payload = await fetchJson(request, `${normalizedBaseUrl}${route}`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        credentials: "same-origin",
        body: JSON.stringify(normalizeAccountCorrectionRequest(requestPayload))
      });
      return normalizeAccountCorrectionResult(payload);
    }
  };
}

export function createMockApprovalClient({
  inbox = buildDefaultMockApprovalInbox(),
  deniedGateIds = ["42000000-0000-4000-8000-000000000002"],
  now = () => new Date(),
  decisionDelayMs = 0
} = {}) {
  const initial = normalizeApprovalInbox(inbox, {
    clientMode: "mock",
    route: approvalInboxRoute(inbox.limit || 50)
  });
  const records = new Map(initial.gates.map(gate => [gate.gate_id, structuredClone(gate)]));
  const decisions = new Map();
  const denied = new Set(deniedGateIds);
  let decisionCallCount = 0;

  return {
    clientMode: "mock",
    resolveResourceRoute(route) {
      return requiredResourceRoute(route);
    },
    async listApprovalGates({ limit = 50 } = {}) {
      const admitted = boundedLimit(limit);
      const gates = [...records.values()]
        .filter(gate => gate.state === "PENDING")
        .slice(0, admitted)
        .map(gate => structuredClone(gate));
      return normalizeApprovalInbox(
        {
          ...initial,
          gates,
          returned_count: gates.length,
          limit: admitted
        },
        { clientMode: "mock", route: approvalInboxRoute(admitted) }
      );
    },
    async getApprovalGate(gateId) {
      const admittedId = requiredGateId(gateId);
      const gate = records.get(admittedId);
      if (!gate) {
        throw new ApprovalClientError("Approval gate was not found.", {
          status: "APPROVAL_GATE_NOT_FOUND",
          httpStatus: 404
        });
      }
      return normalizeApprovalGateDetail(
        {
          schema_version: WC_APPROVAL_GATE_DETAIL_SCHEMA_VERSION,
          gate: structuredClone(gate),
          created_at: "2026-10-22T08:00:00Z",
          version: 1,
          decision_options: gate.participation_type === "REFERENCE"
            ? []
            : ["APPROVE", "REJECT"]
        },
        { clientMode: "mock", route: approvalGateRoute(admittedId) }
      );
    },
    async getApprovalProjection(gateId) {
      const admittedId = requiredGateId(gateId);
      const detail = await this.getApprovalGate(admittedId);
      return normalizeUserApprovalProjection(
        buildOpenUserApprovalProjection(initial.tenant_id, detail),
        {
          clientMode: "mock",
          route: approvalProjectionRoute(admittedId)
        }
      );
    },
    async submitApprovalDecision(gateId, requestPayload) {
      decisionCallCount += 1;
      const admittedId = requiredGateId(gateId);
      const request = normalizeDecisionRequest(requestPayload);
      const gate = records.get(admittedId);
      if (!gate) {
        throw new ApprovalClientError("Approval gate was not found.", {
          status: "APPROVAL_GATE_NOT_FOUND",
          httpStatus: 404
        });
      }
      if (decisionDelayMs > 0) {
        await new Promise(resolve => setTimeout(resolve, decisionDelayMs));
      }
      if (denied.has(admittedId)) {
        throw new ApprovalClientError("Current approval authority was denied.", {
          status: "APPROVAL_DECISION_UNAUTHORIZED",
          httpStatus: 403
        });
      }
      if (isApprovalGateExpired(gate, now())) {
        throw new ApprovalClientError("Approval gate has expired.", {
          status: "APPROVAL_EXPIRED",
          httpStatus: 409
        });
      }
      const existing = decisions.get(admittedId);
      if (existing) {
        if (existing.decision !== request.decision) {
          throw new ApprovalClientError("Approval decision conflicts with terminal state.", {
            status: "APPROVAL_DECISION_CONFLICT",
            httpStatus: 409
          });
        }
        return structuredClone(existing);
      }
      const decision = normalizeApprovalDecision(
        {
          schema_version: "wc_approval_decision.v1",
          tenant_id: initial.tenant_id,
          decision_id: mockDecisionId(admittedId),
          approval_work_item_id: admittedId,
          decision: request.decision,
          decided_by: initial.subject_ref.id,
          decision_comment: request.decision_comment,
          decision_version: 1,
          authorized_by_oa: true,
          oa_decision_ref: `oa-decision-${admittedId.slice(0, 8)}`,
          authorization_revision_hash: `sha256:${"a".repeat(64)}`,
          authorization_checked_at: "2026-10-22T09:00:00Z",
          decided_at: "2026-10-22T09:00:00Z"
        },
        { clientMode: "mock", route: approvalDecisionRoute(admittedId) }
      );
      decisions.set(admittedId, decision);
      const terminalState =
        request.decision === "APPROVE" ? "APPROVED" : "REJECTED";
      records.set(admittedId, {
        ...gate,
        state: terminalState,
        ...(gate.formal_approval
          ? {
              formal_approval: {
                ...gate.formal_approval,
                terminal_state: terminalState
              }
            }
          : {})
      });
      return structuredClone(decision);
    },
    async claimApprovalGate(gateId, clientCommandId) {
      const admittedId = requiredGateId(gateId);
      requiredGateId(clientCommandId);
      const gate = records.get(admittedId);
      if (!gate) {
        throw new ApprovalClientError("Approval gate was not found.", {
          status: "APPROVAL_GATE_NOT_FOUND",
          httpStatus: 404
        });
      }
      gate.assignment = {
        ...gate.assignment,
        claim_state: "CLAIMED",
        claimed_by: "mock-current-user",
        claimed_at: now().toISOString()
      };
      return {
        approval_work_item_id: admittedId,
        claimed_by: "mock-current-user",
        claimed_at: gate.assignment.claimed_at
      };
    },
    async correctAccountingAccounts(gateId, requestPayload) {
      const admittedId = requiredGateId(gateId);
      const request = normalizeAccountCorrectionRequest(requestPayload);
      const decision = await this.submitApprovalDecision(
        admittedId,
        buildApprovalDecisionRequest({
          decision: "REJECT",
          decisionComment: request.decision_comment,
          correlationId: request.correlation_id,
          causationId: request.causation_id
        })
      );
      return normalizeAccountCorrectionResult({
        schema_version: "ae_accounting_account_correction_result.v1",
        approval_decision: decision,
        candidate_ref: {
          type: "eos.voucher_candidate",
          id: "43000000-0000-4000-8000-000000000001",
          state: "DRAFT",
          version: 2
        },
        revision_ref: {
          type: "eos.voucher_candidate_revision",
          id: "43000000-0000-4000-8000-000000000002",
          revision_no: 2,
          hash: `sha256:${"b".repeat(64)}`
        },
        next_action: "REQUESTER_RESUBMISSION_REQUIRED"
      });
    },
    getDecisionCallCount() {
      return decisionCallCount;
    }
  };
}

export function normalizeApprovalInbox(payload, { clientMode, route } = {}) {
  if (
    !isObject(payload) ||
    payload.schema_version !== WC_APPROVAL_INBOX_SCHEMA_VERSION ||
    !Array.isArray(payload.gates) ||
    payload.returned_count !== payload.gates.length
  ) {
    throw new ApprovalClientError("Approval inbox response is invalid.", {
      status: "APPROVAL_INBOX_INVALID"
    });
  }
  assertApprovalPayloadSafe(payload);
  const gates = payload.gates.map(normalizeHumanGate);
  return {
    schema_version: payload.schema_version,
    tenant_id: requiredText(payload.tenant_id, "tenant_id"),
    subject_ref: normalizeSubjectRef(payload.subject_ref),
    gates,
    returned_count: gates.length,
    limit: boundedLimit(payload.limit),
    scan_truncated: Boolean(payload.scan_truncated),
    client_mode: clientMode || "unknown",
    route: route || approvalInboxRoute(payload.limit)
  };
}

export function normalizeApprovalGateDetail(payload, { clientMode, route } = {}) {
  const reference = isObject(payload?.gate)
    && payload.gate.participation_type === "REFERENCE";
  if (
    !isObject(payload) ||
    payload.schema_version !== WC_APPROVAL_GATE_DETAIL_SCHEMA_VERSION ||
    !Array.isArray(payload.decision_options) ||
    payload.decision_options.join(",") !== (reference ? "" : "APPROVE,REJECT")
  ) {
    throw new ApprovalClientError("Approval gate detail is invalid.", {
      status: "APPROVAL_GATE_DETAIL_INVALID"
    });
  }
  assertApprovalPayloadSafe(payload);
  const gate = normalizeHumanGate(payload.gate);
  return {
    schema_version: payload.schema_version,
    gate,
    created_at: requiredText(payload.created_at, "created_at"),
    version: positiveInteger(payload.version, "version"),
    decision_options: reference ? [] : ["APPROVE", "REJECT"],
    client_mode: clientMode || "unknown",
    route: route || approvalGateRoute(gate.gate_id)
  };
}

export function normalizeApprovalDecision(payload, { clientMode, route } = {}) {
  if (
    !isObject(payload) ||
    payload.schema_version !== "wc_approval_decision.v1" ||
    !DECISIONS.has(payload.decision) ||
    payload.authorized_by_oa !== true
  ) {
    throw new ApprovalClientError("Approval decision response is invalid.", {
      status: "APPROVAL_DECISION_RESPONSE_INVALID"
    });
  }
  assertApprovalPayloadSafe(payload);
  return {
    schema_version: payload.schema_version,
    tenant_id: requiredText(payload.tenant_id, "tenant_id"),
    decision_id: requiredGateId(payload.decision_id),
    approval_work_item_id: requiredGateId(payload.approval_work_item_id),
    decision: payload.decision,
    decided_by: requiredText(payload.decided_by, "decided_by"),
    decision_comment: optionalText(payload.decision_comment),
    decision_version: positiveInteger(payload.decision_version, "decision_version"),
    authorized_by_oa: true,
    decided_at: requiredText(payload.decided_at, "decided_at"),
    client_mode: clientMode || "unknown",
    route: route || approvalDecisionRoute(payload.approval_work_item_id)
  };
}

function normalizeAccountCorrectionRequest(payload) {
  if (
    !isObject(payload) ||
    payload.schema_version !== "ae_accounting_account_correction.v1" ||
    !Array.isArray(payload.account_replacements) ||
    payload.account_replacements.length < 1
  ) {
    throw new ApprovalClientError("Accounting account correction is invalid.", {
      status: "ACCOUNTING_ACCOUNT_CORRECTION_INVALID"
    });
  }
  const reason = requiredText(payload.decision_comment, "decision_comment");
  if (reason.length > 2000) {
    throw new ApprovalClientError("Accounting rejection reason is too long.", {
      status: "ACCOUNTING_ACCOUNT_CORRECTION_INVALID"
    });
  }
  const seen = new Set();
  const replacements = payload.account_replacements.map(item => {
    if (
      !isObject(item) ||
      !Number.isInteger(item.line_no) ||
      item.line_no < 1 ||
      seen.has(item.line_no) ||
      !/^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$/.test(item.account_code)
    ) {
      throw new ApprovalClientError("Account replacement is invalid.", {
        status: "ACCOUNTING_ACCOUNT_CORRECTION_INVALID"
      });
    }
    seen.add(item.line_no);
    return { line_no: item.line_no, account_code: item.account_code };
  });
  return {
    schema_version: "ae_accounting_account_correction.v1",
    decision_comment: reason,
    account_replacements: replacements,
    correlation_id: optionalText(payload.correlation_id),
    causation_id: optionalText(payload.causation_id)
  };
}

function normalizeAccountCorrectionResult(payload) {
  if (
    !isObject(payload) ||
    payload.schema_version !== "ae_accounting_account_correction_result.v1" ||
    payload.next_action !== "REQUESTER_RESUBMISSION_REQUIRED" ||
    !isObject(payload.approval_decision) ||
    payload.approval_decision.decision !== "REJECT" ||
    !isObject(payload.candidate_ref) ||
    payload.candidate_ref.type !== "eos.voucher_candidate" ||
    payload.candidate_ref.state !== "DRAFT" ||
    !isObject(payload.revision_ref) ||
    payload.revision_ref.type !== "eos.voucher_candidate_revision" ||
    !HASH_REF.test(payload.revision_ref.hash)
  ) {
    throw new ApprovalClientError("Accounting account correction response is invalid.", {
      status: "ACCOUNTING_ACCOUNT_CORRECTION_RESPONSE_INVALID"
    });
  }
  assertApprovalPayloadSafe(payload);
  return structuredClone(payload);
}

export function normalizeUserApprovalProjection(
  payload,
  { clientMode, route } = {}
) {
  if (
    !isObject(payload) ||
    payload.schema_version !== AE_USER_APPROVAL_PROJECTION_SCHEMA_VERSION ||
    !APPROVAL_DOMAINS.includes(payload.approval_domain) ||
    !["PENDING", "APPROVED", "REJECTED", "EXPIRED", "CANCELLED"].includes(
      payload.state
    )
  ) {
    throw new ApprovalClientError("Approval user projection is invalid.", {
      status: "APPROVAL_PROJECTION_INVALID"
    });
  }
  assertApprovalPayloadSafe(payload);
  const gateId = requiredGateId(payload.gate_id);
  const requester = normalizeProjectionTextField(payload.requester, "display_name");
  const requestedAt = normalizeProjectionTextField(payload.requested_at, "value", {
    required: true
  });
  requestedAt.value = requiredDateTime(requestedAt.value);
  const project = normalizeProjectProjection(payload.project);
  const amount = normalizeAmountProjection(payload.amount);
  const businessDate = normalizeProjectionTextField(payload.business_date, "value");
  if (businessDate.status === "AVAILABLE") {
    businessDate.value = requiredDate(businessDate.value);
  }
  const accounts = normalizeProjectionCollection(payload.accounts, item => ({
    code: requiredText(item?.code, "account code"),
    display_name: optionalText(item?.display_name)
  }));
  const risk = normalizeRiskProjection(payload.risk);
  const accountingDocument = normalizeAccountingDocumentProjection(
    payload.accounting_document
  );
  const projectApplication = normalizeProjectApplicationReviewProjection(
    payload.project_application
  );
  const lineItems = normalizeProjectionCollection(payload.line_items, item => {
    if (!Number.isInteger(item?.line_no) || item.line_no < 1) {
      throw projectionInvalid();
    }
    return {
      line_no: item.line_no,
      description: optionalText(item.description),
      account_code: optionalText(item.account_code),
      amount: requiredAmount(item.amount),
      currency: requiredCurrency(item.currency)
    };
  });
  if (
    !isObject(payload.metadata) ||
    payload.metadata.source_contract !== WC_APPROVAL_GATE_DETAIL_SCHEMA_VERSION ||
    payload.metadata.browser_join_required !== false ||
    payload.metadata.protected_fields_included !== false
  ) {
    throw projectionInvalid();
  }
  return {
    schema_version: payload.schema_version,
    tenant_id: requiredText(payload.tenant_id, "tenant_id"),
    gate_id: gateId,
    approval_domain: payload.approval_domain,
    state: payload.state,
    title: safeProjectionText(payload.title, "title"),
    summary: safeProjectionText(payload.summary, "summary"),
    expires_at: optionalText(payload.expires_at),
    approval_provider_type: optionalText(payload.approval_provider_type),
    approval_target_ref: optionalText(payload.approval_target_ref),
    business_operation_id: optionalText(payload.business_operation_id),
    requester,
    requested_at: requestedAt,
    project,
    amount,
    business_date: businessDate,
    accounts,
    risk,
    line_items: lineItems,
    ...(accountingDocument ? { accounting_document: accountingDocument } : {}),
    ...(projectApplication ? { project_application: projectApplication } : {}),
    metadata: {
      source_contract: WC_APPROVAL_GATE_DETAIL_SCHEMA_VERSION,
      browser_join_required: false,
      protected_fields_included: false
    },
    client_mode: clientMode || "unknown",
    route: route || approvalProjectionRoute(gateId)
  };
}

function normalizeProjectApplicationReviewProjection(value) {
  if (value == null) return null;
  if (
    !isObject(value) ||
    value.schema_version !== "ae_project_application_review_projection.v1" ||
    !["SUBMITTED", "APPROVED", "REJECTED"].includes(value.application_state) ||
    !["PENDING", "APPROVED", "REJECTED"].includes(value.approval_state) ||
    !["D", "M", "S", "O", "I", "G"].includes(value.purpose_type) ||
    typeof value.overview !== "string" ||
    value.overview.length > 4000 ||
    /[\u0000-\u0008\u000b\u000c\u000e-\u001f]/.test(value.overview) ||
    !Array.isArray(value.initial_members) ||
    value.initial_members.length < 1 ||
    !Number.isInteger(value.attachment_count) ||
    value.attachment_count < 0
  ) {
    throw projectionInvalid();
  }
  const initialMembers = value.initial_members.map(member => {
    if (
      !isObject(member) ||
      !["OWNER", "MANAGER", "MEMBER", "VIEWER"].includes(member.member_role)
    ) {
      throw projectionInvalid();
    }
    return {
      subject_id: safeProjectionText(
        member.subject_id,
        "project_application.member.subject_id"
      ),
      member_role: member.member_role
    };
  });
  const budgetIntent = value.budget_intent == null
    ? null
    : normalizeProjectApprovalBudgetIntent(value.budget_intent);
  return {
    schema_version: value.schema_version,
    project_request_code: safeProjectionText(
      value.project_request_code,
      "project_application.project_request_code"
    ),
    application_revision: positiveInteger(
      value.application_revision,
      "project_application.application_revision"
    ),
    application_state: value.application_state,
    approval_state: value.approval_state,
    name: safeProjectionText(value.name, "project_application.name"),
    overview: value.overview,
    purpose_type: value.purpose_type,
    requester_subject_id: safeProjectionText(
      value.requester_subject_id,
      "project_application.requester_subject_id"
    ),
    project_owner_subject_id: safeProjectionText(
      value.project_owner_subject_id,
      "project_application.project_owner_subject_id"
    ),
    project_manager_subject_id: safeProjectionText(
      value.project_manager_subject_id,
      "project_application.project_manager_subject_id"
    ),
    company_id: safeProjectionText(
      value.company_id,
      "project_application.company_id"
    ),
    nvt_project_id: value.nvt_project_id == null
      ? null
      : safeProjectionText(
        value.nvt_project_id,
        "project_application.nvt_project_id"
      ),
    start_date: value.start_date == null ? null : requiredDate(value.start_date),
    end_date: value.end_date == null ? null : requiredDate(value.end_date),
    currency: requiredCurrency(value.currency),
    initial_members: initialMembers,
    attachment_count: value.attachment_count,
    ...(budgetIntent ? { budget_intent: budgetIntent } : {})
  };
}

function normalizeProjectApprovalBudgetIntent(value) {
  if (
    !isObject(value) ||
    value.schema_version !== "ae_project_budget_intent.v1" ||
    !["ROUGH", "ACCOUNT_DETAILED"].includes(value.mode) ||
    !["ANNUAL_MOTHER", "CHILD_PROJECT"].includes(value.context_kind) ||
    !Number.isInteger(value.fiscal_year) ||
    value.fiscal_year < 2000 ||
    !Array.isArray(value.account_lines)
  ) {
    throw projectionInvalid();
  }
  const postingPolicy = value.requested_posting_policy == null
    ? null
    : requiredChoice(
      value.requested_posting_policy,
      ["CHILD_ONLY", "MOTHER_AND_CHILD"]
    );
  const rough = value.rough == null ? null : (() => {
    if (!isObject(value.rough)) throw projectionInvalid();
    return {
      currency: requiredCurrency(value.rough.currency),
      total_amount: requiredAmount(value.rough.total_amount)
    };
  })();
  const lines = value.account_lines.map((line, index) => {
    if (!isObject(line) || line.line_no !== index + 1) throw projectionInvalid();
    return {
      line_no: line.line_no,
      account_code: safeProjectionText(line.account_code, "project_budget.account_code"),
      currency: requiredCurrency(line.currency),
      amount: requiredAmount(line.amount),
      effective_from: requiredDate(line.effective_from),
      effective_until: line.effective_until == null ? null : requiredDate(line.effective_until),
      rationale: safeProjectionText(line.rationale, "project_budget.rationale"),
      partition_intent: line.partition_intent == null
        ? null
        : requiredChoice(line.partition_intent, ["MOTHER_DIRECT", "UNALLOCATED_POOL"])
    };
  });
  if (
    (value.mode === "ROUGH") !== (rough !== null) ||
    (value.mode === "ROUGH" && lines.length > 0) ||
    (value.mode === "ACCOUNT_DETAILED" && lines.length === 0)
  ) {
    throw projectionInvalid();
  }
  return {
    schema_version: value.schema_version,
    mode: value.mode,
    context_kind: value.context_kind,
    requested_posting_policy: postingPolicy,
    fiscal_year: value.fiscal_year,
    effective_from: requiredDate(value.effective_from),
    effective_until: value.effective_until == null ? null : requiredDate(value.effective_until),
    rationale: safeProjectionText(value.rationale, "project_budget.rationale"),
    rough,
    account_lines: lines
  };
}

export function isApprovalGateExpired(gate, now = new Date()) {
  if (!gate?.expires_at) return false;
  const expiresAt = new Date(gate.expires_at);
  return !Number.isNaN(expiresAt.valueOf()) && expiresAt <= now;
}

function requiredResourceRoute(route) {
  if (typeof route !== "string" || !route.startsWith("/api/v1/")) {
    throw new ApprovalClientError("Approval resource route is invalid.", {
      status: "APPROVAL_RESOURCE_ROUTE_INVALID"
    });
  }
  return route;
}

export function assertApprovalPayloadSafe(payload) {
  const found = [];
  visitObject(payload, "", found);
  if (found.length > 0) {
    throw new ApprovalClientError("Approval payload contains protected fields.", {
      status: "APPROVAL_PAYLOAD_UNSAFE"
    });
  }
}

export function buildDefaultMockApprovalInbox() {
  const gates = [
    mockGate({
      gateId: "42000000-0000-4000-8000-000000000001",
      domain: "NSL_WRITE",
      title: "보호된 WRITE 승인",
      summary: "검증된 NSL 계획의 전표 초안 생성을 승인합니다.",
      provider: "NSL",
      target: "approval-request-p8-s42",
      operationId: "business-operation-p8-s42",
      attachmentManifest: mockAttachmentReviewManifest(
        "42000000-0000-4000-8000-000000000001"
      )
    }),
    mockGate({
      gateId: "42000000-0000-4000-8000-000000000002",
      domain: "AGENT_FORMAL",
      title: "Agent 공식 작업 승인",
      summary: "IA가 제안한 공식 작업 실행 범위를 검토합니다.",
      provider: "AGENT",
      target: "agent-formal-p8-s42"
    }),
    mockGate({
      gateId: "42000000-0000-4000-8000-000000000003",
      domain: "BUSINESS_FORMAL",
      title: "업무 결재 검토",
      summary: "EOS 업무 규칙에 따른 재무 결재 단계를 검토합니다.",
      provider: "EOS",
      target: "eos-stage-p8-s42",
      operationId: "business-operation-p8-s42",
      attachmentManifest: mockAttachmentReviewManifest(
        "42000000-0000-4000-8000-000000000003"
      ),
      formalApproval: {
        currentStage: 1,
        stageCount: 2,
        requestedRole: "TEAM_LEAD",
        orgUnitId: "org-finance",
        projectId: "project-p8-s42"
      }
    }),
    mockGate({
      gateId: "42000000-0000-4000-8000-000000000004",
      domain: "NSL_WRITE",
      title: "만료된 WRITE 승인",
      summary: "기한이 지난 요청은 승인하거나 반려할 수 없습니다.",
      provider: "NSL",
      target: "approval-request-expired-p8-s42",
      expiresAt: "2020-01-01T00:00:00Z"
    })
  ];
  return {
    schema_version: WC_APPROVAL_INBOX_SCHEMA_VERSION,
    tenant_id: "tenant-local",
    subject_ref: { type: "oa.user", id: "owner-local" },
    gates,
    returned_count: gates.length,
    limit: 50,
    scan_truncated: false
  };
}

function buildOpenUserApprovalProjection(tenantId, detail) {
  const gate = detail.gate;
  const projectId = gate.formal_approval?.project_id || null;
  return {
    schema_version: AE_USER_APPROVAL_PROJECTION_SCHEMA_VERSION,
    tenant_id: tenantId,
    gate_id: gate.gate_id,
    approval_domain: gate.approval_domain,
    state: gate.state,
    title: gate.title,
    summary: gate.summary,
    expires_at: gate.expires_at,
    approval_provider_type: gate.approval_provider_type,
    approval_target_ref: gate.approval_target_ref,
    business_operation_id: gate.business_operation_id,
    requester: { status: "OPEN", display_name: null },
    requested_at: { status: "AVAILABLE", value: detail.created_at },
    project: {
      id_status: projectId ? "AVAILABLE" : "OPEN",
      project_id: projectId,
      display_status: "OPEN",
      display_name: null
    },
    amount: { status: "OPEN", value: null, currency: null },
    business_date: { status: "OPEN", value: null },
    accounts: { status: "OPEN", items: [] },
    risk: { status: "OPEN", level: null, explanation: null },
    line_items: { status: "OPEN", items: [] },
    metadata: {
      source_contract: WC_APPROVAL_GATE_DETAIL_SCHEMA_VERSION,
      browser_join_required: false,
      protected_fields_included: false
    }
  };
}

function mockGate({
  gateId,
  domain,
  title,
  summary,
  provider,
  target,
  operationId = null,
  formalApproval = null,
  attachmentManifest = null,
  createdAt = "2026-10-22T08:00:00Z",
  expiresAt = "2099-10-23T09:00:00Z"
}) {
  const gate = {
    schema_version: HUMAN_GATE_VIEW_SCHEMA_VERSION,
    gate_id: gateId,
    approval_domain: domain,
    state: "PENDING",
    title,
    summary,
    action_ref: approvalGateRoute(gateId),
    approval_provider_type: provider,
    approval_target_ref: target,
    business_operation_id: operationId,
    created_at: createdAt,
    expires_at: expiresAt
  };
  if (formalApproval) {
    gate.formal_approval = {
      schema_version: "business_formal_gate_view.p8.v1",
      current_stage: formalApproval.currentStage,
      stage_count: formalApproval.stageCount,
      requested_role: formalApproval.requestedRole,
      eos_target_ref: target,
      org_unit_id: formalApproval.orgUnitId,
      project_id: formalApproval.projectId,
      terminal_state: null
    };
  }
  if (attachmentManifest) {
    gate.attachment_manifest = attachmentManifest;
  }
  return gate;
}

function mockAttachmentReviewManifest(gateId) {
  const batchId = "75a70000-0000-4000-8000-000000000001";
  const items = [
    {
      attachment_id: "75a70000-0000-4000-8000-000000000002",
      display_name: "교통비-영수증.png",
      media_type: "image/png",
      size_bytes: 184320
    },
    {
      attachment_id: "75a70000-0000-4000-8000-000000000003",
      display_name: "출장비-내역.pdf",
      media_type: "application/pdf",
      size_bytes: 348160
    }
  ].map(item => ({
    ...item,
    content_route: `/api/v1/approval-gates/${gateId}/attachments/${item.attachment_id}/content?download=false`,
    download_route: `/api/v1/approval-gates/${gateId}/attachments/${item.attachment_id}/content?download=true`
  }));
  return {
    schema_version: "ae_voucher_attachment_review_manifest.v1",
    attachment_batch_id: batchId,
    attachment_manifest_hash: `sha256:${"b".repeat(64)}`,
    state: "LOCKED",
    attachment_count: items.length,
    total_size_bytes: items.reduce((total, item) => total + item.size_bytes, 0),
    items
  };
}

function attachmentIdentityFromSummary(summary) {
  if (typeof summary !== "string" || !summary.startsWith("{")) return null;
  try {
    const value = JSON.parse(summary);
    return isObject(value?.attachment_review_manifest)
      ? value.attachment_review_manifest
      : null;
  } catch {
    return null;
  }
}

function normalizeHumanGate(gate) {
  if (
    !isObject(gate) ||
    gate.schema_version !== HUMAN_GATE_VIEW_SCHEMA_VERSION ||
    !APPROVAL_DOMAINS.includes(gate.approval_domain) ||
    !["PENDING", "APPROVED", "REJECTED", "EXPIRED", "CANCELLED"].includes(
      gate.state
    )
  ) {
    throw new ApprovalClientError("Human approval gate is invalid.", {
      status: "HUMAN_GATE_INVALID"
    });
  }
  const normalized = {
    schema_version: gate.schema_version,
    gate_id: requiredGateId(gate.gate_id),
    approval_domain: gate.approval_domain,
    state: gate.state,
    title: requiredText(gate.title, "title"),
    summary: requiredText(gate.summary, "summary"),
    action_ref: requiredText(gate.action_ref, "action_ref"),
    approval_provider_type: optionalText(gate.approval_provider_type),
    approval_target_ref: optionalText(gate.approval_target_ref),
    business_operation_id: optionalText(gate.business_operation_id),
    created_at: optionalText(gate.created_at),
    expires_at: optionalText(gate.expires_at)
  };
  normalized.assignment = normalizeApprovalAssignment(gate.assignment);
  normalized.participation_type = requiredChoice(
    gate.participation_type ?? "DECISION",
    ["DECISION", "REFERENCE"]
  );
  if (
    (normalized.assignment.routing_mode === "REFERENCE") !==
    (normalized.participation_type === "REFERENCE")
  ) {
    throw new ApprovalClientError("Approval participation type is invalid.", {
      status: "APPROVAL_PARTICIPATION_INVALID"
    });
  }
  const attachmentManifest =
    gate.attachment_manifest || attachmentIdentityFromSummary(normalized.summary);
  if (attachmentManifest != null) {
    normalized.attachment_manifest = normalizeAttachmentReviewManifest(
      attachmentManifest
    );
  }
  if (normalized.approval_domain === "BUSINESS_FORMAL") {
    if (
      normalized.approval_provider_type !== "EOS" ||
      normalized.approval_target_ref == null ||
      normalized.business_operation_id == null
    ) {
      throw new ApprovalClientError("Business formal approval gate is invalid.", {
        status: "BUSINESS_FORMAL_GATE_INVALID"
      });
    }
    normalized.formal_approval = normalizeFormalApproval(
      gate.formal_approval,
      normalized
    );
  } else if (gate.formal_approval != null) {
    throw new ApprovalClientError("Formal approval projection crossed domains.", {
      status: "BUSINESS_FORMAL_DOMAIN_INVALID"
    });
  }
  return normalized;
}

function normalizeApprovalAssignment(value) {
  if (value == null) {
    return {
      routing_mode: "LEGACY_TARGETS",
      required_role: null,
      claim_state: "UNCLAIMED",
      claimed_by: null,
      claimed_at: null
    };
  }
  if (!isObject(value)) {
    throw new ApprovalClientError("Approval assignment is invalid.", {
      status: "APPROVAL_ASSIGNMENT_INVALID"
    });
  }
  const routingMode = requiredText(value.routing_mode, "routing_mode");
  const claimState = requiredText(value.claim_state, "claim_state");
  if (
    !["LEGACY_TARGETS", "DIRECT_PRINCIPAL", "AUTHORITY_ROLE_POOL", "REFERENCE"].includes(routingMode) ||
    !["UNCLAIMED", "CLAIMED"].includes(claimState)
  ) {
    throw new ApprovalClientError("Approval assignment is invalid.", {
      status: "APPROVAL_ASSIGNMENT_INVALID"
    });
  }
  return {
    routing_mode: routingMode,
    required_role: optionalText(value.required_role),
    claim_state: claimState,
    claimed_by: optionalText(value.claimed_by),
    claimed_at: optionalText(value.claimed_at)
  };
}

function normalizeApprovalClaim(value) {
  if (!isObject(value)) {
    throw new ApprovalClientError("Approval claim response is invalid.", {
      status: "APPROVAL_CLAIM_INVALID"
    });
  }
  return {
    approval_work_item_id: requiredGateId(value.approval_work_item_id),
    claimed_by: requiredText(value.claimed_by, "claimed_by"),
    claimed_at: requiredText(value.claimed_at, "claimed_at")
  };
}

export function normalizeAttachmentReviewManifest(value) {
  if (
    !isObject(value) ||
    value.schema_version !== "ae_voucher_attachment_review_manifest.v1" ||
    value.state !== "LOCKED" ||
    !Array.isArray(value.items) ||
    value.attachment_count !== value.items.length ||
    !HASH_REF.test(value.attachment_manifest_hash)
  ) {
    throw new ApprovalClientError("Approval attachment manifest is invalid.", {
      status: "APPROVAL_ATTACHMENT_MANIFEST_INVALID"
    });
  }
  const items = value.items.map(item => {
    if (
      !isObject(item) ||
      typeof item.attachment_id !== "string" ||
      typeof item.display_name !== "string" ||
      typeof item.media_type !== "string" ||
      !Number.isInteger(item.size_bytes) ||
      item.size_bytes < 1 ||
      typeof item.content_route !== "string" ||
      typeof item.download_route !== "string" ||
      !item.content_route.startsWith("/api/v1/") ||
      !item.download_route.startsWith("/api/v1/")
    ) {
      throw new ApprovalClientError("Approval attachment item is invalid.", {
        status: "APPROVAL_ATTACHMENT_MANIFEST_INVALID"
      });
    }
    return {
      attachment_id: item.attachment_id,
      display_name: item.display_name,
      media_type: item.media_type,
      size_bytes: item.size_bytes,
      content_route: item.content_route,
      download_route: item.download_route
    };
  });
  const total = items.reduce((sum, item) => sum + item.size_bytes, 0);
  if (!Number.isInteger(value.total_size_bytes) || value.total_size_bytes !== total) {
    throw new ApprovalClientError("Approval attachment totals are invalid.", {
      status: "APPROVAL_ATTACHMENT_MANIFEST_INVALID"
    });
  }
  return {
    schema_version: value.schema_version,
    attachment_batch_id: requiredText(
      value.attachment_batch_id,
      "attachment_batch_id"
    ),
    attachment_manifest_hash: value.attachment_manifest_hash,
    state: "LOCKED",
    attachment_count: items.length,
    total_size_bytes: total,
    items
  };
}

function normalizeFormalApproval(value, gate) {
  if (
    !isObject(value) ||
    value.schema_version !== "business_formal_gate_view.p8.v1"
  ) {
    throw new ApprovalClientError("Business formal projection is invalid.", {
      status: "BUSINESS_FORMAL_PROJECTION_INVALID"
    });
  }
  const currentStage = optionalStage(value.current_stage, "current_stage");
  const stageCount = optionalStage(value.stage_count, "stage_count");
  if (
    (currentStage == null) !== (stageCount == null) ||
    (currentStage != null && currentStage > stageCount)
  ) {
    throw new ApprovalClientError("Business formal stage progress is invalid.", {
      status: "BUSINESS_FORMAL_PROGRESS_INVALID"
    });
  }
  const eosTargetRef = requiredText(value.eos_target_ref, "formal eos_target_ref");
  if (eosTargetRef !== gate.approval_target_ref) {
    throw new ApprovalClientError("Business formal target projection is invalid.", {
      status: "BUSINESS_FORMAL_TARGET_INVALID"
    });
  }
  const terminalState = optionalText(value.terminal_state);
  const expectedTerminal = gate.state === "PENDING" ? null : gate.state;
  if (
    ![null, "APPROVED", "REJECTED", "EXPIRED", "CANCELLED"].includes(
      terminalState
    ) ||
    terminalState !== expectedTerminal
  ) {
    throw new ApprovalClientError("Business formal terminal state is invalid.", {
      status: "BUSINESS_FORMAL_TERMINAL_INVALID"
    });
  }
  return {
    schema_version: value.schema_version,
    current_stage: currentStage,
    stage_count: stageCount,
    requested_role: optionalText(value.requested_role),
    eos_target_ref: eosTargetRef,
    org_unit_id: optionalText(value.org_unit_id),
    project_id: optionalText(value.project_id),
    terminal_state: terminalState
  };
}

function optionalStage(value, field) {
  if (value == null) return null;
  if (!Number.isInteger(value) || value < 1 || value > 9) {
    throw new ApprovalClientError(`Approval formal ${field} is invalid.`, {
      status: "BUSINESS_FORMAL_PROGRESS_INVALID"
    });
  }
  return value;
}

function normalizeDecisionRequest(payload) {
  if (
    !isObject(payload) ||
    payload.schema_version !== WC_APPROVAL_DECISION_REQUEST_SCHEMA_VERSION
  ) {
    throw new ApprovalClientError("Approval decision request is invalid.", {
      status: "APPROVAL_DECISION_REQUEST_INVALID"
    });
  }
  return buildApprovalDecisionRequest({
    decision: payload.decision,
    decisionComment: payload.decision_comment,
    correlationId: payload.correlation_id,
    causationId: payload.causation_id
  });
}

function normalizeProjectionTextField(value, field, { required = false } = {}) {
  if (!isObject(value) || !SOURCE_STATUSES.has(value.status)) {
    throw projectionInvalid();
  }
  const admitted = optionalText(value[field]);
  if (
    (value.status === "AVAILABLE" && admitted == null) ||
    (value.status === "OPEN" && value[field] != null) ||
    (required && value.status !== "AVAILABLE")
  ) {
    throw projectionInvalid();
  }
  return { status: value.status, [field]: admitted };
}

function normalizeProjectProjection(value) {
  if (
    !isObject(value) ||
    !SOURCE_STATUSES.has(value.id_status) ||
    !SOURCE_STATUSES.has(value.display_status)
  ) {
    throw projectionInvalid();
  }
  const projectId = optionalText(value.project_id);
  const displayName = optionalText(value.display_name);
  if (
    (value.id_status === "AVAILABLE") !== (projectId != null) ||
    (value.display_status === "AVAILABLE") !== (displayName != null)
  ) {
    throw projectionInvalid();
  }
  return {
    id_status: value.id_status,
    project_id: projectId,
    display_status: value.display_status,
    display_name: displayName
  };
}

function normalizeAmountProjection(value) {
  if (!isObject(value) || !SOURCE_STATUSES.has(value.status)) {
    throw projectionInvalid();
  }
  if (value.status === "OPEN") {
    if (value.value != null || value.currency != null) throw projectionInvalid();
    return { status: "OPEN", value: null, currency: null };
  }
  return {
    status: "AVAILABLE",
    value: requiredAmount(value.value),
    currency: requiredCurrency(value.currency)
  };
}

function normalizeProjectionCollection(value, normalizeItem) {
  if (
    !isObject(value) ||
    !SOURCE_STATUSES.has(value.status) ||
    !Array.isArray(value.items)
  ) {
    throw projectionInvalid();
  }
  if (
    (value.status === "OPEN" && value.items.length !== 0) ||
    (value.status === "AVAILABLE" && value.items.length === 0)
  ) {
    throw projectionInvalid();
  }
  return { status: value.status, items: value.items.map(normalizeItem) };
}

function normalizeRiskProjection(value) {
  if (!isObject(value) || !SOURCE_STATUSES.has(value.status)) {
    throw projectionInvalid();
  }
  const level = optionalText(value.level);
  const explanation = optionalText(value.explanation);
  if (
    (value.status === "AVAILABLE" && level == null) ||
    (value.status === "OPEN" && (value.level != null || value.explanation != null))
  ) {
    throw projectionInvalid();
  }
  return { status: value.status, level, explanation };
}

function normalizeAccountingDocumentProjection(value) {
  if (value == null) return undefined;
  if (
    !isObject(value) ||
    value.schema_version !== "ae_accounting_document_projection.v1" ||
    !["AVAILABLE", "UNAVAILABLE"].includes(value.status) ||
    !Array.isArray(value.lines)
  ) {
    throw projectionInvalid();
  }
  if (value.status === "UNAVAILABLE") {
    if (
      optionalText(value.diagnostic_code) == null ||
      value.header != null ||
      value.lines.length !== 0 ||
      value.totals != null ||
      value.lineage != null
    ) {
      throw projectionInvalid();
    }
    return {
      schema_version: value.schema_version,
      status: "UNAVAILABLE",
      diagnostic_code: requiredText(value.diagnostic_code, "diagnostic_code"),
      header: null,
      lines: [],
      totals: null,
      lineage: null
    };
  }
  if (
    value.diagnostic_code != null ||
    !isObject(value.header) ||
    value.lines.length === 0 ||
    !isObject(value.totals) ||
    !isObject(value.lineage) ||
    typeof value.totals.balanced !== "boolean"
  ) {
    throw projectionInvalid();
  }
  const lines = value.lines.map(line => {
    if (!isObject(line) || !Number.isInteger(line.line_no) || line.line_no < 1) {
      throw projectionInvalid();
    }
    return {
      line_no: line.line_no,
      account_code: requiredText(line.account_code, "account_code"),
      account_name: safeProjectionText(line.account_name, "account_name"),
      description: optionalText(line.description),
      debit: requiredAmount(line.debit),
      credit: requiredAmount(line.credit),
      currency: requiredCurrency(line.currency)
    };
  });
  if (new Set(lines.map(line => line.line_no)).size !== lines.length) {
    throw projectionInvalid();
  }
  return {
    schema_version: value.schema_version,
    status: "AVAILABLE",
    diagnostic_code: null,
    header: {
      project_code: requiredText(value.header.project_code, "project_code"),
      company_id: requiredText(value.header.company_id, "company_id"),
      approved_document_ref: requiredText(
        value.header.approved_document_ref,
        "approved_document_ref"
      ),
      recognition_date: requiredDate(value.header.recognition_date),
      currency: requiredCurrency(value.header.currency),
      requester_subject_id: requiredText(
        value.header.requester_subject_id,
        "requester_subject_id"
      )
    },
    lines,
    totals: {
      debit: requiredAmount(value.totals.debit),
      credit: requiredAmount(value.totals.credit),
      difference: requiredAmount(value.totals.difference),
      balanced: value.totals.balanced
    },
    lineage: {
      candidate_id: requiredText(value.lineage.candidate_id, "candidate_id"),
      candidate_revision: positiveInteger(
        value.lineage.candidate_revision,
        "candidate_revision"
      ),
      candidate_hash: requiredHashRef(value.lineage.candidate_hash),
      approval_case_id: optionalText(value.lineage.approval_case_id)
    }
  };
}

function requiredAmount(value) {
  if (typeof value !== "string" || !AMOUNT.test(value)) {
    throw projectionInvalid();
  }
  return value;
}

function requiredHashRef(value) {
  if (typeof value !== "string" || !HASH_REF.test(value)) {
    throw projectionInvalid();
  }
  return value;
}

function safeProjectionText(value, field) {
  const admitted = requiredText(value, field);
  const normalized = admitted.toLowerCase();
  if (SENSITIVE_KEY_PARTS.some(part => normalized.includes(part))) {
    throw projectionInvalid();
  }
  return admitted;
}

function requiredCurrency(value) {
  if (typeof value !== "string" || !CURRENCY.test(value)) {
    throw projectionInvalid();
  }
  return value;
}

function requiredChoice(value, choices) {
  if (typeof value !== "string" || !choices.includes(value)) {
    throw projectionInvalid();
  }
  return value;
}

function requiredDateTime(value) {
  if (
    typeof value !== "string" ||
    !TIMEZONE_SUFFIX.test(value) ||
    Number.isNaN(Date.parse(value))
  ) {
    throw projectionInvalid();
  }
  return value;
}

function requiredDate(value) {
  if (typeof value !== "string" || !ISO_DATE.test(value)) {
    throw projectionInvalid();
  }
  const parsed = new Date(`${value}T00:00:00Z`);
  if (Number.isNaN(parsed.valueOf()) || parsed.toISOString().slice(0, 10) !== value) {
    throw projectionInvalid();
  }
  return value;
}

function projectionInvalid() {
  return new ApprovalClientError("Approval user projection is invalid.", {
    status: "APPROVAL_PROJECTION_INVALID"
  });
}

async function fetchJson(fetchImpl, url, options = {}) {
  let response;
  try {
    response = await fetchImpl(url, {
      method: "GET",
      headers: { Accept: "application/json" },
      credentials: "same-origin",
      ...options
    });
  } catch (error) {
    throw new ApprovalClientError("Approval request is unavailable.", {
      status: "APPROVAL_NETWORK_ERROR",
      retryable: true
    });
  }
  const body = await safeResponseJson(response);
  if (!response.ok) {
    throw new ApprovalClientError(body.detail || "Approval request failed.", {
      status: body.error_code || `APPROVAL_HTTP_${response.status}`,
      httpStatus: response.status,
      retryable: Boolean(body.retryable || response.status >= 500)
    });
  }
  return body;
}

async function safeResponseJson(response) {
  try {
    const body = await response.json();
    return isObject(body) ? body : {};
  } catch {
    return {};
  }
}

function normalizeSubjectRef(value) {
  if (!isObject(value) || value.type !== "oa.user") {
    throw new ApprovalClientError("Approval subject ref is invalid.", {
      status: "APPROVAL_SUBJECT_INVALID"
    });
  }
  return { type: "oa.user", id: requiredText(value.id, "subject_ref.id") };
}

function requiredFetch(fetchImpl) {
  const candidate = fetchImpl || globalThis.fetch;
  if (typeof candidate !== "function") {
    throw new ApprovalClientError("Fetch implementation is required.", {
      status: "APPROVAL_FETCH_REQUIRED"
    });
  }
  return candidate.bind(globalThis);
}

function normalizeBaseUrl(value) {
  if (value == null || value === "") return "";
  if (typeof value !== "string") {
    throw new ApprovalClientError("Approval base URL is invalid.", {
      status: "APPROVAL_BASE_URL_INVALID"
    });
  }
  return value.replace(/\/+$/, "");
}

function boundedLimit(value) {
  if (!Number.isInteger(value) || value < 1 || value > 100) {
    throw new ApprovalClientError("Approval inbox limit must be between 1 and 100.", {
      status: "APPROVAL_LIMIT_INVALID"
    });
  }
  return value;
}

function requiredGateId(value) {
  if (typeof value !== "string" || !GATE_ID.test(value)) {
    throw new ApprovalClientError("Approval gate identity is invalid.", {
      status: "APPROVAL_GATE_ID_INVALID"
    });
  }
  return value;
}

function requiredText(value, field) {
  const normalized = optionalText(value);
  if (!normalized) {
    throw new ApprovalClientError(`Approval ${field} is invalid.`, {
      status: "APPROVAL_TEXT_INVALID"
    });
  }
  return normalized;
}

function optionalText(value) {
  if (value == null) return null;
  if (typeof value !== "string") return null;
  const normalized = value.trim();
  return normalized || null;
}

function positiveInteger(value, field) {
  if (!Number.isInteger(value) || value < 1) {
    throw new ApprovalClientError(`Approval ${field} is invalid.`, {
      status: "APPROVAL_INTEGER_INVALID"
    });
  }
  return value;
}

function mockDecisionId(gateId) {
  return `42100000-0000-4000-8000-${gateId.replaceAll("-", "").slice(-12)}`;
}

function visitObject(value, path, found) {
  if (Array.isArray(value)) {
    value.forEach((item, index) => visitObject(item, `${path}[${index}]`, found));
    return;
  }
  if (!isObject(value)) return;
  for (const [key, child] of Object.entries(value)) {
    const normalized = key.toLowerCase();
    const keyPath = path ? `${path}.${key}` : key;
    if (SENSITIVE_KEY_PARTS.some(part => normalized.includes(part))) {
      found.push(keyPath);
    }
    visitObject(child, keyPath, found);
  }
}

function isObject(value) {
  return Boolean(value) && typeof value === "object" && !Array.isArray(value);
}
