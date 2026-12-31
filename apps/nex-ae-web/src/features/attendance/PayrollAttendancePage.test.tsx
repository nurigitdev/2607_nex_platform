import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { createAttendanceClient } from "../../app/api/attendanceClientPort";
import type { PayrollAttendanceQuery } from "../../app/api/payrollAttendanceClient";
import { PayrollAttendancePage } from "./PayrollAttendancePage";
import { allowedApplicationViews } from "../../applicationShell.js";

afterEach(cleanup);
function setup() {
  const client = { ...createAttendanceClient({ mode: "mock" }) };
  const context = vi.spyOn(client, "getContext").mockResolvedValue({ companyId: "company", companyCode: "CORP", companyName: "확정 법인", employeeId: "payroll", displayName: "담당자" });
  const read = vi.fn(async (query: PayrollAttendanceQuery) => ({ ...query, closeRevision: 3, summaryHash: "summary", snapshotHash: "snapshot", minutes: [
    { key: "scheduled_regular_minutes", value: 9600 }, { key: "recognized_regular_work_minutes", value: 9480 },
    { key: "paid_non_project_minutes", value: 0 }, { key: "paid_leave_minutes", value: 120 },
    { key: "unpaid_classified_minutes", value: 0 }, { key: "approved_overtime_minutes", value: 60 },
  ] }));
  const cache = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={cache}><PayrollAttendancePage client={client} sessionKey="one" read={read} /></QueryClientProvider>);
  return { context, read, cache };
}
async function select() {
  await screen.findByDisplayValue("CORP · 확정 법인");
  fireEvent.change(screen.getByLabelText("직원 계정"), { target: { value: "E-1" } });
  fireEvent.change(screen.getByLabelText("귀속 월"), { target: { value: "2026/12" } });
  fireEvent.click(screen.getByRole("button", { name: "조회", exact: true }));
}

describe("payroll read-only page", () => {
  it("shows only six finalized minute classes after explicit query", async () => {
    const { read } = setup();
    expect(read).not.toHaveBeenCalled();
    await select();
    expect(await screen.findByLabelText("확정 급여 근태")).toHaveTextContent("160시간 0분");
    expect(screen.getByText("확정 · 3차 마감")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "월마감 확인" })).not.toBeInTheDocument();
    expect(read).toHaveBeenCalledWith({ companyId: "company", employeeRef: "E-1", periodStart: "2026-12-01", periodEnd: "2026-12-31" });
  });
  it("withdraws cached facts on selector change and source or authority failure", async () => {
    const { read } = setup(); await select(); await screen.findByLabelText("확정 급여 근태");
    fireEvent.change(screen.getByLabelText("직원 계정"), { target: { value: "E-2" } });
    expect(screen.queryByLabelText("확정 급여 근태")).not.toBeInTheDocument();
    read.mockRejectedValueOnce(new Error("reopened"));
    fireEvent.click(screen.getByRole("button", { name: "조회", exact: true }));
    await screen.findByRole("alert");
    expect(screen.queryByLabelText("확정 급여 근태")).not.toBeInTheDocument();
  });
  it("stops before payroll lookup when current company authority is withdrawn", async () => {
    const { context, read } = setup(); await select(); await screen.findByLabelText("확정 급여 근태");
    context.mockRejectedValueOnce(new Error("revoked"));
    fireEvent.click(screen.getByRole("button", { name: "조회", exact: true }));
    await screen.findByRole("alert");
    await waitFor(() => expect(read).toHaveBeenCalledTimes(1));
    expect(screen.queryByLabelText("확정 급여 근태")).not.toBeInTheDocument();
  });
  it("does not infer payroll from HR or administrative scopes", () => {
    for (const scopes of [["hr:attendance:review"], ["hr:attendance:self:read"], ["platform:tenant:manage"], ["tenant:identity:manage"], []]) {
      expect(allowedApplicationViews({ status: "authenticated", scopes })).not.toContain("payroll-attendance");
    }
    expect(allowedApplicationViews({ status: "authenticated", scopes: ["hr:payroll-attendance:read"] })).toContain("payroll-attendance");
  });
});
