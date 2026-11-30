import { describe, expect, it, vi } from "vitest";

import { createElectronicApprovalClient } from "./electronicApprovalClientPort";

describe("electronic approval client port", () => {
  it("uses only the same-origin AE facade for catalog, revision, and submit", async () => {
    const fetchImpl = vi.fn(async (url: string) => {
      if (url.includes("catalog")) return response({ items: [DEFINITION] });
      if (url.includes(":preview-approval")) return response(PREVIEW);
      return response(DOCUMENT);
    }) as unknown as typeof globalThis.fetch;
    const client = createElectronicApprovalClient({ mode: "fetch", baseUrl: "/ae-api", fetchImpl });
    const catalog = await client.listCatalog();
    const preview = await client.previewApproval(DOCUMENT.document_id, PREVIEW.effective_at);
    await client.submit(DOCUMENT, preview, [{ stage_order: 1, subject_id: "lead-1" }]);
    expect(catalog[0].display_name_ko).toBe("기안서");
    expect(fetchImpl).toHaveBeenNthCalledWith(1, "/ae-api/api/v1/electronic-approval/catalog?renderer_version=1", expect.objectContaining({ credentials: "include" }));
    expect(String((fetchImpl as ReturnType<typeof vi.fn>).mock.calls[2][0])).toContain(":submit");
  });

  it("fails closed on malformed catalog and maps typed errors", async () => {
    const malformed = createElectronicApprovalClient({ mode: "fetch", fetchImpl: vi.fn(async () => response({ items: "unsafe" })) as unknown as typeof globalThis.fetch });
    await expect(malformed.listCatalog()).rejects.toMatchObject({ status: "ELECTRONIC_APPROVAL_RESPONSE_INVALID" });
    const denied = createElectronicApprovalClient({ mode: "fetch", fetchImpl: vi.fn(async () => response({ error_code: "DENIED", detail: "denied" }, 403)) as unknown as typeof globalThis.fetch });
    await expect(denied.listDocuments()).rejects.toMatchObject({ status: "DENIED", statusCode: 403 });
  });
});

const DEFINITION = {
  definition_id: "85000000-0000-4000-8000-000000000001", document_type_code: "GENERAL.MEMO.PROPOSE", display_name_ko: "기안서",
  aggregate_class: "NON_FINANCIAL_APPROVAL", amount_policy: "FORBIDDEN", project_policy: "OPTIONAL", privacy_classification: "INTERNAL",
  definition_digest: `sha256:${"a".repeat(64)}`,
  template_definition: { template_kind: "FIELD_LIST", title: { default: "기안서", editable: true, required: true }, fields: [{ key: "details", label: "내용", control: "MULTILINE_TEXT", required: true }] },
};
const DOCUMENT = {
  document_id: "85000000-0000-4000-8000-000000000002", definition_id: DEFINITION.definition_id,
  document_type_code: DEFINITION.document_type_code, company_id: "85000000-0000-4000-8000-000000000003",
  state: "DRAFT" as const, rejection_reason: null, version: 1, current_revision_no: 1,
  current_revision: { revision_id: "85000000-0000-4000-8000-000000000004", title: "기안서", project_code: null, payload: { details: "내용" }, content_hash: `sha256:${"b".repeat(64)}` },
};
const PREVIEW = {
  preview_hash: `sha256:${"c".repeat(64)}`, document_id: DOCUMENT.document_id, revision_no: 1, document_version: 1, effective_at: "2026-11-29T09:00:00Z",
  required_stages: [{ stage_order: 1, position_type: "TEAM_LEAD", candidates: [{ subject_id: "lead-1", display_name: "김 팀장", authority_hash: `sha256:${"d".repeat(64)}` }] }],
};
function response(payload: unknown, status = 200) { return new Response(JSON.stringify(payload), { status, headers: { "Content-Type": "application/json" } }); }
