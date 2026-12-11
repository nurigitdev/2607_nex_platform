import { describe, expect, it, vi } from "vitest";

import { createProjectBudgetClient, projectBudgetOverview } from "./projectBudgetClientPort";

describe("project budget client port", () => {
  it("loads one authority-projected overview and creates/submits requests", async () => {
    const fetchImpl = vi.fn(async (url: string | URL | Request, init?: RequestInit) => {
      const text = String(url);
      if (text.includes(":submit")) return response({ ...REQUEST, state: "SUBMITTED", version: 4 });
      if (init?.method === "POST") return response(REQUEST, 201);
      return response(OVERVIEW);
    }) as unknown as typeof globalThis.fetch;
    const client = createProjectBudgetClient({ mode: "fetch", baseUrl: "/ae-api", fetchImpl });
    const overview = await client.getOverview(2026, COMPANY_ID);
    expect(overview.budgetBook?.postingPolicy).toBe("MOTHER_AND_CHILD");
    expect(overview.lines[0].availableAmount).toBe("850.0000");
    await expect(client.createRequest({ company_id: COMPANY_ID, amendment_kind: "INCREASE", effective_date: "2026-12-11", rationale: "증액", lines: [] })).resolves.toMatchObject({ state: "DRAFT" });
    await expect(client.submitRequest(REQUEST_ID, 3)).resolves.toMatchObject({ state: "SUBMITTED", version: 4 });
    expect(fetchImpl).toHaveBeenCalledWith(`/ae-api/api/v1/project-budgets/overview?fiscal_year=2026&company_id=${COMPANY_ID}`, expect.objectContaining({ credentials: "include" }));
  });

  it("fails closed on malformed and denied responses", async () => {
    expect(() => projectBudgetOverview({ ...OVERVIEW, schema_version: "wrong" })).toThrow(/올바르지/);
    expect(() => projectBudgetOverview({ ...OVERVIEW, execution: { lines: "bad", views: {} } })).toThrow(/올바르지/);
    const denied = createProjectBudgetClient({ mode: "fetch", fetchImpl: vi.fn(async () => response({ error_code: "DENIED" }, 403)) as unknown as typeof globalThis.fetch });
    await expect(denied.getOverview(2026)).rejects.toMatchObject({ status: "DENIED", statusCode: 403 });
    expect(() => createProjectBudgetClient({ mode: "fetch" })).toThrow(/Fetch/);
  });

  it("provides a deterministic mock projection", async () => {
    const client = createProjectBudgetClient({ mode: "mock" });
    await expect(client.getOverview(2026)).resolves.toMatchObject({ budgetBook: null, lines: [] });
    const draft = await client.createRequest({ company_id: COMPANY_ID, amendment_kind: "TRANSFER", effective_date: "2026-12-11", rationale: "이체", lines: [] });
    await expect(client.submitRequest(draft.requestId, draft.version)).resolves.toMatchObject({ state: "SUBMITTED" });
  });
});

const COMPANY_ID = "3c746864-fc1a-4df1-adab-eb7f9087b725";
const BOOK_ID = "71f0f978-11b0-4134-9a95-76b41a30ed5c";
const REQUEST_ID = "73d19ba6-17c0-4f44-a0de-8d22e3547dc2";
const REQUEST = { request_id: REQUEST_ID, amendment_kind: "INCREASE", state: "DRAFT", version: 3, current_revision_no: 1, current_revision: { rationale: "증액" } };
const OVERVIEW = {
  schema_version: "ae_project_budget_overview.v1", fiscal_year: 2026,
  companies: [{ company_id: COMPANY_ID, company_code: "VO00", name: "누리보이스", functional_currency: "KRW" }],
  selected_company: { company_id: COMPANY_ID, company_code: "VO00", name: "누리보이스", functional_currency: "KRW" },
  budget_book: { budget_book_id: BOOK_ID, book_version: 2, mother_project_code: "VO00G260001", posting_policy: "MOTHER_AND_CHILD", state: "ACTIVE" },
  execution: { lines: [{ budget_id: "91f0f978-11b0-4134-9a95-76b41a30ed5c", budget_version: 1, binding_id: "92f0f978-11b0-4134-9a95-76b41a30ed5c", binding_version: 1, project_code: "VO00D260001", account_code: "8110", currency: "KRW", partition_kind: "CHILD_PROJECT", approved_amount: "1000.0000", reserved_amount: "0.0000", committed_amount: "100.0000", posted_amount: "50.0000", available_amount: "850.0000" }], views: { CONSOLIDATED: { approved: "1000.0000", available: "850.0000" } } },
  owner_requests: [REQUEST],
};
function response(payload: unknown, status = 200) { return new Response(JSON.stringify(payload), { status, headers: { "Content-Type": "application/json" } }); }
