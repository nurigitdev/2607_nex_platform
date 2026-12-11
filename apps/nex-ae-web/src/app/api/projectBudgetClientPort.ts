export type BudgetAmendmentKind = "INITIAL" | "INCREASE" | "DECREASE" | "TRANSFER" | "POLICY_CHANGE";
export type BudgetPostingPolicy = "CHILD_ONLY" | "MOTHER_AND_CHILD";

export interface ProjectBudgetCompany {
  readonly companyId: string;
  readonly companyCode: string;
  readonly name: string;
  readonly functionalCurrency: string;
}

export interface ProjectBudgetBook {
  readonly budgetBookId: string;
  readonly bookVersion: number;
  readonly motherProjectCode: string;
  readonly postingPolicy: BudgetPostingPolicy;
  readonly state: string;
}

export interface ProjectBudgetExecutionLine {
  readonly budgetId: string;
  readonly budgetVersion: number;
  readonly bindingId: string;
  readonly bindingVersion: number;
  readonly projectCode: string;
  readonly accountCode: string;
  readonly currency: string;
  readonly partitionKind: string;
  readonly approvedAmount: string;
  readonly reservedAmount: string;
  readonly committedAmount: string;
  readonly postedAmount: string;
  readonly availableAmount: string;
}

export interface ProjectBudgetRequest {
  readonly requestId: string;
  readonly amendmentKind: BudgetAmendmentKind;
  readonly state: string;
  readonly version: number;
  readonly currentRevisionNo: number;
  readonly rationale: string;
}

export interface ProjectBudgetOverview {
  readonly fiscalYear: number;
  readonly companies: readonly ProjectBudgetCompany[];
  readonly selectedCompany: ProjectBudgetCompany;
  readonly budgetBook: ProjectBudgetBook | null;
  readonly lines: readonly ProjectBudgetExecutionLine[];
  readonly views: Readonly<Record<string, Readonly<Record<string, string>>>>;
  readonly ownerRequests: readonly ProjectBudgetRequest[];
}

export interface ProjectBudgetRequestInput {
  readonly company_id: string;
  readonly amendment_kind: BudgetAmendmentKind;
  readonly requested_posting_policy?: BudgetPostingPolicy;
  readonly effective_date: string;
  readonly rationale: string;
  readonly lines: readonly Readonly<Record<string, unknown>>[];
  readonly attachment_manifest?: readonly Readonly<Record<string, unknown>>[];
}

export interface ProjectBudgetClientPort {
  readonly clientMode: "mock" | "fetch";
  readonly getOverview: (fiscalYear: number, companyId?: string) => Promise<ProjectBudgetOverview>;
  readonly createRequest: (input: ProjectBudgetRequestInput) => Promise<ProjectBudgetRequest>;
  readonly submitRequest: (requestId: string, expectedVersion: number) => Promise<ProjectBudgetRequest>;
}

export class ProjectBudgetClientError extends Error {
  readonly status: string;
  readonly statusCode: number | null;
  readonly retryable: boolean;

  constructor(message: string, status = "PROJECT_BUDGET_REQUEST_FAILED", statusCode: number | null = null, retryable = false) {
    super(message);
    this.name = "ProjectBudgetClientError";
    this.status = status;
    this.statusCode = statusCode;
    this.retryable = retryable;
  }
}

export function createProjectBudgetClient({
  mode,
  baseUrl = "",
  fetchImpl,
  overview,
}: {
  readonly mode: "mock" | "fetch";
  readonly baseUrl?: string;
  readonly fetchImpl?: typeof globalThis.fetch;
  readonly overview?: ProjectBudgetOverview;
}): ProjectBudgetClientPort {
  if (mode === "mock") {
    const fallback = overview ?? emptyOverview();
    return Object.freeze({
      clientMode: "mock" as const,
      async getOverview() { return fallback; },
      async createRequest(input: ProjectBudgetRequestInput) {
        return Object.freeze({ requestId: crypto.randomUUID(), amendmentKind: input.amendment_kind, state: "DRAFT", version: 1, currentRevisionNo: 1, rationale: input.rationale });
      },
      async submitRequest(requestId: string, expectedVersion: number) {
        return Object.freeze({ requestId, amendmentKind: "INITIAL" as const, state: "SUBMITTED", version: expectedVersion + 1, currentRevisionNo: 1, rationale: "Mock" });
      },
    });
  }
  if (typeof fetchImpl !== "function") throw new ProjectBudgetClientError("Fetch is unavailable.", "FETCH_UNAVAILABLE");
  const request = async (method: string, path: string, body?: unknown) => {
    const response = await fetchImpl(`${baseUrl}${path}`, {
      method,
      credentials: "include",
      headers: { Accept: "application/json", ...(body === undefined ? {} : { "Content-Type": "application/json" }) },
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    });
    const payload = await readJson(response);
    if (!response.ok) throw new ProjectBudgetClientError(
      "Project 예산 요청을 처리하지 못했습니다.",
      safeText(payload.error_code, "PROJECT_BUDGET_REQUEST_FAILED"),
      response.status,
      Boolean(payload.retryable || response.status >= 500),
    );
    return payload;
  };
  return Object.freeze({
    clientMode: "fetch" as const,
    async getOverview(fiscalYear: number, companyId?: string) {
      const params = new URLSearchParams({ fiscal_year: String(fiscalYear) });
      if (companyId) params.set("company_id", companyId);
      return projectBudgetOverview(await request("GET", `/api/v1/project-budgets/overview?${params.toString()}`));
    },
    async createRequest(input: ProjectBudgetRequestInput) {
      return projectBudgetRequest(await request("POST", "/api/v1/project-budgets/requests", input));
    },
    async submitRequest(requestId: string, expectedVersion: number) {
      return projectBudgetRequest(await request("POST", `/api/v1/project-budgets/requests/${encodeURIComponent(requestId)}:submit`, { expected_version: expectedVersion }));
    },
  });
}

export function projectBudgetOverview(value: unknown): ProjectBudgetOverview {
  const source = object(value);
  if (source.schema_version !== "ae_project_budget_overview.v1") throw invalid();
  const execution = object(source.execution);
  const selected = company(source.selected_company);
  return Object.freeze({
    fiscalYear: integer(source.fiscal_year),
    companies: Object.freeze(array(source.companies).map(company)),
    selectedCompany: selected,
    budgetBook: source.budget_book === null ? null : book(source.budget_book),
    lines: Object.freeze(array(execution.lines).map(line)),
    views: views(execution.views),
    ownerRequests: Object.freeze(array(source.owner_requests).map(projectBudgetRequest)),
  });
}

export function projectBudgetRequest(value: unknown): ProjectBudgetRequest {
  const source = object(value);
  const revision = object(source.current_revision);
  return Object.freeze({
    requestId: uuid(source.request_id),
    amendmentKind: enumeration(source.amendment_kind, ["INITIAL", "INCREASE", "DECREASE", "TRANSFER", "POLICY_CHANGE"] as const),
    state: text(source.state),
    version: integer(source.version),
    currentRevisionNo: integer(source.current_revision_no),
    rationale: text(revision.rationale),
  });
}

function company(value: unknown): ProjectBudgetCompany {
  const source = object(value);
  return Object.freeze({ companyId: uuid(source.company_id), companyCode: text(source.company_code), name: text(source.name), functionalCurrency: currency(source.functional_currency) });
}

function book(value: unknown): ProjectBudgetBook {
  const source = object(value);
  return Object.freeze({
    budgetBookId: uuid(source.budget_book_id),
    bookVersion: integer(source.book_version),
    motherProjectCode: text(source.mother_project_code),
    postingPolicy: enumeration(source.posting_policy, ["CHILD_ONLY", "MOTHER_AND_CHILD"] as const),
    state: text(source.state),
  });
}

function line(value: unknown): ProjectBudgetExecutionLine {
  const source = object(value);
  return Object.freeze({
    budgetId: uuid(source.budget_id), budgetVersion: integer(source.budget_version), bindingId: uuid(source.binding_id), bindingVersion: integer(source.binding_version),
    projectCode: text(source.project_code), accountCode: text(source.account_code), currency: currency(source.currency), partitionKind: text(source.partition_kind),
    approvedAmount: decimal(source.approved_amount), reservedAmount: decimal(source.reserved_amount), committedAmount: decimal(source.committed_amount), postedAmount: decimal(source.posted_amount), availableAmount: decimal(source.available_amount),
  });
}

function views(value: unknown) {
  const source = object(value);
  return Object.freeze(Object.fromEntries(Object.entries(source).map(([key, item]) => [key, Object.freeze(Object.fromEntries(Object.entries(object(item)).map(([field, amount]) => [field, decimal(amount)])))])));
}

function emptyOverview(): ProjectBudgetOverview {
  const company = Object.freeze({ companyId: "00000000-0000-4000-8000-000000000001", companyCode: "DEMO", name: "Demo", functionalCurrency: "KRW" });
  return Object.freeze({ fiscalYear: new Date().getFullYear(), companies: Object.freeze([company]), selectedCompany: company, budgetBook: null, lines: Object.freeze([]), views: Object.freeze({}), ownerRequests: Object.freeze([]) });
}

async function readJson(response: Response): Promise<Record<string, unknown>> {
  try { return object(await response.json()); } catch { throw invalid(); }
}
function object(value: unknown): Record<string, any> { if (value === null || typeof value !== "object" || Array.isArray(value)) throw invalid(); return value as Record<string, any>; }
function array(value: unknown): unknown[] { if (!Array.isArray(value)) throw invalid(); return value; }
function text(value: unknown): string { if (typeof value !== "string" || !value.trim()) throw invalid(); return value.trim(); }
function safeText(value: unknown, fallback: string): string { return typeof value === "string" && value ? value : fallback; }
function integer(value: unknown): number { if (!Number.isInteger(value)) throw invalid(); return value as number; }
function uuid(value: unknown): string { const result = text(value); if (!/^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(result)) throw invalid(); return result; }
function currency(value: unknown): string { const result = text(value); if (!/^[A-Z]{3}$/.test(result)) throw invalid(); return result; }
function decimal(value: unknown): string { const result = text(value); if (!/^-?\d+(\.\d+)?$/.test(result)) throw invalid(); return result; }
function enumeration<T extends readonly string[]>(value: unknown, allowed: T): T[number] { const result = text(value); if (!allowed.includes(result)) throw invalid(); return result as T[number]; }
function invalid(): ProjectBudgetClientError { return new ProjectBudgetClientError("Project 예산 응답이 올바르지 않습니다.", "PROJECT_BUDGET_RESPONSE_INVALID"); }
