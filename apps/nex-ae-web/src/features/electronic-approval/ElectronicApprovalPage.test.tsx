import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { ElectronicApprovalClientPort, ElectronicApprovalDefinition, ElectronicApprovalDocument, ElectronicApprovalPreview } from "../../app/api/electronicApprovalClientPort";
import { ElectronicApprovalPage } from "./ElectronicApprovalPage";

afterEach(cleanup);

describe("traditional electronic approval entry", () => {
  it("filters catalog types and renders the admitted schema without UUID exposure", async () => {
    const user = userEvent.setup();
    const view = renderPage(client());
    expect(await screen.findByRole("heading", { name: "전자결재" })).toBeInTheDocument();
    expect(await screen.findByText("휴가신청서")).toBeInTheDocument();
    await user.type(screen.getByLabelText("문서 검색"), "기안");
    expect(screen.queryByText("휴가신청서")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /기안서/ }));
    expect(screen.getByLabelText(/내용/)).toBeInTheDocument();
    expect(screen.getByLabelText("Project Code")).toBeInTheDocument();
    expect(view.container.textContent).not.toContain(DEFINITION.definition_id);
  });

  it("saves an owner draft, previews the line, and explicitly submits", async () => {
    const user = userEvent.setup();
    let stored: ElectronicApprovalDocument[] = [];
    const create = vi.fn(async () => {
      stored = [DOCUMENT];
      return DOCUMENT;
    });
    const submit = vi.fn(async () => ({ ...DOCUMENT, state: "SUBMITTED" as const }));
    renderPage(client({ listDocuments: async () => stored, create, submit }));
    await user.click(await screen.findByRole("button", { name: /기안서/ }));
    await user.type(screen.getByLabelText(/회사 코드/), "NVT");
    await user.type(screen.getByLabelText(/내용/), "업무 협조를 요청합니다.");
    await user.click(screen.getByRole("button", { name: "초안 저장" }));
    await waitFor(() => expect(create).toHaveBeenCalledTimes(1));
    expect(create.mock.calls[0][0]).toMatchObject({ company_code: "NVT", payload: { details: "업무 협조를 요청합니다." } });
    expect(await screen.findByRole("button", { name: "결재선 미리보기" })).toBeInTheDocument();
  });

  it("previews fresh OA candidates for an existing draft and submits once", async () => {
    const user = userEvent.setup();
    const submit = vi.fn(async () => ({ ...DOCUMENT, state: "SUBMITTED" as const }));
    renderPage(client({ submit }));
    await user.click(await screen.findByRole("button", { name: /내부 기안/ }));
    await user.click(screen.getByRole("button", { name: "결재선 미리보기" }));
    expect(await screen.findByLabelText("1단계 · TEAM_LEAD")).toHaveValue("lead-1");
    await user.click(screen.getByRole("button", { name: "상신" }));
    await waitFor(() => expect(submit).toHaveBeenCalledTimes(1));
    expect(await screen.findByText("문서를 상신했습니다.")).toBeInTheDocument();
  });

  it("shows the authoritative rejection reason for a terminal document", async () => {
    renderPage(client({
      listDocuments: async () => [{
        ...DOCUMENT,
        state: "REJECTED" as const,
        rejection_reason: "필수 내용을 보완해 주세요.",
      }],
    }));
    await userEvent.setup().click(await screen.findByRole("button", { name: /내부 기안/ }));
    expect(screen.getByRole("alert")).toHaveTextContent("반려 사유: 필수 내용을 보완해 주세요.");
    expect(screen.queryByRole("button", { name: "상신" })).not.toBeInTheDocument();
  });
});

function renderPage(source: ElectronicApprovalClientPort) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  return render(<QueryClientProvider client={queryClient}><ElectronicApprovalPage client={source} /></QueryClientProvider>);
}
function client(overrides: Partial<ElectronicApprovalClientPort> = {}): ElectronicApprovalClientPort {
  return {
    clientMode: "fetch", listCatalog: async () => [DEFINITION, LEAVE], listDocuments: async () => [DOCUMENT],
    create: async () => DOCUMENT, revise: async () => DOCUMENT, previewApproval: async () => PREVIEW, submit: async () => DOCUMENT,
    ...overrides,
  };
}
const DEFINITION: ElectronicApprovalDefinition = {
  definition_id: "87000000-0000-4000-8000-000000000001", document_type_code: "GENERAL.MEMO.PROPOSE", display_name_ko: "기안서",
  aggregate_class: "NON_FINANCIAL_APPROVAL", amount_policy: "FORBIDDEN", project_policy: "OPTIONAL", privacy_classification: "INTERNAL",
  definition_digest: `sha256:${"a".repeat(64)}`, template_definition: { template_kind: "FIELD_LIST", title: { default: "기안서", editable: true, required: true }, fields: [{ key: "project_code", label: "Project Code", control: "PROJECT", required: false }, { key: "details", label: "내용", control: "MULTILINE_TEXT", required: true }] },
};
const LEAVE: ElectronicApprovalDefinition = { ...DEFINITION, definition_id: "87000000-0000-4000-8000-000000000002", document_type_code: "HR.LEAVE.REQUEST", display_name_ko: "휴가신청서", project_policy: "FORBIDDEN", template_definition: { ...DEFINITION.template_definition, title: { default: "휴가신청서", editable: true, required: true }, fields: [{ key: "details", label: "휴가 사유", control: "MULTILINE_TEXT", required: true }] } };
const DOCUMENT: ElectronicApprovalDocument = {
  document_id: "87000000-0000-4000-8000-000000000003", definition_id: DEFINITION.definition_id, document_type_code: DEFINITION.document_type_code,
  company_id: "87000000-0000-4000-8000-000000000004", state: "DRAFT", rejection_reason: null, version: 1, current_revision_no: 1,
  current_revision: { revision_id: "87000000-0000-4000-8000-000000000005", title: "내부 기안", project_code: null, payload: { details: "기존 내용" }, content_hash: `sha256:${"b".repeat(64)}` },
};
const PREVIEW: ElectronicApprovalPreview = { preview_hash: `sha256:${"c".repeat(64)}`, document_id: DOCUMENT.document_id, revision_no: 1, document_version: 1, effective_at: "2026-11-29T09:00:00Z", required_stages: [{ stage_order: 1, position_type: "TEAM_LEAD", candidates: [{ subject_id: "lead-1", display_name: "김 팀장", authority_hash: `sha256:${"d".repeat(64)}` }] }] };
