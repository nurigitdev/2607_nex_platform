import { describe, expect, it, vi } from "vitest";

import { createOperationsClient, OperationsClientError, projectOperationsObservability, projectOperationsRetention, projectOperationsSummary } from "./operationsClientPort";

describe("operations client port", () => {
  it("projects only safe service, runtime, and route fields", () => {
    const projection = projectOperationsSummary(summaryPayload({
      private_debug: { database_url: "postgresql://hidden", provider_endpoint: "http://hidden" },
    }));
    expect(projection.services[0]).toEqual({ serviceId: "nex-ae-api", healthStatus: "HEALTHY", readinessStatus: "READY", version: "2.1.0" });
    expect(JSON.stringify(projection)).not.toMatch(/database_url|provider_endpoint|hidden/i);
  });

  it("uses the same-origin operations facade without service credentials", async () => {
    const fetchImpl = vi.fn().mockResolvedValue(new Response(JSON.stringify(summaryPayload()), { status: 200, headers: { "Content-Type": "application/json" } }));
    const client = createOperationsClient({ mode: "fetch", baseUrl: "/ae-api", fetchImpl });
    await expect(client.getSummary()).resolves.toEqual(expect.objectContaining({ overallStatus: "READY" }));
    expect(fetchImpl).toHaveBeenCalledWith("/ae-api/api/v1/web/operations/summary", {
      credentials: "include", headers: { Accept: "application/json", "Content-Type": "application/json" },
    });
    expect(JSON.stringify(fetchImpl.mock.calls)).not.toMatch(/authorization|service-token/i);
  });

  it("maps forbidden, unavailable, network, and malformed responses", async () => {
    const forbidden = createOperationsClient({ mode: "fetch", fetchImpl: vi.fn().mockResolvedValue(new Response(JSON.stringify({ error_code: "AE_WEB_OPERATIONS_FORBIDDEN" }), { status: 403 })) });
    await expect(forbidden.getSummary()).rejects.toMatchObject({ statusCode: 403, retryable: false });

    const unavailable = createOperationsClient({ mode: "fetch", fetchImpl: vi.fn().mockResolvedValue(new Response(JSON.stringify({ error_code: "AE_WEB_OPERATIONS_UNAVAILABLE", retryable: true }), { status: 503 })) });
    await expect(unavailable.getSummary()).rejects.toMatchObject({ statusCode: 503, retryable: true });

    const network = createOperationsClient({ mode: "fetch", fetchImpl: vi.fn().mockRejectedValue(new Error("private")) });
    await expect(network.getSummary()).rejects.toMatchObject({ status: "NETWORK_ERROR", retryable: true });

    expect(() => projectOperationsSummary({ operations_summary_schema_version: "wrong" })).toThrow(OperationsClientError);
    expect(() => projectOperationsSummary(summaryPayload({ safe_routes: [{ route_id: "unsafe", method: "GET", path: "http://127.0.0.1:8102/health" }] }))).toThrow(/안전하지/);
    expect(() => createOperationsClient({ mode: "fetch" })).toThrow(/Fetch/);
  });

  it("serves deterministic mock diagnostics", async () => {
    const client = createOperationsClient({ mode: "mock" });
    const summary = await client.getSummary();
    expect(summary.runtime.agentRuntimeStatus).toBe("AVAILABLE");
    expect(summary.routes[0].path).toBe("/api/v1/web/operations/summary");
  });

  it("uses same-origin platform operations routes and drops private log attributes", async () => {
    const fetchImpl = vi.fn(async (input: string | URL | Request) => {
      const url = String(input);
      if (url.includes("/logs/log-1")) return jsonResponse({ log: logEntry() });
      if (url.includes("/logs?")) return jsonResponse({
        projection_status: "DEGRADED",
        logs: [logEntry()],
        source_statuses: {
          "nex-ae-api": { status: "AVAILABLE", retryable: false },
          "nex-wc": { status: "UNAVAILABLE", error_code: "ag.source.unavailable", retryable: true },
        },
        pagination: { next_cursor: "opaque-cursor" },
      });
      throw new Error(`unexpected route: ${url}`);
    });
    const client = createOperationsClient({ mode: "fetch", fetchImpl });
    const page = await client.searchLogs({
      serviceIds: ["nex-ae-api", "nex-wc"],
      severity: "ERROR",
      eventCode: "ae.runtime.failed",
      since: "2026-12-17T00:00:00Z",
      until: "2026-12-17T01:00:00Z",
      limit: 100,
    });
    const detail = await client.getLogDetail("nex-ae-api", "log-1");

    expect(page.projectionStatus).toBe("DEGRADED");
    expect(page.nextCursor).toBe("opaque-cursor");
    expect(page.logs[0]).toEqual(expect.objectContaining({
      logId: "log-1", eventCode: "ae.runtime.failed", operation: "agent.execute",
    }));
    expect(JSON.stringify(page.logs[0])).not.toMatch(/raw_prompt|authorization|private-value/);
    expect(detail.logId).toBe("log-1");
    const searchUrl = String(fetchImpl.mock.calls[0][0]);
    expect(searchUrl).toContain("service_ids=nex-ae-api%2Cnex-wc");
    expect(searchUrl).toContain("event_code=ae.runtime.failed");
    expect(searchUrl).not.toContain("service_token");
  });

  it("requires explicit services for time-range search and admits only owner services", async () => {
    const client = createOperationsClient({ mode: "fetch", fetchImpl: vi.fn() });
    await expect(client.searchLogs({ serviceIds: [], since: "2026-12-17T00:00:00Z", until: "2026-12-17T01:00:00Z" })).rejects.toMatchObject({ status: "OPERATIONS_SERVICE_SELECTION_REQUIRED" });
    await expect(client.searchLogs({ serviceIds: ["unknown"], since: "2026-12-17T00:00:00Z", until: "2026-12-17T01:00:00Z" })).rejects.toMatchObject({ status: "OPERATIONS_OWNER_INVALID" });
  });

  it("allowlists observability and retention fields before browser state projection", () => {
    const observability = projectOperationsObservability({
      status: "DEGRADED",
      slo_evaluations: [{ policy_id: "slo-1", service_id: "nex-ae-api", status: "BREACHED", raw_query: "secret" }],
      alerts: [{ alert_id: "alert-1", policy_id: "slo-1", state: "FIRING", safe_message: "확인이 필요합니다.", private_payload: { password: "hidden" } }],
    });
    const retention = projectOperationsRetention({
      projection_status: "READY",
      source_statuses: { "nex-ae-api": { status: "READY", candidate_count: 1, database_url: "postgresql://hidden" } },
      summary: { total_candidate_count: 1 },
    }, {
      retention_history: [{ service_id: "nex-ae-api", execution_id: "retention-1", execution_status: "SUCCEEDED", recorded_at: "2026-12-17T01:00:00Z", raw_paths: ["/private/log"] }],
    });

    expect(JSON.stringify({ observability, retention })).not.toMatch(/raw_query|password|database_url|raw_paths|hidden|private\/log/);
    expect(observability.alerts[0]).toEqual(expect.objectContaining({ alert_id: "alert-1", state: "FIRING" }));
    expect(retention.sourceStatuses["nex-ae-api"]).toEqual({ status: "READY", candidate_count: 1 });
  });
});

function jsonResponse(payload: unknown) {
  return new Response(JSON.stringify(payload), { status: 200, headers: { "Content-Type": "application/json" } });
}

function logEntry() {
  return {
    log_id: "log-1",
    observed_at: "2026-12-17T00:30:00Z",
    severity: "ERROR",
    service_id: "nex-ae-api",
    logger_name: "nex_ae.runtime",
    message: "Runtime operation failed safely.",
    trace_id: "a".repeat(32),
    request_id: "request-1",
    job_id: "job-1",
    attributes: {
      event_code: "ae.runtime.failed",
      operation: "agent.execute",
      outcome: "FAILED",
      tenant_attribution_class: "TENANT_SCOPED",
      raw_prompt: "private-value",
      authorization: "Bearer private-value",
    },
  };
}

function summaryPayload(overrides: Record<string, unknown> = {}) {
  return {
    operations_summary_schema_version: "ae_web_operations_summary.v1",
    overall_status: "READY",
    services: [{ service_id: "nex-ae-api", health_status: "HEALTHY", readiness_status: "READY", version: "2.1.0" }],
    runtime: { database_status: "AVAILABLE", agent_runtime_status: "AVAILABLE", provider_route_status: "CONFIGURED" },
    safe_routes: [{ route_id: "ae-web-operations-summary", method: "GET", path: "/api/v1/web/operations/summary" }],
    ...overrides,
  };
}
