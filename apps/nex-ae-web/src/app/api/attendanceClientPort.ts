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
}

export interface AttendanceClientPort {
  readonly clientMode: "mock" | "fetch";
  readonly getSelf: (query: AttendanceQuery) => Promise<AttendanceSelfProjection>;
  readonly getReviewQueue: (query: AttendanceQuery) => Promise<AttendancePageProjection<AttendanceReviewProjection>>;
  readonly getCloseHistory: (companyId: string, page?: number, pageSize?: 25 | 50 | 100) => Promise<AttendancePageProjection<AttendanceCloseProjection>>;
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
    });
  }
  if (typeof fetchImpl !== "function") throw new AttendanceClientError("Fetch is unavailable.", "FETCH_UNAVAILABLE");
  const request = async (path: string) => {
    const response = await fetchImpl(`${baseUrl}${path}`, { credentials: "include", headers: { Accept: "application/json" } });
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
        businessDate: text(item.business_date),
        presenceClass: text(item.presence_class),
        scheduleClass: text(item.schedule_class),
        reviewState: text(item.review_state),
        unresolvedCodes: array(item.unresolved_codes).map(value => text(value)),
      }));
    },
    async getCloseHistory(companyId: string, page = 1, pageSize: 25 | 50 | 100 = 25) {
      const params = new URLSearchParams({ company_id: companyId, page: String(page), page_size: String(pageSize) });
      return pageOf(await request(`/api/v1/hr/attendance/period-closes?${params.toString()}`), item => ({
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
  return new URLSearchParams({
    company_id: query.companyId,
    period_start: query.periodStart,
    period_end: query.periodEnd,
    page: String(query.page ?? 1),
    page_size: String(query.pageSize ?? 25),
  }).toString();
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
