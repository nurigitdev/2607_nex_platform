import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { ProjectBudgetClientPort, ProjectBudgetOverview } from "../../app/api/projectBudgetClientPort";
import { ProjectBudgetPage } from "./ProjectBudgetPage";

afterEach(cleanup);

describe("Project Budget page", () => {
  it("shows codes, posting policy, partitioned availability, and no authority UUIDs", async () => {
    const view = renderPage(client());
    expect(await screen.findByText("VO00G260001")).toBeInTheDocument();
    expect(screen.getByText("Mother·Child 병행")).toBeInTheDocument();
    expect(screen.getByText("VO00D260001")).toBeInTheDocument();
    expect(screen.getByText("Child Project")).toBeInTheDocument();
    expect(view.container.textContent).not.toContain(COMPANY_ID);
    expect(view.container.textContent).not.toContain(BOOK_ID);
  });

  it("creates a user-reviewed increase draft and submits an existing draft", async () => {
    const user = userEvent.setup();
    const source = client();
    renderPage(source);
    await screen.findByText("VO00G260001");
    await user.click(screen.getByRole("button", { name: "예산 변경 신청" }));
    fireEvent.change(screen.getByLabelText(/Project Code/), { target: { value: "vo00d260002" } });
    fireEvent.change(screen.getByLabelText(/계정과목 Code/), { target: { value: "8110" } });
    fireEvent.change(screen.getByLabelText(/금액 \(KRW\)/), { target: { value: "500000" } });
    fireEvent.change(screen.getByLabelText(/변경 사유/), { target: { value: "개발비 증액" } });
    await user.click(screen.getByRole("button", { name: "DRAFT 저장" }));
    expect(source.createRequest).toHaveBeenCalledWith(expect.objectContaining({
      company_id: COMPANY_ID,
      amendment_kind: "INCREASE",
      lines: [expect.objectContaining({ project_code: "VO00D260002", account_code: "8110", amount: "500000" })],
    }));
    await user.click(screen.getByRole("button", { name: "결재 상신" }));
    expect(source.submitRequest).toHaveBeenCalledWith(REQUEST_ID, 3);
  });

  it("supports posting-policy changes without amount lines", async () => {
    const user = userEvent.setup();
    const source = client();
    renderPage(source);
    await screen.findByText("VO00G260001");
    await user.click(screen.getByRole("button", { name: "예산 변경 신청" }));
    fireEvent.change(screen.getByLabelText("변경 유형"), { target: { value: "POLICY_CHANGE" } });
    fireEvent.change(screen.getByLabelText(/변경 사유/), { target: { value: "통제 강화" } });
    await user.click(screen.getByRole("button", { name: "DRAFT 저장" }));
    expect(source.createRequest).toHaveBeenCalledWith(expect.objectContaining({ amendment_kind: "POLICY_CHANGE", requested_posting_policy: "CHILD_ONLY", lines: [] }));
  });

  it("binds balanced transfer lines to the selected immutable source revision", async () => {
    const user = userEvent.setup();
    const source = client();
    renderPage(source);
    await screen.findByText("VO00G260001");
    await user.click(screen.getByRole("button", { name: "예산 변경 신청" }));
    fireEvent.change(screen.getByLabelText("변경 유형"), { target: { value: "TRANSFER" } });
    expect(screen.getByLabelText("감소 원천 예산")).toHaveDisplayValue("VO00D260001 · 8110");
    fireEvent.change(screen.getByLabelText(/Project Code/), { target: { value: "VO00D260002" } });
    fireEvent.change(screen.getByLabelText(/계정과목 Code/), { target: { value: "8120" } });
    fireEvent.change(screen.getByLabelText(/금액 \(KRW\)/), { target: { value: "100000" } });
    fireEvent.change(screen.getByLabelText(/변경 사유/), { target: { value: "예산 이체" } });
    await user.click(screen.getByRole("button", { name: "DRAFT 저장" }));
    const lines = source.createRequest.mock.calls[0]?.[0].lines;
    expect(lines).toEqual([
      expect.objectContaining({ change_direction: "DECREASE", project_code: "VO00D260001", current_budget_id: BUDGET_ID, current_binding_id: BINDING_ID, amount: "100000" }),
      expect.objectContaining({ change_direction: "INCREASE", project_code: "VO00D260002", account_code: "8120", amount: "100000" }),
    ]);
  });
});

function renderPage(source: ProjectBudgetClientPort) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 }, mutations: { retry: false } } });
  return render(<QueryClientProvider client={queryClient}><ProjectBudgetPage client={source} /></QueryClientProvider>);
}

function client(): ProjectBudgetClientPort & { createRequest: ReturnType<typeof vi.fn>; submitRequest: ReturnType<typeof vi.fn> } {
  const createRequest = vi.fn(async () => OVERVIEW.ownerRequests[0]);
  const submitRequest = vi.fn(async () => ({ ...OVERVIEW.ownerRequests[0], state: "SUBMITTED", version: 4 }));
  return { clientMode: "fetch", getOverview: async () => OVERVIEW, createRequest, submitRequest };
}

const COMPANY_ID = "3c746864-fc1a-4df1-adab-eb7f9087b725";
const BOOK_ID = "71f0f978-11b0-4134-9a95-76b41a30ed5c";
const BUDGET_ID = "91f0f978-11b0-4134-9a95-76b41a30ed5c";
const BINDING_ID = "92f0f978-11b0-4134-9a95-76b41a30ed5c";
const REQUEST_ID = "73d19ba6-17c0-4f44-a0de-8d22e3547dc2";
const OVERVIEW: ProjectBudgetOverview = {
  fiscalYear: 2026,
  companies: [{ companyId: COMPANY_ID, companyCode: "VO00", name: "누리보이스", functionalCurrency: "KRW" }],
  selectedCompany: { companyId: COMPANY_ID, companyCode: "VO00", name: "누리보이스", functionalCurrency: "KRW" },
  budgetBook: { budgetBookId: BOOK_ID, bookVersion: 2, motherProjectCode: "VO00G260001", postingPolicy: "MOTHER_AND_CHILD", state: "ACTIVE" },
  lines: [{ budgetId: BUDGET_ID, budgetVersion: 1, bindingId: BINDING_ID, bindingVersion: 1, projectCode: "VO00D260001", accountCode: "8110", currency: "KRW", partitionKind: "CHILD_PROJECT", approvedAmount: "1000000.0000", reservedAmount: "0.0000", committedAmount: "100000.0000", postedAmount: "50000.0000", availableAmount: "850000.0000" }],
  views: { DIRECT: { approved: "0.0000", posted: "0.0000", available: "0.0000" }, CHILDREN: { approved: "1000000.0000", posted: "50000.0000", available: "850000.0000" }, CONSOLIDATED: { approved: "1000000.0000", posted: "50000.0000", available: "850000.0000" } },
  ownerRequests: [{ requestId: REQUEST_ID, amendmentKind: "INCREASE", state: "DRAFT", version: 3, currentRevisionNo: 1, rationale: "증액 요청" }],
};
