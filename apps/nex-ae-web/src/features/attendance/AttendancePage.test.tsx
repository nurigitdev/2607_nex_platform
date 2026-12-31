import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { AttendanceClientPort } from "../../app/api/attendanceClientPort";
import { AttendanceClientError } from "../../app/api/attendanceClientPort";
import { AttendancePage } from "./AttendancePage";

afterEach(cleanup);

describe("Attendance page", () => {
  it("exposes required period inputs by exact accessible textbox name", async () => {
    renderPage(client(), "operations");
    await screen.findByRole("cell", { name: "E-2 · 검토 직원" });
    for (const name of ["시작일", "종료일"]) {
      const input = screen.getByRole("textbox", { name, exact: true });
      expect(input).toBeRequired();
      expect(input).toHaveAttribute("placeholder", "YYYY/MM/DD");
      fireEvent.change(input, { target: { value: "2027/04/15" } });
      expect(input).toHaveValue("2027/04/15");
    }
  });

  it("shows owner-safe daily attendance and leave balances", async () => {
    const source = client();
    renderPage(source, "self");

    expect(await screen.findByText("연차")).toBeInTheDocument();
    expect(screen.getByText("2027/04/01")).toBeInTheDocument();
    expect(screen.getByText("자동 확정")).toBeInTheDocument();
    expect(screen.getByLabelText("법인")).toHaveValue("NURI · 입력 법인");
    expect(screen.getByLabelText("법인")).toHaveAttribute("readonly");
    expect(source.getSelf).toHaveBeenCalledWith(expect.objectContaining({ companyId: "NURI" }));
  });

  it("separates HR review and close history from the owner view", async () => {
    renderPage(client(), "operations");

    expect(await screen.findByRole("cell", { name: "E-2 · 검토 직원" })).toBeInTheDocument();
    expect(screen.getByText("월 마감 이력")).toBeInTheDocument();
    expect(screen.getByRole("cell", { name: "마감", exact: true })).toBeInTheDocument();
  });

  it("keeps team review separate from company history and closing", async () => {
    const source = client();
    const history = vi.spyOn(source, "getCloseHistory");
    renderPage(source, "operations", ["hr:attendance:team:read"]);
    expect(await screen.findByRole("cell", { name: "E-2 · 검토 직원" })).toBeInTheDocument();
    expect(screen.queryByText("월 마감 이력")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "마감 미리보기" })).not.toBeInTheDocument();
    expect(history).not.toHaveBeenCalled();
    expect(screen.queryByText("COMPANY")).not.toBeInTheDocument();
  });

  it("requires preview plus explicit user confirmation before closing", async () => {
    const source = client(); const close = vi.spyOn(source, "closePeriod");
    renderPage(source, "operations");
    await screen.findByRole("cell", { name: "E-2 · 검토 직원" });
    expect(close).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "마감 미리보기" }));
    fireEvent.click(await screen.findByRole("button", { name: "월마감 확인" }));
    const dialog = screen.getByRole("dialog", { name: "월마감 확인" });
    expect(within(dialog).getByRole("button", { name: "마감 확정" })).toBeDisabled();
    fireEvent.click(within(dialog).getByRole("checkbox"));
    fireEvent.click(within(dialog).getByRole("button", { name: "마감 확정" }));
    expect(await screen.findByText("월마감이 완료되었습니다.")).toBeInTheDocument();
    expect(close).toHaveBeenCalledOnce();
    expect(close).toHaveBeenCalledWith(expect.objectContaining({ expectedPreviewHash: "sha256:" + "a".repeat(64), operationId: expect.any(String) }));
  });

  it("clears stale confirmation and invalidates preview when dates change", async () => {
    const source = client();
    vi.spyOn(source, "closePeriod").mockRejectedValue(new AttendanceClientError("stale", "ATTENDANCE_PREVIEW_STALE", 409));
    renderPage(source, "operations"); await screen.findByRole("cell", { name: "E-2 · 검토 직원" });
    fireEvent.click(screen.getByRole("button", { name: "마감 미리보기" }));
    fireEvent.click(await screen.findByRole("button", { name: "월마감 확인" }));
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(screen.getByRole("button", { name: "마감 확정" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("변경되었습니다");
    expect(screen.queryByRole("button", { name: "월마감 확인" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "마감 미리보기" }));
    await screen.findByRole("button", { name: "월마감 확인" });
    fireEvent.change(screen.getByLabelText(/시작일/), { target: { value: "2027/05/01" } });
    await waitFor(() => expect(screen.queryByRole("button", { name: "월마감 확인" })).not.toBeInTheDocument());
  });

  it("reopens only the latest persisted close with a required reason", async () => {
    const source = client(); const reopen = vi.spyOn(source, "reopenPeriod");
    renderPage(source, "operations"); await screen.findByRole("cell", { name: "E-2 · 검토 직원" });
    fireEvent.click(screen.getByRole("button", { name: "마감 재개방" }));
    const dialog = await screen.findByRole("dialog", { name: "월마감 재개방" });
    expect(within(dialog).getByRole("button", { name: "재개방 확정" })).toBeDisabled();
    fireEvent.change(within(dialog).getByLabelText(/재개방 사유/), { target: { value: "승인된 보정 반영" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "재개방 확정" }));
    expect(await screen.findByText("월마감이 재개방되었습니다.")).toBeInTheDocument();
    expect(reopen).toHaveBeenCalledWith(expect.objectContaining({ expectedCloseId: "close-1", reason: "승인된 보정 반영" }));
  });

  it("invalid date input withdraws the previous preview before another command", async () => {
    const source = client(); const preview = vi.spyOn(source, "previewClose");
    renderPage(source, "operations"); await screen.findByRole("cell", { name: "E-2 · 검토 직원" });
    fireEvent.click(screen.getByRole("button", { name: "마감 미리보기" }));
    await screen.findByRole("button", { name: "월마감 확인" });
    fireEvent.change(screen.getByLabelText(/시작일/), { target: { value: "2027/02/30" } });
    await waitFor(() => expect(screen.queryByRole("button", { name: "마감 미리보기" })).not.toBeInTheDocument());
    expect(screen.queryByRole("button", { name: "월마감 확인" })).not.toBeInTheDocument();
    expect(preview).toHaveBeenCalledOnce();
  });

  it("keeps the same operation identity after an unavailable close response", async () => {
    const source = client(); const close = vi.spyOn(source, "closePeriod").mockRejectedValueOnce(new AttendanceClientError("unavailable", "UNAVAILABLE", 503));
    renderPage(source, "operations"); await screen.findByRole("cell", { name: "E-2 · 검토 직원" });
    fireEvent.click(screen.getByRole("button", { name: "마감 미리보기" }));
    fireEvent.click(await screen.findByRole("button", { name: "월마감 확인" }));
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(screen.getByRole("button", { name: "마감 확정" }));
    await waitFor(() => expect(close).toHaveBeenCalledOnce());
    await waitFor(() => expect(screen.getByRole("button", { name: "마감 확정" })).toBeEnabled());
    fireEvent.click(screen.getByRole("button", { name: "마감 확정" }));
    await screen.findByText("월마감이 완료되었습니다.");
    expect(close.mock.calls[0][0].operationId).toBe(close.mock.calls[1][0].operationId);
  });

  it("does not query business rows when current owner context is denied", async () => {
    const source = client(); const history = vi.spyOn(source, "getCloseHistory");
    vi.spyOn(source, "getContext").mockRejectedValue(new AttendanceClientError("denied", "DENIED", 403));
    renderPage(source, "operations");
    expect(await screen.findByRole("alert")).toHaveTextContent("확인하지 못했습니다");
    expect(history).not.toHaveBeenCalled();
    expect(screen.queryByRole("button", { name: "마감 미리보기" })).not.toBeInTheDocument();
  });

  it.each(["context", "roster"])("withdraws cached staff after a current %s authority denial", async failure => {
    const source = client();
    const context = vi.spyOn(source, "getContext");
    const employees = vi.spyOn(source, "getEmployees");
    const review = vi.spyOn(source, "getReviewQueue");
    renderPage(source, "operations", ["hr:attendance:team:read"]);
    await screen.findByRole("option", { name: "E-2 · 검토 직원" });
    await screen.findByRole("cell", { name: "E-2 · 검토 직원" });
    const denied = new AttendanceClientError("denied", "DENIED", 403);
    if (failure === "context") context.mockRejectedValue(denied);
    else {
      employees.mockRejectedValue(denied);
      review.mockRejectedValue(denied);
    }
    fireEvent.click(screen.getByRole("button", { name: "새로고침" }));
    await screen.findByRole("alert");
    await waitFor(() => expect(screen.queryByRole("option", { name: "E-2 · 검토 직원" })).not.toBeInTheDocument());
    expect(screen.queryByLabelText("직원")).not.toBeInTheDocument();
    expect(screen.queryByRole("cell", { name: "E-2 · 검토 직원" })).not.toBeInTheDocument();
  });

  it("can retry unavailable owner context without restoring unauthorized cached rows", async () => {
    const source = client();
    vi.spyOn(source, "getContext").mockRejectedValueOnce(new AttendanceClientError("unavailable", "UNAVAILABLE", 503));
    renderPage(source, "operations");
    await screen.findByRole("alert");
    fireEvent.click(screen.getByRole("button", { name: "새로고침" }));
    expect(await screen.findByRole("cell", { name: "E-2 · 검토 직원" })).toBeInTheDocument();
  });
});

function renderPage(source: AttendanceClientPort, view: "self" | "operations", scopes = ["hr:attendance:self:read", "hr:attendance:review", "hr:attendance-period:preview", "hr:attendance-period:close", "hr:attendance-period:reopen"]) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  return render(<QueryClientProvider client={queryClient}><AttendancePage client={source} view={view} scopes={scopes} /></QueryClientProvider>);
}

function client(): AttendanceClientPort & { getSelf: ReturnType<typeof vi.fn> } {
  const getSelf = vi.fn(async () => ({
    items: [{ businessDate: "2027-04-01", presenceClass: "ONSITE", scheduleClass: "ON_TIME", payClass: "PAID_WORK", reviewState: "AUTOMATIC", requiredMinutes: 480, recognizedMinutes: 480, unresolvedCodes: [] }],
    leaveBalances: [{ leaveClass: "ANNUAL_LEAVE", availableMinutes: 960, reservedMinutes: 480, usableMinutes: 480 }],
    page: 1, pageSize: 25, totalCount: 1, hasPrevious: false, hasNext: false,
  }));
  return {
    clientMode: "fetch",
    getContext: async () => ({ companyId: "NURI", companyCode: "NURI", companyName: "입력 법인", employeeId: "E-1", displayName: "입력 사용자" }),
    getEmployees: async () => [{ employeeRef: "employee-2", employeeId: "E-2", displayName: "검토 직원" }],
    previewClose: async () => ({ previewHash: "sha256:" + "a".repeat(64), readyToClose: true, employeeCount: 1, unresolvedCount: 0, claimableMinutes: 480, employees: [{ employeeRef: "employee-1", employeeId: "E-1", displayName: "입력 사용자", claimableMinutes: 480, completenessState: "COMPLETE" }] }),
    closePeriod: async () => ({ closeId: "closed-1", revision: 1, closeState: "CLOSED" }),
    reopenPeriod: async () => ({ closeId: "opened-1", revision: 2, closeState: "REOPENED" }),
    getSelf,
    getReviewQueue: async () => ({ items: [{ employeeRef: "employee-2", employeeId: "E-2", displayName: "검토 직원", businessDate: "2027-04-02", presenceClass: "INCOMPLETE_EVIDENCE", scheduleClass: "NOT_APPLICABLE", reviewState: "UNRESOLVED", unresolvedCodes: ["INCOMPLETE_EVIDENCE"] }], page: 1, pageSize: 25, totalCount: 1, hasPrevious: false, hasNext: false }),
    getCloseHistory: async () => ({ items: [{ closeId: "close-1", periodStart: "2027-04-01", periodEnd: "2027-04-30", revision: 1, closeState: "CLOSED", employeeCount: 2, unresolvedCount: 0, projectClaimableMinutes: 960, paidNonProjectMinutes: 0, unresolvedMinutes: 0, decidedBy: "employee:hr", recordedAt: "2027-05-01T00:00:00Z" }], page: 1, pageSize: 25, totalCount: 1, hasPrevious: false, hasNext: false }),
  };
}

