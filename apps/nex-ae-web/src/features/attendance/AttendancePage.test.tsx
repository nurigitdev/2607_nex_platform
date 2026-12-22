import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { AttendanceClientPort } from "../../app/api/attendanceClientPort";
import { AttendancePage } from "./AttendancePage";

afterEach(cleanup);

describe("Attendance page", () => {
  it("shows owner-safe daily attendance and leave balances", async () => {
    const source = client();
    renderPage(source, "self");
    fireEvent.change(screen.getByLabelText("법인 Code"), { target: { value: "NURI" } });

    expect(await screen.findByText("연차")).toBeInTheDocument();
    expect(screen.getByText("2027/04/01")).toBeInTheDocument();
    expect(screen.getByText("자동 확정")).toBeInTheDocument();
    expect(source.getSelf).toHaveBeenCalledWith(expect.objectContaining({ companyId: "NURI" }));
  });

  it("separates HR review and close history from the owner view", async () => {
    renderPage(client(), "operations");
    fireEvent.change(screen.getByLabelText("법인 Code"), { target: { value: "NURI" } });

    expect(await screen.findByText("employee-2")).toBeInTheDocument();
    expect(screen.getByText("월 마감 이력")).toBeInTheDocument();
    expect(screen.getByText("CLOSED")).toBeInTheDocument();
  });
});

function renderPage(source: AttendanceClientPort, view: "self" | "operations") {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  return render(<QueryClientProvider client={queryClient}><AttendancePage client={source} view={view} /></QueryClientProvider>);
}

function client(): AttendanceClientPort & { getSelf: ReturnType<typeof vi.fn> } {
  const getSelf = vi.fn(async () => ({
    items: [{ businessDate: "2027-04-01", presenceClass: "ONSITE", scheduleClass: "ON_TIME", payClass: "PAID_WORK", reviewState: "AUTOMATIC", requiredMinutes: 480, recognizedMinutes: 480, unresolvedCodes: [] }],
    leaveBalances: [{ leaveClass: "ANNUAL_LEAVE", availableMinutes: 960, reservedMinutes: 480, usableMinutes: 480 }],
    page: 1, pageSize: 25, totalCount: 1, hasPrevious: false, hasNext: false,
  }));
  return {
    clientMode: "fetch",
    getSelf,
    getReviewQueue: async () => ({ items: [{ employeeRef: "employee-2", businessDate: "2027-04-02", presenceClass: "INCOMPLETE_EVIDENCE", scheduleClass: "NOT_APPLICABLE", reviewState: "UNRESOLVED", unresolvedCodes: ["INCOMPLETE_EVIDENCE"] }], page: 1, pageSize: 25, totalCount: 1, hasPrevious: false, hasNext: false }),
    getCloseHistory: async () => ({ items: [{ closeId: "close-1", periodStart: "2027-04-01", periodEnd: "2027-04-30", revision: 1, closeState: "CLOSED", employeeCount: 2, unresolvedCount: 0, projectClaimableMinutes: 960, paidNonProjectMinutes: 0, unresolvedMinutes: 0, decidedBy: "employee:hr", recordedAt: "2027-05-01T00:00:00Z" }], page: 1, pageSize: 25, totalCount: 1, hasPrevious: false, hasNext: false }),
  };
}

