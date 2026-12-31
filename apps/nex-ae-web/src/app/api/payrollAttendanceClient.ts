import { AttendanceClientError } from "./attendanceClientPort";

export interface PayrollAttendanceQuery {
  readonly companyId: string;
  readonly employeeRef: string;
  readonly periodStart: string;
  readonly periodEnd: string;
}

export interface PayrollAttendanceSummary extends PayrollAttendanceQuery {
  readonly closeRevision: number;
  readonly summaryHash: string;
  readonly snapshotHash: string;
  readonly minutes: readonly { readonly key: string; readonly value: number }[];
}

export async function getPayrollAttendance(baseUrl: string, query: PayrollAttendanceQuery, fetchImpl = globalThis.fetch): Promise<PayrollAttendanceSummary> {
  const selector = new URLSearchParams({ company_id: query.companyId, employee_ref: query.employeeRef, period_start: query.periodStart, period_end: query.periodEnd });
  const response = await fetchImpl(`${baseUrl}/api/v1/hr/attendance/payroll-summary?${selector}`, { credentials: "include", cache: "no-store", headers: { Accept: "application/json" } });
  if (!response.ok) throw new AttendanceClientError("확정된 급여 근태 요약을 조회할 수 없습니다.", "PAYROLL_READ_DENIED", response.status);
  const body = await response.json();
  const summary = body?.summary;
  const fields = ["scheduled_regular_minutes", "recognized_regular_work_minutes", "paid_non_project_minutes", "paid_leave_minutes", "unpaid_classified_minutes", "approved_overtime_minutes"];
  const identities = { company_id: query.companyId, employee_ref: query.employeeRef, period_start: query.periodStart, period_end: query.periodEnd };
  if (body?.schema_version !== "hr.payroll-attendance-delivery.v1" || typeof body.attestation_jws !== "string" || !body.attestation_jws
    || summary?.schema_version !== "hr.payroll-attendance-summary.v1" || summary.completeness_state !== "COMPLETE" || summary.unresolved_minutes !== 0
    || !Number.isSafeInteger(summary.close_revision) || summary.close_revision < 1
    || ![summary.summary_hash, summary.snapshot_hash].every(value => typeof value === "string" && /^sha256:[a-f0-9]{64}$/.test(value))
    || !Object.entries(identities).every(([key, value]) => summary[key] === value)
    || !fields.every(key => Number.isSafeInteger(summary[key]) && summary[key] >= 0)) {
    throw new AttendanceClientError("급여 근태 요약 응답을 확인하지 못했습니다.", "PAYROLL_RESPONSE_INVALID");
  }
  return { ...query, closeRevision: summary.close_revision, summaryHash: summary.summary_hash, snapshotHash: summary.snapshot_hash,
    minutes: fields.map(key => ({ key, value: summary[key] })) };
}
