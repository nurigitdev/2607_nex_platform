export interface AdministrationCapabilities {
  readonly tenantId: string;
  readonly platformTenantAdmin: boolean;
  readonly platformObserve: boolean;
  readonly platformControl: boolean;
  readonly tenantIdentityAdmin: boolean;
  readonly tenantAuthorizationAdmin: boolean;
  readonly tenantAuthorizationRead: boolean;
  readonly tenantOrganizationRead: boolean;
  readonly tenantOrganizationAdmin: boolean;
  readonly tenantAuditRead: boolean;
  readonly tenantObserve: boolean;
}

export interface TenantObservabilityQuery {
  readonly windowHours?: 24 | 72 | 168;
  readonly cursor?: string | null;
  readonly limit?: number;
}

export interface AdministrationClientPort {
  readonly clientMode: "mock" | "fetch";
  readonly getCapabilities: () => Promise<AdministrationCapabilities>;
  readonly provisionTenant: (payload: Readonly<Record<string, unknown>>) => Promise<Record<string, unknown>>;
  readonly transitionTenant: (tenantId: string, payload: Readonly<Record<string, unknown>>) => Promise<Record<string, unknown>>;
  readonly createUser: (tenantId: string, payload: Readonly<Record<string, unknown>>) => Promise<Record<string, unknown>>;
  readonly getUser: (tenantId: string, subjectId: string) => Promise<Record<string, unknown>>;
  readonly updateUser: (tenantId: string, subjectId: string, payload: Readonly<Record<string, unknown>>) => Promise<Record<string, unknown>>;
  readonly transitionUser: (tenantId: string, subjectId: string, payload: Readonly<Record<string, unknown>>) => Promise<Record<string, unknown>>;
  readonly getEmployeeProfile: (tenantId: string, subjectId: string) => Promise<Record<string, unknown>>;
  readonly updateEmployeeProfile: (tenantId: string, subjectId: string, payload: Readonly<Record<string, unknown>>) => Promise<Record<string, unknown>>;
  readonly getAuthorization: (tenantId: string) => Promise<Record<string, unknown>>;
  readonly upsertRole: (tenantId: string, roleId: string, payload: Readonly<Record<string, unknown>>) => Promise<Record<string, unknown>>;
  readonly upsertGroup: (tenantId: string, groupId: string, payload: Readonly<Record<string, unknown>>) => Promise<Record<string, unknown>>;
  readonly getOrganization: (tenantId: string) => Promise<Record<string, unknown>>;
  readonly createOrgUnit: (tenantId: string, payload: Readonly<Record<string, unknown>>) => Promise<Record<string, unknown>>;
  readonly reviseOrgUnit: (tenantId: string, orgUnitId: string, payload: Readonly<Record<string, unknown>>) => Promise<Record<string, unknown>>;
  readonly createPosition: (tenantId: string, payload: Readonly<Record<string, unknown>>) => Promise<Record<string, unknown>>;
  readonly assignOrganizationMembership: (tenantId: string, payload: Readonly<Record<string, unknown>>) => Promise<Record<string, unknown>>;
  readonly transitionOrganizationMembership: (tenantId: string, membershipId: string, payload: Readonly<Record<string, unknown>>) => Promise<Record<string, unknown>>;
  readonly assignPosition: (tenantId: string, payload: Readonly<Record<string, unknown>>) => Promise<Record<string, unknown>>;
  readonly transitionPositionAssignment: (tenantId: string, assignmentId: string, payload: Readonly<Record<string, unknown>>) => Promise<Record<string, unknown>>;
  readonly getAccessEvents: (tenantId: string) => Promise<readonly Record<string, unknown>[]>;
  readonly getObservability: (tenantId: string, query?: TenantObservabilityQuery) => Promise<Record<string, unknown>>;
}

export class AdministrationClientError extends Error {
  readonly status: string;
  readonly statusCode: number | null;
  readonly retryable: boolean;

  constructor(message: string, status = "ADMINISTRATION_REQUEST_FAILED", statusCode: number | null = null, retryable = false) {
    super(message);
    this.name = "AdministrationClientError";
    this.status = status;
    this.statusCode = statusCode;
    this.retryable = retryable;
  }
}

export function createAdministrationClient({
  mode,
  baseUrl = "",
  fetchImpl,
}: {
  readonly mode: "mock" | "fetch";
  readonly baseUrl?: string;
  readonly fetchImpl?: typeof globalThis.fetch;
}): AdministrationClientPort {
  if (mode === "mock") return createMockClient();
  if (typeof fetchImpl !== "function") {
    throw new AdministrationClientError("Fetch is unavailable.", "FETCH_UNAVAILABLE");
  }
  const request = async (
    method: string,
    path: string,
    payload?: Readonly<Record<string, unknown>>,
  ) => {
    let response: Response;
    try {
      response = await fetchImpl(`${baseUrl}${path}`, {
        method,
        credentials: "include",
        headers: { Accept: "application/json", "Content-Type": "application/json" },
        body: payload ? JSON.stringify(payload) : undefined,
      });
    } catch {
      throw new AdministrationClientError("관리 정보를 불러오지 못했습니다.", "NETWORK_ERROR", null, true);
    }
    const body = await readJson(response);
    if (!response.ok) {
      throw new AdministrationClientError(
        response.status === 403 ? "관리 권한이 없거나 대상 Tenant가 일치하지 않습니다." : "관리 요청을 처리하지 못했습니다.",
        safeCode(body.error_code),
        response.status,
        Boolean(body.retryable || response.status >= 500),
      );
    }
    return body;
  };
  const fetchClient: AdministrationClientPort = {
    clientMode: "fetch" as const,
    async getCapabilities() {
      return projectCapabilities(await request("GET", "/api/v1/administration/capabilities"));
    },
    provisionTenant: payload => request("POST", "/api/v1/administration/platform/tenants", payload),
    transitionTenant: (tenantId, payload) => request("PATCH", `/api/v1/administration/platform/tenants/${segment(tenantId)}/lifecycle`, payload),
    createUser: (tenantId, payload) => request("POST", `/api/v1/administration/tenants/${segment(tenantId)}/users`, payload),
    getUser: (tenantId, subjectId) => request("GET", `/api/v1/administration/tenants/${segment(tenantId)}/users/${segment(subjectId)}`),
    updateUser: (tenantId, subjectId, payload) => request("PATCH", `/api/v1/administration/tenants/${segment(tenantId)}/users/${segment(subjectId)}`, payload),
    transitionUser: (tenantId, subjectId, payload) => request("PATCH", `/api/v1/administration/tenants/${segment(tenantId)}/users/${segment(subjectId)}/lifecycle`, payload),
    getEmployeeProfile: (tenantId, subjectId) => request("GET", `/api/v1/administration/tenants/${segment(tenantId)}/employee-directory/${segment(subjectId)}`),
    updateEmployeeProfile: (tenantId, subjectId, payload) => request("PATCH", `/api/v1/administration/tenants/${segment(tenantId)}/employee-directory/${segment(subjectId)}`, payload),
    getAuthorization: tenantId => request("GET", `/api/v1/administration/tenants/${segment(tenantId)}/authorization`),
    upsertRole: (tenantId, roleId, payload) => request("PUT", `/api/v1/administration/tenants/${segment(tenantId)}/authorization/roles/${segment(roleId)}`, payload),
    upsertGroup: (tenantId, groupId, payload) => request("PUT", `/api/v1/administration/tenants/${segment(tenantId)}/authorization/groups/${segment(groupId)}`, payload),
    getOrganization: tenantId => request("GET", `/api/v1/administration/tenants/${segment(tenantId)}/organization`),
    createOrgUnit: (tenantId, payload) => request("POST", `/api/v1/administration/tenants/${segment(tenantId)}/organization/units`, payload),
    reviseOrgUnit: (tenantId, orgUnitId, payload) => request("PATCH", `/api/v1/administration/tenants/${segment(tenantId)}/organization/units/${segment(orgUnitId)}`, payload),
    createPosition: (tenantId, payload) => request("POST", `/api/v1/administration/tenants/${segment(tenantId)}/organization/positions`, payload),
    assignOrganizationMembership: (tenantId, payload) => request("POST", `/api/v1/administration/tenants/${segment(tenantId)}/organization/memberships`, payload),
    transitionOrganizationMembership: (tenantId, membershipId, payload) => request("PATCH", `/api/v1/administration/tenants/${segment(tenantId)}/organization/memberships/${segment(membershipId)}/lifecycle`, payload),
    assignPosition: (tenantId, payload) => request("POST", `/api/v1/administration/tenants/${segment(tenantId)}/organization/position-assignments`, payload),
    transitionPositionAssignment: (tenantId, assignmentId, payload) => request("PATCH", `/api/v1/administration/tenants/${segment(tenantId)}/organization/position-assignments/${segment(assignmentId)}/lifecycle`, payload),
    async getAccessEvents(tenantId) {
      const body = await request("GET", `/api/v1/administration/tenants/${segment(tenantId)}/access-events`);
      const events = Array.isArray(body.events) ? body.events : Array.isArray(body.items) ? body.items : [];
      return Object.freeze(events.filter(isObject).map(item => Object.freeze({ ...item })));
    },
    getObservability: (tenantId, query) => request("GET", tenantObservabilityPath(tenantId, query)),
  };
  return Object.freeze(fetchClient);
}

export function projectCapabilities(value: unknown): AdministrationCapabilities {
  if (!isObject(value) || value.projection_schema_version !== "ae_administration_capabilities.v1" || !isObject(value.tenant_ref) || !isObject(value.capabilities)) {
    throw new AdministrationClientError("관리 권한 응답이 올바르지 않습니다.", "ADMINISTRATION_CAPABILITIES_INVALID");
  }
  const capabilities = value.capabilities;
  return Object.freeze({
    tenantId: requiredText(value.tenant_ref.id, "tenant_ref.id"),
    platformTenantAdmin: flag(capabilities.platform_tenant_admin),
    platformObserve: flag(capabilities.platform_observe),
    platformControl: flag(capabilities.platform_control),
    tenantIdentityAdmin: flag(capabilities.tenant_identity_admin),
    tenantAuthorizationAdmin: flag(capabilities.tenant_authorization_admin),
    tenantAuthorizationRead: flag(capabilities.tenant_authorization_read),
    tenantOrganizationRead: flag(capabilities.tenant_organization_read),
    tenantOrganizationAdmin: flag(capabilities.tenant_organization_admin),
    tenantAuditRead: flag(capabilities.tenant_audit_read),
    tenantObserve: flag(capabilities.tenant_observe),
  });
}

function createMockClient(): AdministrationClientPort {
  const empty = async () => Object.freeze({ response_schema_version: "mock.v1" });
  return Object.freeze({
    clientMode: "mock" as const,
    async getCapabilities() {
      return Object.freeze({
        tenantId: "tenant-local",
        platformTenantAdmin: false,
        platformObserve: false,
        platformControl: false,
        tenantIdentityAdmin: true,
        tenantAuthorizationAdmin: true,
        tenantAuthorizationRead: true,
        tenantOrganizationRead: true,
        tenantOrganizationAdmin: true,
        tenantAuditRead: true,
        tenantObserve: true,
      });
    },
    provisionTenant: empty,
    transitionTenant: async () => empty(),
    createUser: async () => empty(),
    getUser: async () => empty(),
    updateUser: async () => empty(),
    transitionUser: async () => empty(),
    getEmployeeProfile: async () => empty(),
    updateEmployeeProfile: async () => empty(),
    async getAuthorization() { return { roles: [], groups: [], group_members: [], group_roles: [] }; },
    upsertRole: async () => empty(),
    upsertGroup: async () => empty(),
    async getOrganization() { return { org_units: [], positions: [], memberships: [], position_assignments: [] }; },
    createOrgUnit: async () => empty(),
    reviseOrgUnit: async () => empty(),
    createPosition: async () => empty(),
    assignOrganizationMembership: async () => empty(),
    transitionOrganizationMembership: async () => empty(),
    assignPosition: async () => empty(),
    transitionPositionAssignment: async () => empty(),
    async getAccessEvents() { return []; },
    async getObservability() {
      return {
        projection_schema_version: "ag_tenant_observability.v1",
        services: {
          "nex-cx": { availability: "AVAILABLE", storage: { active_document_count: 0, active_storage_bytes: 0 }, index: { status: "EMPTY", indexed_document_count: 0, chunk_count: 0 } },
          "nex-mo": { availability: "NOT_OBSERVED", capabilities: [] },
        },
        operations: {
          projection_schema_version: "ag_tenant_safe_issues.v1",
          projection_status: "READY",
          query_window: { window_hours: 24 },
          service_statuses: {},
          issues: [],
          public_incidents: [],
          pagination: { limit: 25, returned: 0, has_more: false, next_cursor: null },
        },
      };
    },
  });
}

function segment(value: string) {
  const normalized = requiredText(value, "identifier");
  return encodeURIComponent(normalized);
}

function tenantObservabilityPath(tenantId: string, query?: TenantObservabilityQuery) {
  const params = new URLSearchParams();
  if (query?.windowHours) params.set("window_hours", String(query.windowHours));
  if (query?.cursor) params.set("cursor", query.cursor);
  if (query?.limit) params.set("limit", String(query.limit));
  const suffix = params.size ? `?${params.toString()}` : "";
  return `/api/v1/administration/tenants/${segment(tenantId)}/observability${suffix}`;
}

function requiredText(value: unknown, field: string) {
  if (typeof value !== "string" || !value.trim()) {
    throw new AdministrationClientError(`${field} 값이 필요합니다.`, "ADMINISTRATION_RESPONSE_INVALID");
  }
  return value.trim();
}

function flag(value: unknown) { return value === true; }

function safeCode(value: unknown) {
  const candidate = typeof value === "string" ? value.trim() : "";
  return /^[A-Za-z][A-Za-z0-9_.-]{0,127}$/.test(candidate) ? candidate : "ADMINISTRATION_REQUEST_FAILED";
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
