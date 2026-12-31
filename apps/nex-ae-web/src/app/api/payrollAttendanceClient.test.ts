import { describe, expect, it, vi } from "vitest";
import { getPayrollAttendance } from "./payrollAttendanceClient";

const query = { companyId: "company", employeeRef: "staff", periodStart: "2026-12-01", periodEnd: "2026-12-31" };
function delivery() { return { schema_version: "hr.payroll-attendance-delivery.v1", attestation_jws: "private-signed-data", summary: {
  schema_version: "hr.payroll-attendance-summary.v1", company_id: query.companyId, employee_ref: query.employeeRef, period_start: query.periodStart, period_end: query.periodEnd,
  completeness_state: "COMPLETE", unresolved_minutes: 0, close_revision: 3, summary_hash: "sha256:" + "a".repeat(64), snapshot_hash: "sha256:" + "b".repeat(64),
  scheduled_regular_minutes: 9600, recognized_regular_work_minutes: 9480, paid_non_project_minutes: 0, paid_leave_minutes: 120, unpaid_classified_minutes: 0, approved_overtime_minutes: 60,
} }; }
function fetcher(value = delivery(), status = 200) { return vi.fn(async () => new Response(JSON.stringify(value), { status })) as unknown as typeof fetch; }

describe("payroll minimal consumer", () => {
  it("uses no-store, guarded caller fetch and drops the transport signature from the view", async () => {
    const fetch = fetcher();
    const view = await getPayrollAttendance("/ae-api", query, fetch);
    expect(view.minutes).toHaveLength(6);
    expect(JSON.stringify(view)).not.toContain("private-signed-data");
    expect(fetch).toHaveBeenCalledWith(expect.stringContaining("/ae-api/api/v1/hr/attendance/payroll-summary?"), expect.objectContaining({ credentials: "include", cache: "no-store" }));
  });
  it.each([401, 403, 404, 409, 503])("does not retain a successful result on %s", async status => {
    await expect(getPayrollAttendance("/ae-api", query, fetcher(delivery(), status))).rejects.toMatchObject({ statusCode: status });
  });
  it.each(["company_id", "employee_ref", "period_start", "period_end"])("rejects mismatched %s", async key => {
    const value = delivery(); Object.assign(value.summary, { [key]: "other" });
    await expect(getPayrollAttendance("", query, fetcher(value))).rejects.toMatchObject({ status: "PAYROLL_RESPONSE_INVALID" });
  });
  it("rejects incomplete, malformed and unsigned projections", async () => {
    for (const change of [{ unresolved_minutes: 1 }, { scheduled_regular_minutes: true }, { close_revision: 0 }, { completeness_state: "UNRESOLVED" }, { snapshot_hash: "bad" }]) {
      const value = delivery(); Object.assign(value.summary, change);
      await expect(getPayrollAttendance("", query, fetcher(value))).rejects.toThrow();
    }
    await expect(getPayrollAttendance("", query, fetcher({ ...delivery(), attestation_jws: "" }))).rejects.toThrow();
  });
});
