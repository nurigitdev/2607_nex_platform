import { describe, expect, it, vi } from "vitest";

import { AttendanceClientError, createAttendanceClient } from "./attendanceClientPort";

describe("attendance client port", () => {
  it("maps owner, review, and immutable close projections", async () => {
    const fetchImpl = vi.fn(async (value: string | URL | Request) => {
      const url = String(value);
      if (url.includes("period-closes")) return response(CLOSES);
      if (url.includes("review")) return response(REVIEW);
      return response(SELF);
    }) as unknown as typeof globalThis.fetch;
    const client = createAttendanceClient({ mode: "fetch", baseUrl: "/ae", fetchImpl });

    await expect(client.getSelf(query())).resolves.toMatchObject({
      totalCount: 1,
      items: [{ businessDate: "2027-04-01", recognizedMinutes: 480 }],
      leaveBalances: [{ leaveClass: "ANNUAL_LEAVE", usableMinutes: 480 }],
    });
    await expect(client.getReviewQueue(query())).resolves.toMatchObject({
      items: [{ employeeRef: "employee-1", reviewState: "UNRESOLVED" }],
    });
    await expect(client.getCloseHistory(query())).resolves.toMatchObject({
      items: [{ closeId: "close-1", closeState: "CLOSED" }],
    });
    expect(fetchImpl).toHaveBeenCalledTimes(3);
  });

  it("fails closed on denied responses and missing fetch", async () => {
    expect(() => createAttendanceClient({ mode: "fetch" })).toThrow(AttendanceClientError);
    const denied = createAttendanceClient({
      mode: "fetch",
      fetchImpl: vi.fn(async () => response({ error_code: "DENIED" }, 403)) as unknown as typeof globalThis.fetch,
    });
    await expect(denied.getSelf(query())).rejects.toMatchObject({ statusCode: 403 });
  });

  it("keeps mock mode deterministic and empty", async () => {
    const client = createAttendanceClient({ mode: "mock" });
    await expect(client.getSelf(query())).resolves.toMatchObject({ items: [], leaveBalances: [] });
    await expect(client.getReviewQueue(query())).resolves.toMatchObject({ items: [] });
  });
});

function query() {
  return { companyId: "NURI", periodStart: "2027-04-01", periodEnd: "2027-04-30" };
}

function response(payload: unknown, status = 200) {
  return new Response(JSON.stringify(payload), { status, headers: { "Content-Type": "application/json" } });
}

const PAGE = { page: 1, page_size: 25, total_count: 1 };
const SELF = {
  ...PAGE,
  items: [{ business_date: "2027-04-01", presence_class: "ONSITE", schedule_class: "ON_TIME", pay_class: "PAID_WORK", review_state: "AUTOMATIC", required_minutes: 480, recognized_minutes: 480, unresolved_codes: [] }],
  leave_balances: [{ leave_class: "ANNUAL_LEAVE", available_minutes: 960, reserved_minutes: 480, usable_minutes: 480 }],
};
const REVIEW = {
  ...PAGE,
  items: [{ employee_ref: "employee-1", business_date: "2027-04-02", presence_class: "INCOMPLETE_EVIDENCE", schedule_class: "NOT_APPLICABLE", review_state: "UNRESOLVED", unresolved_codes: ["INCOMPLETE_EVIDENCE"] }],
};
const CLOSES = {
  ...PAGE,
  items: [{ close_id: "close-1", period_start: "2027-04-01", period_end: "2027-04-30", revision: 1, close_state: "CLOSED", employee_count: 2, unresolved_count: 0, project_claimable_minutes: 960, paid_non_project_minutes: 0, unresolved_minutes: 0, decided_by: "employee:hr", recorded_at: "2027-05-01T00:00:00Z" }],
};

