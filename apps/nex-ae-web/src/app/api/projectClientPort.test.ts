import { describe, expect, it, vi } from "vitest";

import { createProjectClient } from "./projectClientPort";

describe("project client port", () => {
  it("uses the owner-scoped same-origin facade and projects admitted fields", async () => {
    const fetchImpl = vi.fn(async () => response({
      schema_version: "ae_owner_project_list.v1",
      items: [PROJECT],
      limit: 100,
      offset: 0,
    })) as unknown as typeof globalThis.fetch;
    const client = createProjectClient({ mode: "fetch", baseUrl: "/ae-api", fetchImpl });

    await expect(client.listMine()).resolves.toEqual([{
      projectId: PROJECT.project_id,
      projectCode: "VO00D260001",
      name: "제품 개발",
      purposeType: "D",
      status: "ACTIVE",
      startDate: "2026-11-01",
      endDate: null,
      currency: "KRW",
      membershipRole: "MANAGER",
    }]);
    expect(fetchImpl).toHaveBeenCalledWith(
      "/ae-api/api/v1/projects?limit=100&offset=0",
      expect.objectContaining({ credentials: "include" }),
    );
  });

  it("fails closed on malformed payloads and maps denied requests", async () => {
    const malformed = createProjectClient({
      mode: "fetch",
      fetchImpl: vi.fn(async () => response({ schema_version: "wrong", items: [] })) as unknown as typeof globalThis.fetch,
    });
    await expect(malformed.listMine()).rejects.toMatchObject({ status: "PROJECT_RESPONSE_INVALID" });

    const invalidItem = createProjectClient({
      mode: "fetch",
      fetchImpl: vi.fn(async () => response({ schema_version: "ae_owner_project_list.v1", items: [{ ...PROJECT, status: "DRAFT" }] })) as unknown as typeof globalThis.fetch,
    });
    await expect(invalidItem.listMine()).rejects.toMatchObject({ status: "PROJECT_RESPONSE_INVALID" });

    const denied = createProjectClient({
      mode: "fetch",
      fetchImpl: vi.fn(async () => response({ error_code: "DENIED" }, 403)) as unknown as typeof globalThis.fetch,
    });
    await expect(denied.listMine()).rejects.toMatchObject({ status: "DENIED", statusCode: 403 });
  });

  it("queries expense lineage by Project Code and canonical business number", async () => {
    const fetchImpl = vi.fn(async () => response({
      schema_version: "ae_project_expense_query.v1",
      project_code: "VO00D260001",
      project_name: "제품 개발",
      period: { fiscal_year: 2026, period_no: 11 },
      operational_amounts: [{ currency: "KRW", approved_amount: "1000.0000" }],
      accounting_actuals: { currency: "KRW", posted_direct_amount: "500.0000" },
      lineage: [{ proposal_no: "VO00-NVT0-BP-2026-000001" }],
    })) as unknown as typeof globalThis.fetch;
    const client = createProjectClient({ mode: "fetch", baseUrl: "/ae-api", fetchImpl });
    const value = await client.getExpenseLineage(
      "VO00D260001",
      "vo00-nvt0-bp-2026-000001",
    );
    expect(value.projectCode).toBe("VO00D260001");
    expect(value.lineage[0].proposal_no).toBe("VO00-NVT0-BP-2026-000001");
    expect(fetchImpl).toHaveBeenCalledWith(
      "/ae-api/api/v1/projects/VO00D260001/expense-lineage?business_number=VO00-NVT0-BP-2026-000001",
      expect.objectContaining({ credentials: "include" }),
    );

    const malformed = createProjectClient({
      mode: "fetch",
      fetchImpl: vi.fn(async () => response({ schema_version: "wrong" })) as unknown as typeof globalThis.fetch,
    });
    await expect(malformed.getExpenseLineage("VO00D260001")).rejects.toMatchObject({ status: "PROJECT_RESPONSE_INVALID" });
  });
});

const PROJECT = {
  project_id: "d1d9c8c9-4d39-44f1-bfca-e6d8982b923c",
  project_code: "VO00D260001",
  name: "제품 개발",
  purpose_type: "D",
  status: "ACTIVE",
  start_date: "2026-11-01",
  end_date: null,
  currency: "KRW",
  membership_role: "MANAGER",
};

function response(payload: unknown, status = 200) {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}
