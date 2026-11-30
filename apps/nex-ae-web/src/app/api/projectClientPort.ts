export type ProjectStatus = "ACTIVE" | "INACTIVE" | "CLOSING" | "CLOSED";
export type ProjectMembershipRole = "OWNER" | "MANAGER" | "MEMBER" | "VIEWER";
export type ProjectPurposeType = "D" | "M" | "S" | "O" | "I" | "G";

export interface OwnerProject {
  readonly projectId: string;
  readonly projectCode: string;
  readonly name: string;
  readonly purposeType: ProjectPurposeType | null;
  readonly status: ProjectStatus;
  readonly startDate: string | null;
  readonly endDate: string | null;
  readonly currency: string;
  readonly membershipRole: ProjectMembershipRole;
}

export interface ProjectClientPort {
  readonly clientMode: "mock" | "fetch";
  readonly listMine: () => Promise<readonly OwnerProject[]>;
  readonly getExpenseLineage: (
    projectCode: string,
    businessNumber?: string,
  ) => Promise<ProjectExpenseLineage>;
}

export interface ProjectExpenseLineage {
  readonly projectCode: string;
  readonly projectName: string;
  readonly period: Readonly<Record<string, unknown>> | null;
  readonly operationalAmounts: readonly Readonly<Record<string, unknown>>[];
  readonly accountingActuals: Readonly<Record<string, unknown>> | null;
  readonly lineage: readonly Readonly<Record<string, unknown>>[];
}

export class ProjectClientError extends Error {
  readonly status: string;
  readonly statusCode: number | null;
  readonly retryable: boolean;

  constructor(
    message: string,
    status = "PROJECT_REQUEST_FAILED",
    statusCode: number | null = null,
    retryable = false,
  ) {
    super(message);
    this.name = "ProjectClientError";
    this.status = status;
    this.statusCode = statusCode;
    this.retryable = retryable;
  }
}

export function createProjectClient({
  mode,
  baseUrl = "",
  fetchImpl,
  projects = [],
}: {
  readonly mode: "mock" | "fetch";
  readonly baseUrl?: string;
  readonly fetchImpl?: typeof globalThis.fetch;
  readonly projects?: readonly OwnerProject[];
}): ProjectClientPort {
  if (mode === "mock") {
    return Object.freeze({
      clientMode: "mock" as const,
      async listMine() {
        return projects.map(project => Object.freeze({ ...project }));
      },
      async getExpenseLineage(projectCode: string) {
        const project = projects.find(item => item.projectCode === projectCode);
        if (!project) throw new ProjectClientError("Project를 찾을 수 없습니다.", "PROJECT_NOT_FOUND", 404);
        return Object.freeze({
          projectCode,
          projectName: project.name,
          period: null,
          operationalAmounts: Object.freeze([]),
          accountingActuals: null,
          lineage: Object.freeze([]),
        });
      },
    });
  }
  if (typeof fetchImpl !== "function") {
    throw new ProjectClientError("Fetch is unavailable.", "FETCH_UNAVAILABLE");
  }
  return Object.freeze({
    clientMode: "fetch" as const,
    async listMine() {
      const response = await fetchImpl(`${baseUrl}/api/v1/projects?limit=100&offset=0`, {
        credentials: "include",
        headers: { Accept: "application/json" },
      });
      const payload = await readJson(response);
      if (!response.ok) {
        throw new ProjectClientError(
          "Project 목록을 불러오지 못했습니다.",
          safeCode(payload.error_code),
          response.status,
          Boolean(payload.retryable || response.status >= 500),
        );
      }
      if (payload.schema_version !== "ae_owner_project_list.v1" || !Array.isArray(payload.items)) {
        throw invalidResponse();
      }
      return payload.items.map(projectOwnerProject);
    },
    async getExpenseLineage(projectCode: string, businessNumber?: string) {
      const params = new URLSearchParams();
      if (businessNumber?.trim()) params.set("business_number", businessNumber.trim().toUpperCase());
      const suffix = params.size ? `?${params.toString()}` : "";
      const response = await fetchImpl(
        `${baseUrl}/api/v1/projects/${encodeURIComponent(projectCode)}/expense-lineage${suffix}`,
        { credentials: "include", headers: { Accept: "application/json" } },
      );
      const payload = await readJson(response);
      if (!response.ok) {
        throw new ProjectClientError(
          "Project 비용 현황을 불러오지 못했습니다.",
          safeCode(payload.error_code),
          response.status,
          Boolean(payload.retryable || response.status >= 500),
        );
      }
      return projectExpenseLineage(payload);
    },
  });
}

export function projectExpenseLineage(value: unknown): ProjectExpenseLineage {
  if (!isObject(value) || value.schema_version !== "ae_project_expense_query.v1") throw invalidResponse();
  if (!Array.isArray(value.operational_amounts) || !Array.isArray(value.lineage)) throw invalidResponse();
  return Object.freeze({
    projectCode: requiredText(value.project_code),
    projectName: requiredText(value.project_name),
    period: nullableObject(value.period),
    operationalAmounts: Object.freeze(value.operational_amounts.map(requiredObject)),
    accountingActuals: nullableObject(value.accounting_actuals),
    lineage: Object.freeze(value.lineage.map(requiredObject)),
  });
}

export function projectOwnerProject(value: unknown): OwnerProject {
  if (!isObject(value)) throw invalidResponse();
  return Object.freeze({
    projectId: requiredUuid(value.project_id),
    projectCode: requiredText(value.project_code),
    name: requiredText(value.name),
    purposeType: nullableEnum(value.purpose_type, PURPOSE_TYPES),
    status: requiredEnum(value.status, PROJECT_STATUSES),
    startDate: nullableDate(value.start_date),
    endDate: nullableDate(value.end_date),
    currency: requiredCurrency(value.currency),
    membershipRole: requiredEnum(value.membership_role, MEMBERSHIP_ROLES),
  });
}

const PROJECT_STATUSES = ["ACTIVE", "INACTIVE", "CLOSING", "CLOSED"] as const;
const MEMBERSHIP_ROLES = ["OWNER", "MANAGER", "MEMBER", "VIEWER"] as const;
const PURPOSE_TYPES = ["D", "M", "S", "O", "I", "G"] as const;

function requiredText(value: unknown) {
  if (typeof value !== "string" || !value.trim()) throw invalidResponse();
  return value.trim();
}

function requiredUuid(value: unknown) {
  const text = requiredText(value);
  if (!/^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(text)) {
    throw invalidResponse();
  }
  return text;
}

function requiredCurrency(value: unknown) {
  const text = requiredText(value);
  if (!/^[A-Z]{3}$/.test(text)) throw invalidResponse();
  return text;
}

function requiredEnum<const T extends readonly string[]>(value: unknown, allowed: T): T[number] {
  const text = requiredText(value);
  if (!allowed.includes(text)) throw invalidResponse();
  return text as T[number];
}

function nullableEnum<const T extends readonly string[]>(value: unknown, allowed: T): T[number] | null {
  return value === null ? null : requiredEnum(value, allowed);
}

function nullableDate(value: unknown) {
  if (value === null) return null;
  const text = requiredText(value);
  if (!/^\d{4}-\d{2}-\d{2}$/.test(text)) throw invalidResponse();
  return text;
}

function invalidResponse() {
  return new ProjectClientError(
    "Project 목록 응답이 올바르지 않습니다.",
    "PROJECT_RESPONSE_INVALID",
  );
}

function safeCode(value: unknown) {
  const candidate = typeof value === "string" ? value.trim().toUpperCase() : "";
  return /^[A-Z][A-Z0-9_.-]{0,95}$/.test(candidate) ? candidate : "PROJECT_REQUEST_FAILED";
}

function isObject(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === "object" && !Array.isArray(value);
}

function requiredObject(value: unknown): Readonly<Record<string, unknown>> {
  if (!isObject(value)) throw invalidResponse();
  return Object.freeze({ ...value });
}

function nullableObject(value: unknown): Readonly<Record<string, unknown>> | null {
  return value === null ? null : requiredObject(value);
}

async function readJson(response: Response): Promise<Record<string, unknown>> {
  try {
    const value: unknown = await response.json();
    return isObject(value) ? value : {};
  } catch {
    return {};
  }
}
