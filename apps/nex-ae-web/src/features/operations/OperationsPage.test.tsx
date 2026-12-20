import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { createOperationsClient } from "../../app/api/operationsClientPort";
import { OperationsPage } from "./OperationsPage";

const SUMMARY = Object.freeze({
  overallStatus: "READY",
  services: Object.freeze([
    Object.freeze({ serviceId: "nex-ae-api", healthStatus: "HEALTHY", readinessStatus: "READY", version: "2.1.0" }),
    Object.freeze({ serviceId: "nex-mo", healthStatus: "UNKNOWN", readinessStatus: "NOT_OBSERVED", version: null }),
  ]),
  runtime: Object.freeze({ databaseStatus: "AVAILABLE", agentRuntimeStatus: "AVAILABLE", providerRouteStatus: "CONFIGURED" }),
  routes: Object.freeze([Object.freeze({ routeId: "ae-web-operations-summary", method: "GET", path: "/api/v1/web/operations/summary" })]),
});

describe("Operations page", () => {
  it("renders safe operator diagnostics without endpoints, ports, or credentials", () => {
    render(<OperationsPage summary={SUMMARY} />);
    expect(screen.getByRole("heading", { name: "운영/진단" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "서비스 상태" })).toBeInTheDocument();
    expect(screen.getByText("nex-ae-api")).toBeInTheDocument();
    expect(screen.getByText("/api/v1/web/operations/summary")).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/127\.0\.0\.1:81\d\d|password|service_token|provider_endpoint/i);
  });

  it("supports refresh and bounded unavailable guidance", async () => {
    const user = userEvent.setup();
    const onRefresh = vi.fn();
    const { rerender } = render(<OperationsPage summary={SUMMARY} onRefresh={onRefresh} />);
    await user.click(screen.getByRole("button", { name: "새로고침" }));
    expect(onRefresh).toHaveBeenCalledOnce();
    rerender(<OperationsPage error="운영 정보를 불러오지 못했습니다. 잠시 후 다시 시도해 주세요." />);
    expect(screen.getByRole("alert")).toHaveTextContent("운영 정보를 불러오지 못했습니다.");
    expect(screen.getByText("운영 정보를 표시할 수 없습니다")).toBeInTheDocument();
  });

  it("renders platform operations only for server-issued observe authority", async () => {
    const client = createOperationsClient({ mode: "mock" });
    const { rerender } = render(<OperationsPage summary={SUMMARY} platformClient={client} platformObserve={false} />);
    expect(screen.queryByRole("heading", { name: "Platform 운영" })).not.toBeInTheDocument();

    rerender(<OperationsPage summary={SUMMARY} platformClient={client} platformObserve />);
    expect(await screen.findByRole("heading", { name: "Platform 운영" })).toBeInTheDocument();
    expect(screen.getByText("운영 로그")).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/service_token|authorization|provider_endpoint/i);
  });

  it("separates observe and control actions in the platform workspace", async () => {
    const user = userEvent.setup();
    const base = createOperationsClient({ mode: "mock" });
    const client = {
      ...base,
      getObservability: vi.fn(async () => ({
        status: "DEGRADED",
        slos: Object.freeze([]),
        alerts: Object.freeze([Object.freeze({ alert_id: "alert-1", policy_id: "slo-1", state: "FIRING", safe_message: "확인이 필요합니다." })]),
        incidents: Object.freeze([]),
      })),
    };
    const { rerender } = render(<OperationsPage summary={SUMMARY} platformClient={client} platformObserve platformControl={false} />);
    await user.click(await screen.findByRole("tab", { name: /SLO·Alert·Incident/ }));
    expect(await screen.findByText("확인이 필요합니다.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "확인" })).not.toBeInTheDocument();

    rerender(<OperationsPage summary={SUMMARY} platformClient={client} platformObserve platformControl />);
    await user.click(await screen.findByRole("tab", { name: /SLO·Alert·Incident/ }));
    expect(await screen.findByRole("button", { name: "확인" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "15분 억제" })).toBeInTheDocument();
  });

  it("paginates more than 100 logs without overlap and resets changed searches", async () => {
    const user = userEvent.setup();
    const base = createOperationsClient({ mode: "mock" });
    const entries = Object.freeze(Array.from({ length: 125 }, (_, index) => Object.freeze({
      logId: `pagination-log-${String(index).padStart(3, "0")}`,
      observedAt: new Date(Date.UTC(2026, 11, 18, 0, 0, index)).toISOString(),
      severity: "INFO",
      serviceId: "nex-ae-api",
      loggerName: "nex-ae-api.http",
      message: `Pagination log ${String(index).padStart(3, "0")}`,
      eventCode: "HTTP.REQUEST_COMPLETED",
      operation: "version",
      outcome: "SUCCEEDED",
      tenantAttribution: null,
      traceId: "a".repeat(32),
      requestId: `request-${index}`,
      jobId: null,
    })));
    const searchLogs = vi.fn(async (query: Parameters<typeof base.searchLogs>[0]) => {
      const offset = query.cursor ? Number(query.cursor.replace("cursor-", "")) : 0;
      const limit = query.limit ?? 50;
      const page = entries.slice(offset, offset + limit);
      return Object.freeze({
        projectionStatus: "READY",
        logs: page,
        sourceStatuses: Object.freeze({
          "nex-ae-api": Object.freeze({ status: "AVAILABLE", errorCode: null, retryable: false }),
        }),
        nextCursor: offset + limit < entries.length ? `cursor-${offset + limit}` : null,
      });
    });
    const client = { ...base, searchLogs };

    render(<OperationsPage summary={SUMMARY} platformClient={client} platformObserve />);

    expect(await screen.findByText("1페이지 · 50건 표시")).toBeInTheDocument();
    expect(searchLogs).toHaveBeenLastCalledWith(expect.objectContaining({ cursor: null, limit: 50 }));
    expect(screen.getByText("Pagination log 000")).toBeInTheDocument();
    expect(screen.getByText("Pagination log 049")).toBeInTheDocument();
    expect(screen.queryByText("Pagination log 050")).not.toBeInTheDocument();

    const pagination = screen.getByRole("navigation", { name: "운영 로그 페이지" });
    await user.click(within(pagination).getByRole("button", { name: "다음" }));
    expect(await screen.findByText("2페이지 · 50건 표시")).toBeInTheDocument();
    expect(searchLogs).toHaveBeenLastCalledWith(expect.objectContaining({ cursor: "cursor-50", limit: 50 }));
    expect(searchLogs.mock.calls.at(-1)?.[0]).toEqual(expect.objectContaining({
      since: searchLogs.mock.calls[0]?.[0].since,
      until: searchLogs.mock.calls[0]?.[0].until,
    }));
    expect(screen.queryByText("Pagination log 049")).not.toBeInTheDocument();
    expect(screen.getByText("Pagination log 050")).toBeInTheDocument();
    expect(screen.getByText("Pagination log 099")).toBeInTheDocument();
    expect(screen.getByLabelText("자동 새로고침")).toBeDisabled();

    await user.click(within(pagination).getByRole("button", { name: "이전" }));
    expect(await screen.findByText("1페이지 · 50건 표시")).toBeInTheDocument();
    expect(searchLogs.mock.calls.at(-1)?.[0]).toEqual(expect.objectContaining({
      since: searchLogs.mock.calls[0]?.[0].since,
      until: searchLogs.mock.calls[0]?.[0].until,
    }));
    expect(screen.getByText("Pagination log 000")).toBeInTheDocument();
    expect(screen.queryByText("Pagination log 050")).not.toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText("페이지당 표시"), "25");
    await waitFor(() => expect(searchLogs).toHaveBeenLastCalledWith(expect.objectContaining({ cursor: null, limit: 25 })));
    expect(await screen.findByText("1페이지 · 25건 표시")).toBeInTheDocument();

    await user.type(screen.getByLabelText("Event code"), "HTTP.REQUEST_COMPLETED");
    expect(screen.getByText("1페이지 · 0건 표시")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "검색" }));
    await waitFor(() => expect(searchLogs).toHaveBeenLastCalledWith(expect.objectContaining({
      cursor: null,
      limit: 25,
      eventCode: "HTTP.REQUEST_COMPLETED",
    })));
    expect(await screen.findByText("1페이지 · 25건 표시")).toBeInTheDocument();
  }, 15_000);
});
