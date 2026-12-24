export interface AttendanceDayProjection {
  readonly businessDate: string;
  readonly presenceClass: string;
  readonly scheduleClass: string;
  readonly payClass: string;
  readonly reviewState: string;
  readonly requiredMinutes: number;
  readonly recognizedMinutes: number;
  readonly unresolvedCodes: readonly string[];
}

export interface LeaveBalanceProjection {
  readonly leaveClass: string;
  readonly availableMinutes: number;
  readonly reservedMinutes: number;
  readonly usableMinutes: number;
}

export interface AttendancePageProjection<T> {
  readonly items: readonly T[];
  readonly page: number;
  readonly pageSize: number;
  readonly totalCount: number;
  readonly hasPrevious: boolean;
  readonly hasNext: boolean;
}

export interface AttendanceSelfProjection extends AttendancePageProjection<AttendanceDayProjection> {
  readonly leaveBalances: readonly LeaveBalanceProjection[];
}

export interface AttendanceReviewProjection {
  readonly employeeRef: string;
  readonly employeeId: string;
  readonly displayName: string;
  readonly businessDate: string;
  readonly presenceClass: string;
  readonly scheduleClass: string;
  readonly reviewState: string;
  readonly unresolvedCodes: readonly string[];
}

export interface AttendanceCloseProjection {
  readonly closeId: string;
  readonly periodStart: string;
  readonly periodEnd: string;
  readonly revision: number;
  readonly closeState: string;
  readonly employeeCount: number;
  readonly unresolvedCount: number;
  readonly projectClaimableMinutes: number;
  readonly paidNonProjectMinutes: number;
  readonly unresolvedMinutes: number;
  readonly decidedBy: string;
  readonly recordedAt: string;
}

export interface AttendanceQuery {
  readonly companyId: string;
  readonly periodStart: string;
  readonly periodEnd: string;
  readonly page?: number;
  readonly pageSize?: 25 | 50 | 100;
  readonly scopeKind?: "TEAM" | "COMPANY";
  readonly employeeRef?: string;
}

export interface AttendanceContext {
  readonly companyId: string;
  readonly companyCode: string;
  readonly companyName: string;
  readonly employeeId: string;
  readonly displayName: string;
}
export interface AttendanceEmployee { readonly employeeRef: string; readonly employeeId: string; readonly displayName: string; }
export interface AttendancePreview {
  readonly previewHash: string;
  readonly readyToClose: boolean;
  readonly employeeCount: number;
  readonly unresolvedCount: number;
  readonly claimableMinutes: number;
  readonly employees: readonly (AttendanceEmployee & { readonly claimableMinutes: number; readonly completenessState: string })[];
}
export interface AttendancePeriodDecision { readonly closeId: string; readonly revision: number; readonly closeState: string; }
export interface AttendanceCloseCommand extends AttendanceQuery { readonly operationId: string; readonly expectedPreviewHash: string; }
export interface AttendanceReopenCommand extends AttendanceQuery { readonly operationId: string; readonly expectedCloseId: string; readonly reason: string; }

export interface AttendanceClientPort {
  readonly clientMode: "mock" | "fetch";
  readonly getContext: (scope: "SELF" | "TEAM" | "COMPANY") => Promise<AttendanceContext>;
  readonly getEmployees: (query: AttendanceQuery) => Promise<readonly AttendanceEmployee[]>;
  readonly getSelf: (query: AttendanceQuery) => Promise<AttendanceSelfProjection>;
  readonly getReviewQueue: (query: AttendanceQuery) => Promise<AttendancePageProjection<AttendanceReviewProjection>>;
  readonly getCloseHistory: (query: AttendanceQuery) => Promise<AttendancePageProjection<AttendanceCloseProjection>>;
  readonly previewClose: (query: AttendanceQuery) => Promise<AttendancePreview>;
  readonly closePeriod: (command: AttendanceCloseCommand) => Promise<AttendancePeriodDecision>;
  readonly reopenPeriod: (command: AttendanceReopenCommand) => Promise<AttendancePeriodDecision>;
}

export class AttendanceClientError extends Error {
  readonly status: string;
  readonly statusCode: number | null;

  constructor(message: string, status = "ATTENDANCE_REQUEST_FAILED", statusCode: number | null = null) {
    super(message);
    this.name = "AttendanceClientError";
    this.status = status;
    this.statusCode = statusCode;
  }
}

export function createAttendanceClient({
  mode,
  baseUrl = "",
  fetchImpl,
}: {
  readonly mode: "mock" | "fetch";
  readonly baseUrl?: string;
  readonly fetchImpl?: typeof globalThis.fetch;
}): AttendanceClientPort {
  if (mode === "mock") {
    const empty = pageProjection([], 1, 25, 0);
    return Object.freeze({
      clientMode: "mock" as const,
      async getSelf() { return { ...empty, leaveBalances: [] }; },
      async getReviewQueue() { return empty; },
      async getCloseHistory() { return empty; },
      async getContext() { throw new AttendanceClientError("근태 법인 정보를 사용할 수 없습니다."); },
      async getEmployees() { return []; },
      async previewClose() { throw new AttendanceClientError("월마감을 사용할 수 없습니다."); },
      async closePeriod() { throw new AttendanceClientError("월마감을 사용할 수 없습니다."); },
      async reopenPeriod() { throw new AttendanceClientError("재개방을 사용할 수 없습니다."); },
    });
  }
  if (typeof fetchImpl !== "function") throw new AttendanceClientError("Fetch is unavailable.", "FETCH_UNAVAILABLE");
  const request = async (path: string, body?: Record<string, unknown>) => {
    const response = await fetchImpl(`${baseUrl}${path}`, { method: body ? "POST" : "GET", credentials: "include", cache: "no-store", headers: { Accept: "application/json", ...(body ? { "Content-Type": "application/json" } : {}) }, ...(body ? { body: JSON.stringify(body) } : {}) });
    const payload = await readJson(response);
    if (!response.ok) throw new AttendanceClientError(
      "근태 정보를 불러오지 못했습니다.",
      text(payload.error_code, "ATTENDANCE_REQUEST_FAILED"),
      response.status,
    );
    return payload;
  };
  return Object.freeze({
    clientMode: "fetch" as const,
    async getContext(scope: "SELF" | "TEAM" | "COMPANY") {
      const value = await request(`/api/v1/hr/attendance/context?scope_kind=${scope}`);
      if (!text(value.company_id) || !text(value.company_code) || !text(value.company_name)) throw new AttendanceClientError("법인 정보를 확인하지 못했습니다.", "ATTENDANCE_RESPONSE_INVALID");
      return { companyId: text(value.company_id), companyCode: text(value.company_code), companyName: text(value.company_name), employeeId: text(value.employee_id), displayName: text(value.display_name) };
    },
    async getEmployees(query: AttendanceQuery) {
      return array((await request(`/api/v1/hr/attendance/employees?${queryString(query)}`)).items).map(value => employee(object(value)));
    },
    async getSelf(query: AttendanceQuery) {
      const payload = await request(`/api/v1/hr/attendance/self?${queryString(query)}`);
      return {
        ...pageOf(payload, attendanceDay),
        leaveBalances: array(payload.leave_balances).map(value => {
          const item = object(value);
          return {
            leaveClass: text(item.leave_class),
            availableMinutes: number(item.available_minutes),
            reservedMinutes: number(item.reserved_minutes),
            usableMinutes: number(item.usable_minutes),
          };
        }),
      };
    },
    async getReviewQueue(query: AttendanceQuery) {
      return pageOf(await request(`/api/v1/hr/attendance/review?${queryString(query)}`), item => ({
        employeeRef: text(item.employee_ref),
        employeeId: text(item.employee_id),
        displayName: text(item.display_name),
        businessDate: text(item.business_date),
        presenceClass: text(item.presence_class),
        scheduleClass: text(item.schedule_class),
        reviewState: text(item.review_state),
        unresolvedCodes: array(item.unresolved_codes).map(value => text(value)),
      }));
    },
    async getCloseHistory(query: AttendanceQuery) {
      return pageOf(await request(`/api/v1/hr/attendance/period-closes?${queryString(query)}`), item => ({
        closeId: text(item.close_id),
        periodStart: text(item.period_start),
        periodEnd: text(item.period_end),
        revision: number(item.revision),
        closeState: text(item.close_state),
        employeeCount: number(item.employee_count),
        unresolvedCount: number(item.unresolved_count),
        projectClaimableMinutes: number(item.project_claimable_minutes),
        paidNonProjectMinutes: number(item.paid_non_project_minutes),
        unresolvedMinutes: number(item.unresolved_minutes),
        decidedBy: text(item.decided_by),
        recordedAt: text(item.recorded_at),
      }));
    },
    async previewClose(query: AttendanceQuery) {
      const value = await request("/api/v1/hr/attendance/periods:preview-close", periodBody(query));
      if (!/^sha256:[a-f0-9]{64}$/.test(text(value.preview_hash)) || typeof value.ready_to_close !== "boolean") throw new AttendanceClientError("월마감 미리보기 응답을 확인하지 못했습니다.", "ATTENDANCE_RESPONSE_INVALID");
      return { previewHash: text(value.preview_hash), readyToClose: value.ready_to_close,
        employeeCount: number(value.employee_count), unresolvedCount: number(value.unresolved_count),
        claimableMinutes: number(object(value.totals).project_claimable_minutes),
        employees: array(value.employee_snapshots).map(value => { const item = object(value); return { ...employee(item), claimableMinutes: number(item.project_claimable_minutes), completenessState: text(item.completeness_state) }; }) };
    },
    async closePeriod(command: AttendanceCloseCommand) {
      return decision(await request("/api/v1/hr/attendance/periods:close", { ...periodBody(command), operation_id: command.operationId, expected_preview_hash: command.expectedPreviewHash }));
    },
    async reopenPeriod(command: AttendanceReopenCommand) {
      return decision(await request("/api/v1/hr/attendance/periods:reopen", { ...periodBody(command), operation_id: command.operationId, expected_close_id: command.expectedCloseId, reason: command.reason }));
    },
  });
}

function attendanceDay(item: Record<string, unknown>): AttendanceDayProjection {
  return {
    businessDate: text(item.business_date),
    presenceClass: text(item.presence_class),
    scheduleClass: text(item.schedule_class),
    payClass: text(item.pay_class),
    reviewState: text(item.review_state),
    requiredMinutes: number(item.required_minutes),
    recognizedMinutes: number(item.recognized_minutes),
    unresolvedCodes: array(item.unresolved_codes).map(value => text(value)),
  };
}

function queryString(query: AttendanceQuery) {
  const params = new URLSearchParams({
    company_id: query.companyId,
    period_start: query.periodStart,
    period_end: query.periodEnd,
    page: String(query.page ?? 1),
    page_size: String(query.pageSize ?? 25),
  });
  if (query.scopeKind) params.set("scope_kind", query.scopeKind);
  if (query.employeeRef) params.set("employee_ref", query.employeeRef);
  return params.toString();
}

function periodBody(query: AttendanceQuery) { return { company_id: query.companyId, period_start: query.periodStart, period_end: query.periodEnd }; }
function employee(item: Record<string, unknown>): AttendanceEmployee { return { employeeRef: text(item.employee_ref), employeeId: text(item.employee_id), displayName: text(item.display_name) }; }
function decision(value: Record<string, unknown>): AttendancePeriodDecision {
  if (!text(value.close_id) || !["CLOSED", "REOPENED"].includes(text(value.close_state)) || !Number.isInteger(value.revision) || number(value.revision) < 1) throw new AttendanceClientError("월마감 결과를 확인하지 못했습니다.", "ATTENDANCE_RESPONSE_INVALID");
  return { closeId: text(value.close_id), closeState: text(value.close_state), revision: number(value.revision) };
}

function pageOf<T>(payload: Record<string, unknown>, project: (item: Record<string, unknown>) => T): AttendancePageProjection<T> {
  return pageProjection(
    array(payload.items).map(item => project(object(item))),
    number(payload.page),
    number(payload.page_size),
    number(payload.total_count),
  );
}

function pageProjection<T>(items: readonly T[], page: number, pageSize: number, totalCount: number): AttendancePageProjection<T> {
  return Object.freeze({ items, page, pageSize, totalCount, hasPrevious: page > 1, hasNext: page * pageSize < totalCount });
}

async function readJson(response: Response): Promise<Record<string, unknown>> {
  try { return object(await response.json()); } catch { return {}; }
}
function object(value: unknown): Record<string, unknown> { return value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : {}; }
function array(value: unknown): readonly unknown[] { return Array.isArray(value) ? value : []; }
function text(value: unknown, fallback = ""): string { return typeof value === "string" ? value : fallback; }
function number(value: unknown): number { const parsed = Number(value); return Number.isFinite(parsed) ? parsed : 0; }
