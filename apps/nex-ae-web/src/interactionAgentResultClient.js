export const AE_WEB_INTERACTION_AGENT_RESULT_CLIENT_SCHEMA_VERSION =
  "ae_web_interaction_agent_result_client.v1";

export class InteractionAgentResultClientError extends Error {
  constructor(
    message,
    { status = "INTERACTION_AGENT_RESULT_CLIENT_ERROR", statusCode = null } = {}
  ) {
    super(message);
    this.name = "InteractionAgentResultClientError";
    this.status = status;
    this.statusCode = statusCode;
  }
}

export function interactionAgentResultRoute(interactionId) {
  return `/api/v1/chat/interactions/${encodeURIComponent(
    requiredText(interactionId, "interactionId")
  )}/agent-result`;
}

export function createFetchInteractionAgentResultClient({
  baseUrl = "",
  fetchImpl
} = {}) {
  const request = fetchImpl || globalThis.fetch;
  if (typeof request !== "function") {
    throw new InteractionAgentResultClientError("Fetch is not available.", {
      status: "FETCH_UNAVAILABLE"
    });
  }
  return buildClient({
    clientMode: "fetch",
    read: async interactionId => {
      const route = interactionAgentResultRoute(interactionId);
      const response = await request(`${baseUrl}${route}`, {
        method: "GET",
        credentials: "include",
        headers: { Accept: "application/json" }
      });
      const payload = await readJson(response);
      if (!response.ok) {
        throw new InteractionAgentResultClientError(
          payload.detail || "Interaction result request failed.",
          {
            status: payload.error_code || "INTERACTION_AGENT_RESULT_REQUEST_FAILED",
            statusCode: response.status
          }
        );
      }
      return payload;
    }
  });
}

export function createMockInteractionAgentResultClient({ responseFactory } = {}) {
  return buildClient({
    clientMode: "mock",
    read: async interactionId =>
      typeof responseFactory === "function"
        ? responseFactory(interactionId)
        : mockProjection(interactionId)
  });
}

function buildClient({ clientMode, read }) {
  return {
    interaction_agent_result_client_schema_version:
      AE_WEB_INTERACTION_AGENT_RESULT_CLIENT_SCHEMA_VERSION,
    clientMode,
    async getInteractionAgentResult(interactionId) {
      const route = interactionAgentResultRoute(interactionId);
      return projectInteractionAgentResult(await read(interactionId), {
        clientMode,
        route
      });
    }
  };
}

export function projectInteractionAgentResult(
  value,
  { clientMode = "mock", route = "" } = {}
) {
  if (
    !value ||
    value.schema_version !== "ae_interaction_agent_result.v1" ||
    typeof value.interaction_id !== "string" ||
    typeof value.agent_execution_id !== "string"
  ) {
    throw new InteractionAgentResultClientError(
      "Interaction AgentResult projection is invalid.",
      { status: "INTERACTION_AGENT_RESULT_INVALID" }
    );
  }
  const result = value.result && typeof value.result === "object"
    ? {
        resultRef: optionalText(value.result.result_ref),
        resultHash: optionalText(value.result.result_hash),
        status: optionalText(value.result.status) || "UNKNOWN",
        businessRefs: stringList(value.result.business_refs),
        externalRefs: stringList(value.result.external_refs),
        artifactRefs: stringList(value.result.artifact_refs),
        warnings: stringList(value.result.warnings),
        businessSummary: projectBusinessResultSummary(
          value.result.business_summary
        ),
        deliveryState: optionalText(value.result.delivery?.state) || "UNKNOWN",
        workspaceActivityRef: optionalText(
          value.result.delivery?.workspace_activity_ref
        )
      }
    : null;
  return {
    interactionId: value.interaction_id,
    workspaceId: optionalText(value.workspace_id),
    agentExecutionId: value.agent_execution_id,
    executionState: optionalText(value.execution_state) || "UNKNOWN",
    executionPhase: optionalText(value.execution_phase) || "UNKNOWN",
    terminal: value.terminal === true,
    result,
    updatedAt: optionalText(value.updated_at),
    completedAt: optionalText(value.completed_at),
    clientMode,
    route,
    rawResultIncluded: false
  };
}

export function projectBusinessResultSummary(value) {
  if (!value || typeof value !== "object") return null;
  if (value.result_type === "FINANCE.PROJECT_ALLOCATION") {
    return projectProjectAllocationSummary(value);
  }
  if (value.result_type === "FINANCE.PROJECT_PNL") {
    return projectProjectPnlSummary(value);
  }
  if (value.result_type === "MYBEE.TEMPORAL_READ") {
    return projectTemporalReadSummary(value);
  }
  if (value.result_type !== "FINANCE.VOUCHER_DRAFT") return null;
  if (
    value.summary_schema_version !== "ae_business_result_summary.v1" ||
    !value.summary ||
    typeof value.summary !== "object"
  ) {
    throw invalidBusinessSummary();
  }
  const summary = value.summary;
  const outcome = enumText(
    summary.outcome,
    ["COMMITTED", "NOT_COMMITTED", "UNKNOWN_COMMIT_STATE"]
  );
  const approvalState = enumText(
    summary.approval_state,
    ["APPROVED", "DENIED", "NOT_REQUIRED", "UNKNOWN"]
  );
  const amount = decimalText(summary.amount);
  const currency = requiredBoundedText(summary.currency, 16);
  const projectCode = requiredBoundedText(summary.project_code, 128);
  const operationId = requiredBoundedText(summary.business_operation_id, 128);
  const accountCodes = boundedStringList(summary.account_codes, 8, 64);
  if (
    !outcome ||
    !approvalState ||
    !amount ||
    !currency ||
    !projectCode ||
    !operationId ||
    accountCodes.length === 0
  ) {
    throw invalidBusinessSummary();
  }
  if (summary.business_object_link !== null) {
    throw new InteractionAgentResultClientError(
      "Business result link is not admitted.",
      { status: "BUSINESS_RESULT_LINK_INVALID" }
    );
  }
  return Object.freeze({
    resultType: "FINANCE.VOUCHER_DRAFT",
    schemaVersion: "ae_business_result_summary.v1",
    outcome,
    verificationStatus: optionalText(summary.verification_status),
    approvalState,
    businessOperationId: operationId,
    voucherNumber: optionalText(summary.voucher_number),
    amount,
    currency: currency.toUpperCase(),
    accountCodes: Object.freeze(accountCodes),
    projectCode,
    businessObjectLink: null
  });
}

function projectTemporalReadSummary(value) {
  if (
    !hasExactKeys(value, ["result_type", "summary_schema_version", "summary"]) ||
    value.summary_schema_version !== "ae_business_result_summary.v1" ||
    !value.summary ||
    typeof value.summary !== "object"
  ) {
    throw invalidBusinessSummary();
  }
  const summary = value.summary;
  if (!hasExactKeys(summary, [
    "operation_id",
    "outcome",
    "filter",
    "items",
    "next_page_available",
    "omission_reason_codes",
    "fresh",
    "decided_at",
    "source_result_hash"
  ]) || summary.outcome !== "QUERY_COMPLETED") {
    throw invalidBusinessSummary();
  }
  const operations = [
    "PROJECT.PROJECT.LIST",
    "PROJECT.PROJECT.GET",
    "BUSINESS.PROPOSAL.LIST",
    "BUSINESS.PROPOSAL.GET",
    "FINANCE.VOUCHER.LIST",
    "FINANCE.VOUCHER.GET",
    "FINANCE.PROJECT_PNL.LIST",
    "FINANCE.PROJECT_PNL.GET"
  ];
  const operationId = enumText(summary.operation_id, operations);
  const sourceResultHash = hashRef(summary.source_result_hash);
  const filter = projectTemporalFilter(summary.filter);
  const items = Array.isArray(summary.items)
    ? summary.items.map(item => projectTemporalReadItem(operationId, item))
    : null;
  const omissions = boundedStringListAllowEmpty(
    summary.omission_reason_codes, 32, 96
  );
  if (
    !operationId ||
    !sourceResultHash ||
    !filter ||
    !items ||
    !omissions ||
    items.length > 100 ||
    typeof summary.next_page_available !== "boolean" ||
    typeof summary.fresh !== "boolean"
  ) {
    throw invalidBusinessSummary();
  }
  return Object.freeze({
    resultType: "MYBEE.TEMPORAL_READ",
    schemaVersion: "ae_business_result_summary.v1",
    operationId,
    outcome: "QUERY_COMPLETED",
    filter,
    items: Object.freeze(items),
    nextPageAvailable: summary.next_page_available,
    omissionReasonCodes: Object.freeze(omissions),
    fresh: summary.fresh,
    decidedAt: optionalText(summary.decided_at),
    sourceResultHash
  });
}

function projectTemporalFilter(value) {
  if (!value || typeof value !== "object" || !hasExactKeys(value, [
    "mode", "range_start", "range_end", "status_filter"
  ])) return null;
  const mode = requiredBoundedText(value.mode, 32);
  const statusFilter = boundedStringListAllowEmpty(value.status_filter, 8, 32);
  if (!mode || !statusFilter) return null;
  return Object.freeze({
    mode,
    rangeStart: optionalText(value.range_start),
    rangeEnd: optionalText(value.range_end),
    statusFilter: Object.freeze(statusFilter)
  });
}

function projectTemporalReadItem(operationId, value) {
  if (operationId?.startsWith("BUSINESS.PROPOSAL")) {
    return projectTemporalProposalItem(value);
  }
  if (operationId?.startsWith("FINANCE.VOUCHER")) {
    return projectTemporalVoucherItem(value);
  }
  const keys = [
    "project_code", "project_name", "status", "start_date", "end_date",
    "currency", "membership_role", "authorized_as_of", "period_label",
    "freshness", "reconciliation_status", "posted_revenue",
    "posted_direct_cost", "posted_allocated_cost", "posted_operating_result"
  ];
  if (!value || typeof value !== "object" || !hasExactKeys(value, keys)) {
    throw invalidBusinessSummary();
  }
  const projectCode = requiredBoundedText(value.project_code, 128);
  const projectName = requiredBoundedText(value.project_name, 256);
  const currency = requiredBoundedText(value.currency, 16);
  if (!projectCode || !projectName || !currency) throw invalidBusinessSummary();
  const amount = item => item === null ? null : signedDecimalText(item);
  const amounts = [
    value.posted_revenue,
    value.posted_direct_cost,
    value.posted_allocated_cost,
    value.posted_operating_result
  ].map(amount);
  if (amounts.some((item, index) => item === null && [
    value.posted_revenue,
    value.posted_direct_cost,
    value.posted_allocated_cost,
    value.posted_operating_result
  ][index] !== null)) throw invalidBusinessSummary();
  return Object.freeze({
    projectCode,
    projectName,
    status: optionalText(value.status),
    startDate: optionalText(value.start_date),
    endDate: optionalText(value.end_date),
    currency: currency.toUpperCase(),
    membershipRole: optionalText(value.membership_role),
    authorizedAsOf: optionalText(value.authorized_as_of),
    periodLabel: optionalText(value.period_label),
    freshness: optionalText(value.freshness),
    reconciliationStatus: optionalText(value.reconciliation_status),
    postedRevenue: amounts[0],
    postedDirectCost: amounts[1],
    postedAllocatedCost: amounts[2],
    postedOperatingResult: amounts[3]
  });
}

function projectTemporalProposalItem(value) {
  const keys = [
    "resource_kind", "reference_no", "revision_no", "title", "state",
    "project_codes", "amount", "currency", "submitted_at", "decided_at",
    "content", "attachment_count"
  ];
  if (!value || typeof value !== "object" || !hasExactKeys(value, keys)) {
    throw invalidBusinessSummary();
  }
  const referenceNo = requiredBoundedText(value.reference_no, 128);
  const title = requiredBoundedText(value.title, 512);
  const state = requiredBoundedText(value.state, 32);
  const submittedAt = requiredBoundedText(value.submitted_at, 64);
  const projectCodes = boundedStringListAllowEmpty(value.project_codes, 32, 128);
  const amount = signedDecimalText(value.amount);
  const currency = requiredBoundedText(value.currency, 16);
  if (
    value.resource_kind !== "BUSINESS_PROPOSAL" ||
    !referenceNo ||
    !title ||
    !state ||
    !submittedAt ||
    !projectCodes ||
    !amount ||
    !currency ||
    !Number.isInteger(value.revision_no) ||
    value.revision_no < 1 ||
    (value.attachment_count !== null &&
      (!Number.isInteger(value.attachment_count) || value.attachment_count < 0))
  ) {
    throw invalidBusinessSummary();
  }
  return Object.freeze({
    resourceKind: "BUSINESS_PROPOSAL",
    referenceNo,
    revisionNo: value.revision_no,
    title,
    state,
    projectCodes: Object.freeze(projectCodes),
    amount,
    currency: currency.toUpperCase(),
    submittedAt,
    decidedAt: optionalText(value.decided_at),
    content: optionalText(value.content),
    attachmentCount: value.attachment_count
  });
}

function projectTemporalVoucherItem(value) {
  const keys = [
    "resource_kind", "reference_no", "revision_no", "state", "project_code",
    "recognition_date", "currency", "total_debit", "total_credit",
    "submitted_at", "decided_at", "journal_no", "line_count"
  ];
  if (!value || typeof value !== "object" || !hasExactKeys(value, keys)) {
    throw invalidBusinessSummary();
  }
  const referenceNo = requiredBoundedText(value.reference_no, 128);
  const state = requiredBoundedText(value.state, 32);
  const projectCode = requiredBoundedText(value.project_code, 128);
  const recognitionDate = requiredBoundedText(value.recognition_date, 32);
  const submittedAt = requiredBoundedText(value.submitted_at, 64);
  const currency = requiredBoundedText(value.currency, 16);
  const totalDebit = signedDecimalText(value.total_debit);
  const totalCredit = signedDecimalText(value.total_credit);
  if (
    value.resource_kind !== "VOUCHER" ||
    !referenceNo ||
    !state ||
    !projectCode ||
    !recognitionDate ||
    !submittedAt ||
    !currency ||
    !totalDebit ||
    !totalCredit ||
    !Number.isInteger(value.revision_no) ||
    value.revision_no < 1 ||
    !Number.isInteger(value.line_count) ||
    value.line_count < 0
  ) {
    throw invalidBusinessSummary();
  }
  return Object.freeze({
    resourceKind: "VOUCHER",
    referenceNo,
    revisionNo: value.revision_no,
    state,
    projectCode,
    recognitionDate,
    currency: currency.toUpperCase(),
    totalDebit,
    totalCredit,
    submittedAt,
    decidedAt: optionalText(value.decided_at),
    journalNo: optionalText(value.journal_no),
    lineCount: value.line_count
  });
}

function projectProjectPnlSummary(value) {
  if (
    !hasExactKeys(value, ["result_type", "summary_schema_version", "summary"]) ||
    value.summary_schema_version !== "ae_business_result_summary.v1" ||
    !value.summary ||
    typeof value.summary !== "object"
  ) {
    throw invalidBusinessSummary();
  }
  const summary = value.summary;
  if (!hasExactKeys(summary, [
    "outcome",
    "project_code",
    "fiscal_year",
    "period_no",
    "functional_currency",
    "posted_revenue",
    "posted_direct_cost",
    "posted_allocated_cost",
    "posted_operating_result",
    "reconciliation_status",
    "freshness_status",
    "projection_version",
    "projection_hash",
    "direct_source_pool_count"
  ]) || summary.outcome !== "RECONCILED_AND_VERIFIED") {
    throw invalidBusinessSummary();
  }
  const projectCode = requiredBoundedText(summary.project_code, 128);
  const functionalCurrency = requiredBoundedText(summary.functional_currency, 16);
  const reconciliationStatus = requiredBoundedText(
    summary.reconciliation_status,
    32
  );
  const freshnessStatus = requiredBoundedText(summary.freshness_status, 32);
  const projectionHash = hashRef(summary.projection_hash);
  const amounts = [
    summary.posted_revenue,
    summary.posted_direct_cost,
    summary.posted_allocated_cost,
    summary.posted_operating_result
  ].map(signedDecimalText);
  const positiveIntegers = [
    summary.fiscal_year,
    summary.period_no,
    summary.projection_version,
    summary.direct_source_pool_count
  ];
  if (
    !projectCode ||
    !functionalCurrency ||
    !reconciliationStatus ||
    !freshnessStatus ||
    !projectionHash ||
    amounts.some(item => item === null) ||
    positiveIntegers.some(item => !Number.isInteger(item) || item < 1)
  ) {
    throw invalidBusinessSummary();
  }
  return Object.freeze({
    resultType: "FINANCE.PROJECT_PNL",
    schemaVersion: "ae_business_result_summary.v1",
    outcome: "RECONCILED_AND_VERIFIED",
    projectCode,
    fiscalYear: summary.fiscal_year,
    periodNo: summary.period_no,
    functionalCurrency: functionalCurrency.toUpperCase(),
    postedRevenue: amounts[0],
    postedDirectCost: amounts[1],
    postedAllocatedCost: amounts[2],
    postedOperatingResult: amounts[3],
    reconciliationStatus,
    freshnessStatus,
    projectionVersion: summary.projection_version,
    projectionHash,
    directSourcePoolCount: summary.direct_source_pool_count
  });
}

function projectProjectAllocationSummary(value) {
  if (
    !hasExactKeys(value, ["result_type", "summary_schema_version", "summary"]) ||
    value.summary_schema_version !== "ae_business_result_summary.v1" ||
    !value.summary ||
    typeof value.summary !== "object"
  ) {
    throw invalidBusinessSummary();
  }
  const summary = value.summary;
  if (!hasExactKeys(summary, [
    "outcome",
    "journal_ref",
    "source_pool_ref",
    "source_pool_hash",
    "allocation_batch_ref",
    "allocation_reconciliation_hash",
    "pnl_refresh_hash",
    "project_projections"
  ]) || summary.outcome !== "ALLOCATED_AND_VERIFIED") {
    throw invalidBusinessSummary();
  }
  const journalRef = requiredBoundedText(summary.journal_ref, 256);
  const sourcePoolRef = requiredBoundedText(summary.source_pool_ref, 256);
  const sourcePoolHash = hashRef(summary.source_pool_hash);
  const allocationBatchRef = requiredBoundedText(summary.allocation_batch_ref, 256);
  const allocationReconciliationHash = hashRef(
    summary.allocation_reconciliation_hash
  );
  const pnlRefreshHash = hashRef(summary.pnl_refresh_hash);
  const projectProjections = Array.isArray(summary.project_projections)
    ? summary.project_projections.map(projectProjectProjection)
    : [];
  const projectCodes = projectProjections.map(item => item.projectCode);
  if (
    !journalRef ||
    !sourcePoolRef ||
    !sourcePoolHash ||
    !allocationBatchRef ||
    !allocationReconciliationHash ||
    !pnlRefreshHash ||
    projectProjections.length === 0 ||
    projectCodes.some((code, index) => index > 0 && code <= projectCodes[index - 1])
  ) {
    throw invalidBusinessSummary();
  }
  return Object.freeze({
    resultType: "FINANCE.PROJECT_ALLOCATION",
    schemaVersion: "ae_business_result_summary.v1",
    outcome: "ALLOCATED_AND_VERIFIED",
    journalRef,
    sourcePoolRef,
    sourcePoolHash,
    allocationBatchRef,
    allocationReconciliationHash,
    pnlRefreshHash,
    projectProjections: Object.freeze(projectProjections)
  });
}

function projectProjectProjection(value) {
  if (!value || typeof value !== "object" || !hasExactKeys(value, [
    "project_code",
    "projection_id",
    "projection_version",
    "projection_hash",
    "reconciliation_status",
    "freshness_status",
    "data_classification"
  ])) {
    throw invalidBusinessSummary();
  }
  const projectCode = requiredBoundedText(value.project_code, 128);
  const projectionId = requiredBoundedText(value.projection_id, 64);
  const projectionVersion = value.projection_version;
  const projectionHash = hashRef(value.projection_hash);
  const reconciliationStatus = requiredBoundedText(
    value.reconciliation_status,
    32
  );
  const freshnessStatus = requiredBoundedText(value.freshness_status, 32);
  const dataClassification = requiredBoundedText(value.data_classification, 64);
  if (
    !projectCode ||
    !projectionId ||
    !Number.isInteger(projectionVersion) ||
    projectionVersion < 1 ||
    !projectionHash ||
    !reconciliationStatus ||
    !freshnessStatus ||
    !dataClassification
  ) {
    throw invalidBusinessSummary();
  }
  return Object.freeze({
    projectCode,
    projectionId,
    projectionVersion,
    projectionHash,
    reconciliationStatus,
    freshnessStatus,
    dataClassification
  });
}

function mockProjection(interactionId) {
  return {
    schema_version: "ae_interaction_agent_result.v1",
    interaction_id: requiredText(interactionId, "interactionId"),
    workspace_id: "workspace-local",
    agent_execution_id: "agent-execution-local",
    execution_state: "SUCCEEDED",
    execution_phase: "FINALIZE",
    terminal: true,
    result: {
      result_ref: "AE:AGENT_RESULT:result-local",
      result_hash: `sha256:${"a".repeat(64)}`,
      status: "SUCCEEDED",
      business_refs: [],
      external_refs: [],
      artifact_refs: [],
      warnings: [],
      business_summary: null,
      delivery: {
        state: "ACKNOWLEDGED",
        workspace_activity_ref: "AE:WORKSPACE_ACTIVITY:activity-local"
      }
    },
    updated_at: "2026-10-26T00:00:00Z",
    completed_at: "2026-10-26T00:00:00Z"
  };
}

async function readJson(response) {
  try {
    const value = await response.json();
    return value && typeof value === "object" ? value : {};
  } catch {
    return {};
  }
}

function stringList(value) {
  return Array.isArray(value)
    ? value.filter(item => typeof item === "string" && item.trim())
    : [];
}

function boundedStringList(value, maximumItems, maximumLength) {
  if (!Array.isArray(value) || value.length < 1 || value.length > maximumItems) {
    return [];
  }
  const items = value.map(item => requiredBoundedText(item, maximumLength));
  if (items.some(item => item === null) || new Set(items).size !== items.length) {
    return [];
  }
  return items;
}

function boundedStringListAllowEmpty(value, maximumItems, maximumLength) {
  if (!Array.isArray(value) || value.length > maximumItems) return null;
  const items = value.map(item => requiredBoundedText(item, maximumLength));
  if (items.some(item => item === null) || new Set(items).size !== items.length) {
    return null;
  }
  return items;
}

function requiredBoundedText(value, maximum) {
  const normalized = optionalText(value);
  return normalized && normalized.length <= maximum ? normalized : null;
}

function enumText(value, allowed) {
  const normalized = requiredBoundedText(value, 64)?.toUpperCase();
  return normalized && allowed.includes(normalized) ? normalized : null;
}

function decimalText(value) {
  const normalized = requiredBoundedText(value, 64);
  return normalized && /^(?:0|[1-9][0-9]*)(?:\.[0-9]{2})$/.test(normalized)
    ? normalized
    : null;
}

function signedDecimalText(value) {
  const normalized = requiredBoundedText(value, 64);
  return normalized && /^-?(?:0|[1-9][0-9]*)\.[0-9]{4}$/.test(normalized)
    ? normalized
    : null;
}

function hashRef(value) {
  const normalized = requiredBoundedText(value, 71);
  return normalized && /^sha256:[a-fA-F0-9]{64}$/.test(normalized)
    ? normalized.toLowerCase()
    : null;
}

function hasExactKeys(value, expected) {
  const keys = Object.keys(value).sort();
  return keys.length === expected.length &&
    keys.every((key, index) => key === [...expected].sort()[index]);
}

function invalidBusinessSummary() {
  return new InteractionAgentResultClientError(
    "Business result summary is invalid.",
    { status: "BUSINESS_RESULT_SUMMARY_INVALID" }
  );
}

function optionalText(value) {
  return typeof value === "string" && value.trim() ? value.trim() : null;
}

function requiredText(value, name) {
  const normalized = optionalText(value);
  if (!normalized) {
    throw new InteractionAgentResultClientError(`${name} is required.`, {
      status: "INTERACTION_AGENT_RESULT_IDENTITY_INVALID"
    });
  }
  return normalized;
}
