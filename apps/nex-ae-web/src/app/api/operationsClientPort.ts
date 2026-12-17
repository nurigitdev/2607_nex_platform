export interface OperationsServiceProjection {
  readonly serviceId: string;
  readonly healthStatus: string;
  readonly readinessStatus: string;
  readonly version: string | null;
}

export interface OperationsSummaryProjection {
  readonly overallStatus: string;
  readonly services: readonly OperationsServiceProjection[];
  readonly runtime: Readonly<{
    databaseStatus: string;
    agentRuntimeStatus: string;
    providerRouteStatus: string;
  }>;
  readonly routes: readonly Readonly<{ routeId: string; method: string; path: string }>[];
}

export const OWNER_SERVICE_IDS = Object.freeze([
  "nex-oa", "nex-ag", "nex-ae-api", "nex-cx", "nex-mo", "nex-wc", "nex-eos", "nex-wa",
] as const);

export interface OperationsLogQuery {
  readonly serviceIds: readonly string[];
  readonly severity?: string | null;
  readonly eventCode?: string | null;
  readonly query?: string | null;
  readonly correlationType?: "trace_id" | "request_id" | "job_id" | null;
  readonly correlationValue?: string | null;
  readonly since: string;
  readonly until: string;
  readonly cursor?: string | null;
  readonly limit?: number;
}

export interface OperationsLogEntry {
  readonly logId: string;
  readonly observedAt: string;
  readonly severity: string;
  readonly serviceId: string;
  readonly loggerName: string;
  readonly message: string;
  readonly eventCode: string | null;
  readonly operation: string | null;
  readonly outcome: string | null;
  readonly tenantAttribution: string | null;
  readonly traceId: string | null;
  readonly requestId: string | null;
  readonly jobId: string | null;
}

export interface OperationsLogPage {
  readonly projectionStatus: string;
  readonly logs: readonly OperationsLogEntry[];
  readonly sourceStatuses: Readonly<Record<string, Readonly<{ status: string; errorCode: string | null; retryable: boolean }>>>;
  readonly nextCursor: string | null;
}

export interface OperationsObservabilityProjection {
  readonly status: string;
  readonly slos: readonly Readonly<Record<string, unknown>>[];
  readonly alerts: readonly Readonly<Record<string, unknown>>[];
  readonly incidents: readonly Readonly<Record<string, unknown>>[];
}

export interface OperationsRetentionProjection {
  readonly projectionStatus: string;
  readonly sourceStatuses: Readonly<Record<string, Readonly<Record<string, unknown>>>>;
  readonly totalCandidateCount: number;
  readonly history: readonly Readonly<Record<string, unknown>>[];
}

export interface OperationsDiagnosticSessionProjection {
  readonly projectionStatus: string;
  readonly evidenceMode: string;
  readonly sessions: readonly Readonly<{
    sessionId: string;
    mode: string;
    createdAt: string | null;
    retentionDays: number | null;
    rawContentPresent: boolean;
    integrityStatus: string;
    manifestDigest: string | null;
    evidenceFileCount: number;
    evidenceSizeBytes: number;
  }>[];
}

export interface OperationsClientPort {
  readonly clientMode: "mock" | "fetch";
  readonly getSummary: () => Promise<OperationsSummaryProjection>;
  readonly searchLogs: (query: OperationsLogQuery) => Promise<OperationsLogPage>;
  readonly getLogDetail: (serviceId: string, logId: string) => Promise<OperationsLogEntry>;
  readonly getObservability: () => Promise<OperationsObservabilityProjection>;
  readonly getRetention: (serviceId?: string | null) => Promise<OperationsRetentionProjection>;
  readonly getDiagnosticSessions: () => Promise<OperationsDiagnosticSessionProjection>;
  readonly acknowledgeAlert: (alertId: string, operatorRefHash: string) => Promise<void>;
  readonly suppressAlert: (alertId: string, durationSeconds: number, reasonCode: string) => Promise<void>;
  readonly purgeLogs: (serviceId: string, payload: Readonly<Record<string, unknown>>) => Promise<void>;
}

export class OperationsClientError extends Error {
  readonly status: string;
  readonly statusCode: number | null;
  readonly retryable: boolean;

  constructor(message: string, status = "OPERATIONS_REQUEST_FAILED", statusCode: number | null = null, retryable = false) {
    super(message);
    this.name = "OperationsClientError";
    this.status = status;
    this.statusCode = statusCode;
    this.retryable = retryable;
  }
}

export function createOperationsClient({
  mode,
  baseUrl = "",
  fetchImpl,
  summary = defaultMockSummary(),
}: {
  readonly mode: "mock" | "fetch";
  readonly baseUrl?: string;
  readonly fetchImpl?: typeof globalThis.fetch;
  readonly summary?: unknown;
}): OperationsClientPort {
  if (mode === "mock") {
    return createMockOperationsClient(summary);
  }
  if (typeof fetchImpl !== "function") throw new OperationsClientError("Fetch is unavailable.", "FETCH_UNAVAILABLE");
  const request = async (path: string, init?: RequestInit) => {
    let response: Response;
    try {
      response = await fetchImpl(`${baseUrl}${path}`, {
        ...init,
        credentials: "include",
        headers: { Accept: "application/json", "Content-Type": "application/json", ...init?.headers },
      });
    } catch {
      throw new OperationsClientError("운영 정보를 불러오지 못했습니다.", "NETWORK_ERROR", null, true);
    }
    const payload = await readJson(response);
    if (!response.ok) {
      throw new OperationsClientError(
        response.status === 403 ? "운영 화면에 접근할 권한이 없습니다." : "운영 정보를 불러오지 못했습니다.",
        safeCode(payload.error_code),
        response.status,
        Boolean(payload.retryable || response.status >= 500),
      );
    }
    return payload;
  };
  const client: OperationsClientPort = Object.freeze({
    clientMode: "fetch" as const,
    async getSummary() {
      return projectOperationsSummary(await request("/api/v1/web/operations/summary"));
    },
    async searchLogs(query: OperationsLogQuery) {
      const params = operationsLogSearchParams(query);
      return projectOperationsLogPage(await request(`/api/v1/administration/platform/operations/logs?${params}`));
    },
    async getLogDetail(serviceId: string, logId: string) {
      admittedOwnerServiceId(serviceId);
      const payload = await request(`/api/v1/administration/platform/operations/logs/${segment(logId)}?service_id=${segment(serviceId)}`);
      return projectOperationsLogEntry(isObject(payload.log) ? payload.log : isObject(payload.item) ? payload.item : payload);
    },
    async getObservability() {
      return projectOperationsObservability(await request("/api/v1/administration/platform/operations/observability/dashboard"));
    },
    async getRetention(serviceId: string | null = null) {
      if (serviceId) admittedOwnerServiceId(serviceId);
      const suffix = serviceId ? `?service_id=${segment(serviceId)}` : "";
      const [dryRun, history] = await Promise.all([
        request(`/api/v1/administration/platform/operations/logs/retention/dry-run${suffix}`),
        request(`/api/v1/administration/platform/operations/logs/retention/history${suffix}`),
      ]);
      return projectOperationsRetention(dryRun, history);
    },
    async getDiagnosticSessions() {
      return projectDiagnosticSessions(await request("/api/v1/administration/platform/operations/diagnostic-sessions"));
    },
    async acknowledgeAlert(alertId: string, operatorRefHash: string) {
      await request(`/api/v1/administration/platform/operations/observability/alerts/${segment(alertId)}/acknowledge`, { method: "POST", body: JSON.stringify({ operator_ref_hash: operatorRefHash }) });
    },
    async suppressAlert(alertId: string, durationSeconds: number, reasonCode: string) {
      await request(`/api/v1/administration/platform/operations/observability/alerts/${segment(alertId)}/suppress`, { method: "POST", body: JSON.stringify({ duration_seconds: durationSeconds, reason_code: reasonCode }) });
    },
    async purgeLogs(serviceId: string, payload: Readonly<Record<string, unknown>>) {
      admittedOwnerServiceId(serviceId);
      await request(`/api/v1/administration/platform/operations/logs/retention/${segment(serviceId)}/purge`, { method: "POST", body: JSON.stringify(payload) });
    },
  });
  return client;
}

export function projectOperationsSummary(value: unknown): OperationsSummaryProjection {
  if (!isObject(value) || value.operations_summary_schema_version !== "ae_web_operations_summary.v1" || !Array.isArray(value.services)) {
    throw new OperationsClientError("운영 정보 응답이 올바르지 않습니다.", "OPERATIONS_RESPONSE_INVALID");
  }
  const runtime = isObject(value.runtime) ? value.runtime : {};
  const routes = Array.isArray(value.safe_routes) ? value.safe_routes : [];
  return Object.freeze({
    overallStatus: safeCode(value.overall_status, "UNKNOWN"),
    services: Object.freeze(value.services.map(projectService)),
    runtime: Object.freeze({
      databaseStatus: safeCode(runtime.database_status, "UNKNOWN"),
      agentRuntimeStatus: safeCode(runtime.agent_runtime_status, "UNKNOWN"),
      providerRouteStatus: safeCode(runtime.provider_route_status, "UNKNOWN"),
    }),
    routes: Object.freeze(routes.map(projectRoute)),
  });
}

export function projectOperationsLogPage(value: unknown): OperationsLogPage {
  if (!isObject(value) || !Array.isArray(value.logs) || !isObject(value.source_statuses)) {
    throw new OperationsClientError("운영 로그 응답이 올바르지 않습니다.", "OPERATIONS_LOG_RESPONSE_INVALID");
  }
  const pagination = isObject(value.pagination) ? value.pagination : {};
  const sourceStatuses = Object.fromEntries(Object.entries(value.source_statuses).map(([serviceId, status]) => {
    admittedOwnerServiceId(serviceId);
    if (!isObject(status)) throw new OperationsClientError("로그 source 상태가 올바르지 않습니다.", "OPERATIONS_SOURCE_STATUS_INVALID");
    return [serviceId, Object.freeze({
      status: safeCode(status.status, "UNKNOWN"),
      errorCode: optionalCode(status.error_code),
      retryable: status.retryable === true,
    })];
  }));
  return Object.freeze({
    projectionStatus: safeCode(value.projection_status, "UNKNOWN"),
    logs: Object.freeze(value.logs.map(projectOperationsLogEntry)),
    sourceStatuses: Object.freeze(sourceStatuses),
    nextCursor: optionalText(pagination.next_cursor),
  });
}

export function projectOperationsLogEntry(value: unknown): OperationsLogEntry {
  if (!isObject(value)) throw new OperationsClientError("운영 로그 항목이 올바르지 않습니다.", "OPERATIONS_LOG_INVALID");
  const attributes = isObject(value.attributes) ? value.attributes : {};
  return Object.freeze({
    logId: requiredRef(value.log_id, "log_id"),
    observedAt: requiredTimestamp(value.observed_at, "observed_at"),
    severity: safeCode(value.severity, "UNKNOWN"),
    serviceId: admittedOwnerServiceId(requiredRef(value.service_id, "service_id")),
    loggerName: boundedText(value.logger_name, "logger_name", 160),
    message: boundedText(value.message, "message", 500),
    eventCode: optionalCode(attributes.event_code),
    operation: optionalCode(attributes.operation),
    outcome: optionalCode(attributes.outcome),
    tenantAttribution: optionalCode(attributes.tenant_attribution_class),
    traceId: optionalRef(value.trace_id),
    requestId: optionalRef(value.request_id),
    jobId: optionalRef(value.job_id),
  });
}

export function projectOperationsObservability(value: unknown): OperationsObservabilityProjection {
  if (!isObject(value) || !Array.isArray(value.slo_evaluations) || !Array.isArray(value.alerts)) {
    throw new OperationsClientError("SLO와 Alert 응답이 올바르지 않습니다.", "OPERATIONS_OBSERVABILITY_INVALID");
  }
  const alerts = value.alerts.filter(isObject).map(item => safeRecord(item, [
    "alert_id", "policy_id", "service_id", "state", "severity", "safe_message",
    "incident_ref", "operator_review_case_id", "created_at", "updated_at",
  ]));
  const incidents = alerts.filter(item => typeof item.incident_ref === "string" || typeof item.operator_review_case_id === "string");
  return Object.freeze({
    status: safeCode(value.status, "UNKNOWN"),
    slos: Object.freeze(value.slo_evaluations.filter(isObject).map(item => safeRecord(item, [
      "policy_id", "service_id", "status", "observed_at", "target", "current_value",
    ]))),
    alerts: Object.freeze(alerts),
    incidents: Object.freeze(incidents),
  });
}

export function projectOperationsRetention(dryRun: unknown, history: unknown): OperationsRetentionProjection {
  if (!isObject(dryRun) || !isObject(history) || !isObject(dryRun.source_statuses)) {
    throw new OperationsClientError("로그 보존 응답이 올바르지 않습니다.", "OPERATIONS_RETENTION_INVALID");
  }
  const summary = isObject(dryRun.summary) ? dryRun.summary : {};
  const entries = Array.isArray(history.retention_history) ? history.retention_history.filter(isObject) : [];
  return Object.freeze({
    projectionStatus: safeCode(dryRun.projection_status, "UNKNOWN"),
    sourceStatuses: Object.freeze(Object.fromEntries(Object.entries(dryRun.source_statuses).map(([key, item]) => [admittedOwnerServiceId(key), isObject(item) ? safeRecord(item, ["status", "candidate_count", "deleted_count", "error_code", "retryable"]) : Object.freeze({})]))),
    totalCandidateCount: safeNonNegativeInteger(summary.total_candidate_count),
    history: Object.freeze(entries.map(item => safeRecord(item, [
      "service_id", "execution_id", "mode", "execution_status", "candidate_count",
      "deleted_count", "recorded_at", "retention_days", "retention_cutoff",
    ]))),
  });
}

export function projectDiagnosticSessions(value: unknown): OperationsDiagnosticSessionProjection {
  if (!isObject(value) || value.projection_schema_version !== "ae_platform_diagnostic_sessions.v1" || !Array.isArray(value.sessions)) {
    throw new OperationsClientError("진단 증적 세션 응답이 올바르지 않습니다.", "OPERATIONS_DIAGNOSTIC_INVALID");
  }
  return Object.freeze({
    projectionStatus: safeCode(value.projection_status, "UNKNOWN"),
    evidenceMode: safeCode(value.evidence_mode, "OFF"),
    sessions: Object.freeze(value.sessions.map(item => {
      if (!isObject(item)) throw new OperationsClientError("진단 증적 세션이 올바르지 않습니다.", "OPERATIONS_DIAGNOSTIC_INVALID");
      return Object.freeze({
        sessionId: requiredRef(item.session_id, "session_id"),
        mode: safeCode(item.mode, "OFF"),
        createdAt: optionalTimestamp(item.created_at),
        retentionDays: optionalNonNegativeInteger(item.retention_days),
        rawContentPresent: item.raw_content_present === true,
        integrityStatus: safeCode(item.integrity_status, "UNKNOWN"),
        manifestDigest: optionalDigest(item.manifest_digest),
        evidenceFileCount: safeNonNegativeInteger(item.evidence_file_count),
        evidenceSizeBytes: safeNonNegativeInteger(item.evidence_size_bytes),
      });
    })),
  });
}

function operationsLogSearchParams(query: OperationsLogQuery) {
  if (!query.correlationType && query.serviceIds.length === 0) {
    throw new OperationsClientError("일반 기간 검색에는 서비스 선택이 필요합니다.", "OPERATIONS_SERVICE_SELECTION_REQUIRED");
  }
  const params = new URLSearchParams();
  if (query.serviceIds.length) {
    const serviceIds = [...new Set(query.serviceIds.map(admittedOwnerServiceId))];
    params.set("service_ids", serviceIds.join(","));
  }
  params.set("since", requiredTimestamp(query.since, "since"));
  params.set("until", requiredTimestamp(query.until, "until"));
  params.set("limit", String(Math.min(500, Math.max(1, query.limit ?? 100))));
  if (query.severity) params.set("severity", safeCode(query.severity));
  if (query.eventCode) params.set("event_code", boundedText(query.eventCode, "event_code", 128));
  else if (query.query) params.set("q", boundedText(query.query, "q", 128));
  if (query.correlationType && query.correlationValue) params.set(query.correlationType, requiredRef(query.correlationValue, query.correlationType));
  if (query.cursor) params.set("cursor", boundedText(query.cursor, "cursor", 2048));
  return params.toString();
}

function createMockOperationsClient(summary: unknown): OperationsClientPort {
  const now = new Date().toISOString();
  return Object.freeze({
    clientMode: "mock" as const,
    async getSummary() { return projectOperationsSummary(summary); },
    async searchLogs() { return Object.freeze({ projectionStatus: "READY", logs: Object.freeze([]), sourceStatuses: Object.freeze({}), nextCursor: null }); },
    async getLogDetail() { throw new OperationsClientError("운영 로그를 찾을 수 없습니다.", "OPERATIONS_LOG_NOT_FOUND", 404); },
    async getObservability() { return Object.freeze({ status: "HEALTHY", slos: Object.freeze([]), alerts: Object.freeze([]), incidents: Object.freeze([]) }); },
    async getRetention() { return Object.freeze({ projectionStatus: "READY", sourceStatuses: Object.freeze({}), totalCandidateCount: 0, history: Object.freeze([]) }); },
    async getDiagnosticSessions() { return Object.freeze({ projectionStatus: "READY", evidenceMode: "METADATA", sessions: Object.freeze([{ sessionId: "local", mode: "METADATA", createdAt: now, retentionDays: 7, rawContentPresent: false, integrityStatus: "MANIFEST_AVAILABLE", manifestDigest: null, evidenceFileCount: 0, evidenceSizeBytes: 0 }]) }); },
    async acknowledgeAlert() {}, async suppressAlert() {}, async purgeLogs() {},
  });
}

function projectService(value: unknown): OperationsServiceProjection {
  if (!isObject(value)) throw new OperationsClientError("서비스 운영 정보가 올바르지 않습니다.", "OPERATIONS_SERVICE_INVALID");
  return Object.freeze({
    serviceId: requiredRef(value.service_id, "service_id"),
    healthStatus: safeCode(value.health_status, "UNKNOWN"),
    readinessStatus: safeCode(value.readiness_status, "UNKNOWN"),
    version: safeVersion(value.version),
  });
}

function projectRoute(value: unknown) {
  if (!isObject(value)) throw new OperationsClientError("운영 경로 정보가 올바르지 않습니다.", "OPERATIONS_ROUTE_INVALID");
  const path = requiredText(value.path, "path");
  if (!path.startsWith("/api/v1/")) throw new OperationsClientError("운영 경로가 안전하지 않습니다.", "OPERATIONS_ROUTE_UNSAFE");
  return Object.freeze({ routeId: requiredRef(value.route_id, "route_id"), method: safeCode(value.method, "GET"), path });
}

function defaultMockSummary() {
  return {
    operations_summary_schema_version: "ae_web_operations_summary.v1",
    overall_status: "READY",
    services: [{ service_id: "nex-ae-api", health_status: "HEALTHY", readiness_status: "READY", version: null }],
    runtime: { database_status: "AVAILABLE", agent_runtime_status: "AVAILABLE", provider_route_status: "CONFIGURED" },
    safe_routes: [{ route_id: "ae-web-operations-summary", method: "GET", path: "/api/v1/web/operations/summary" }],
  };
}

function requiredRef(value: unknown, field: string) {
  const normalized = requiredText(value, field);
  if (!/^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$/.test(normalized)) throw new OperationsClientError(`${field} 값이 올바르지 않습니다.`, "OPERATIONS_REF_INVALID");
  return normalized;
}

function requiredText(value: unknown, field: string) {
  if (typeof value !== "string" || !value.trim()) throw new OperationsClientError(`${field} 값이 필요합니다.`, "OPERATIONS_RESPONSE_INVALID");
  return value.trim();
}

function boundedText(value: unknown, field: string, maximum: number) {
  const normalized = requiredText(value, field);
  if (normalized.length > maximum) throw new OperationsClientError(`${field} 값이 너무 깁니다.`, "OPERATIONS_RESPONSE_INVALID");
  return normalized;
}

function admittedOwnerServiceId(value: string) {
  const normalized = value.trim().toLowerCase();
  if (!(OWNER_SERVICE_IDS as readonly string[]).includes(normalized)) {
    throw new OperationsClientError("허용되지 않은 owner service입니다.", "OPERATIONS_OWNER_INVALID");
  }
  return normalized;
}

function requiredTimestamp(value: unknown, field: string) {
  const normalized = requiredText(value, field);
  const parsed = Date.parse(normalized);
  if (!Number.isFinite(parsed) || !/(?:Z|[+-]\d{2}:\d{2})$/.test(normalized)) {
    throw new OperationsClientError(`${field} 시간이 올바르지 않습니다.`, "OPERATIONS_TIMESTAMP_INVALID");
  }
  return normalized;
}

function optionalTimestamp(value: unknown) {
  if (typeof value !== "string" || !value.trim()) return null;
  return requiredTimestamp(value, "timestamp");
}

function optionalText(value: unknown) {
  return typeof value === "string" && value.trim() ? value.trim() : null;
}

function optionalCode(value: unknown) {
  const candidate = typeof value === "string" ? value.trim() : "";
  return /^[A-Za-z][A-Za-z0-9_.:-]{0,127}$/.test(candidate) ? candidate : null;
}

function optionalRef(value: unknown) {
  const candidate = typeof value === "string" ? value.trim() : "";
  return /^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$/.test(candidate) ? candidate : null;
}

function safeRecord(value: Readonly<Record<string, unknown>>, fields: readonly string[]) {
  return Object.freeze(Object.fromEntries(fields.flatMap(field => {
    const selected = value[field];
    return typeof selected === "string" || typeof selected === "number" || typeof selected === "boolean"
      ? [[field, selected] as const]
      : [];
  })));
}

function optionalDigest(value: unknown) {
  const candidate = typeof value === "string" ? value.trim() : "";
  return /^(?:sha256:)?[0-9a-f]{64}$/.test(candidate) ? candidate : null;
}

function safeNonNegativeInteger(value: unknown) {
  return typeof value === "number" && Number.isInteger(value) && value >= 0 ? value : 0;
}

function optionalNonNegativeInteger(value: unknown) {
  return value == null ? null : safeNonNegativeInteger(value);
}

function segment(value: string) {
  return encodeURIComponent(requiredRef(value, "identifier"));
}

function safeVersion(value: unknown) {
  if (typeof value !== "string" || !value.trim()) return null;
  const normalized = value.trim();
  return normalized.length <= 48 && !/[\\/:@]/.test(normalized) ? normalized : null;
}

function safeCode(value: unknown, fallback = "OPERATIONS_REQUEST_FAILED") {
  const candidate = typeof value === "string" ? value.trim().toUpperCase() : "";
  return /^[A-Z][A-Z0-9_.-]{0,95}$/.test(candidate) ? candidate : fallback;
}

function isObject(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === "object" && !Array.isArray(value);
}

async function readJson(response: Response): Promise<Record<string, unknown>> {
  try {
    const value: unknown = await response.json();
    return isObject(value) ? value : {};
  } catch {
    return {};
  }
}
