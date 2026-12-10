import { describe, expect, it, vi } from "vitest";

import { createBusinessVoucherClient, type BusinessVoucherDraft } from "./businessVoucherClientPort";

describe("business voucher client port", () => {
  it("sends exact revision identity for explicit validation and accounting submit", async () => {
    const fetchImpl = vi.fn(async () => response({ status: "PASS" })) as unknown as typeof globalThis.fetch;
    const client = createBusinessVoucherClient({ mode: "fetch", baseUrl: "/ae-api", fetchImpl });
    await client.validate(DRAFT);
    await client.submit(DRAFT);

    expect(fetchImpl).toHaveBeenNthCalledWith(
      1,
      `/ae-api/api/v1/business-voucher-drafts/${DRAFT.candidate_id}:validate`,
      expect.objectContaining({ credentials: "include" }),
    );
    expect(JSON.parse(String((fetchImpl as ReturnType<typeof vi.fn>).mock.calls[1][1]?.body))).toEqual(
      expect.objectContaining({
        expected_version: 2,
        expected_revision: 2,
        expected_candidate_hash: DRAFT.candidate_hash,
        confirmed: true,
      }),
    );
  });

  it("fails closed on malformed owner lists", async () => {
    const client = createBusinessVoucherClient({
      mode: "fetch",
      fetchImpl: vi.fn(async () => response({ items: "unsafe" })) as unknown as typeof globalThis.fetch,
    });
    await expect(client.list()).rejects.toMatchObject({ status: "INVALID_RESPONSE" });
  });

  it("projects owner-scoped evidence routes through the configured AE base URL", async () => {
    const payload = {
      ...DRAFT,
      evidence_attachments: {
        attachment_count: 1,
        total_size_bytes: 2048,
        items: [{
          evidence_id: "e1000000-0000-4000-8000-000000000051",
          display_name: "tax-invoice.pdf",
          media_type: "application/pdf",
          size_bytes: 2048,
          content_sha256: "c".repeat(64),
          content_route: `/api/v1/business-voucher-drafts/${DRAFT.candidate_id}/evidence/e1000000-0000-4000-8000-000000000051/content?download=false`,
          download_route: `/api/v1/business-voucher-drafts/${DRAFT.candidate_id}/evidence/e1000000-0000-4000-8000-000000000051/content?download=true`,
        }],
      },
    };
    const client = createBusinessVoucherClient({
      mode: "fetch",
      baseUrl: "/ae-api",
      fetchImpl: vi.fn(async () => response({ items: [payload] })) as unknown as typeof globalThis.fetch,
    });

    const [draft] = await client.list();

    expect(draft.evidence_attachments.items[0]).toMatchObject({
      display_name: "tax-invoice.pdf",
      content_route: expect.stringMatching(/^\/ae-api\/api\/v1\/business-voucher-drafts\//),
      download_route: expect.stringContaining("download=true"),
    });
  });

  it("uploads correction evidence before revising a returned candidate", async () => {
    const returned = { ...DRAFT, state: "RETURNED_FOR_CORRECTION" as const };
    const fetchImpl = vi.fn()
      .mockResolvedValueOnce(response({ attachment_batch_id: "batch-1" }, 201))
      .mockResolvedValueOnce(response({
        attachment: {
          media_type: "application/pdf",
          size_bytes: 7,
          content_sha256: "d".repeat(64),
        },
        resolution: { object_ref: `objref:ae:voucher:${"e".repeat(64)}` },
      }, 201))
      .mockResolvedValueOnce(response({ state: "READY" }))
      .mockResolvedValueOnce(response({ state: "LOCKED" }))
      .mockResolvedValueOnce(response(returned));
    const client = createBusinessVoucherClient({
      mode: "fetch",
      baseUrl: "/ae-api",
      fetchImpl: fetchImpl as unknown as typeof fetch,
    });

    await client.revise(returned, {
      recognitionDate: returned.recognition_date,
      lines: returned.lines,
      correctionEvidenceFile: new File(["receipt"], "corrected.pdf", { type: "application/pdf" }),
    });

    expect(fetchImpl).toHaveBeenCalledTimes(5);
    expect(fetchImpl.mock.calls.map(call => String(call[0]))).toEqual([
      "/ae-api/api/v1/voucher-attachments/batches",
      expect.stringContaining("/items"),
      expect.stringContaining("/finalize"),
      expect.stringContaining("/lock"),
      `/ae-api/api/v1/business-voucher-drafts/${returned.candidate_id}`,
    ]);
    const command = JSON.parse(String(fetchImpl.mock.calls[4][1].body));
    expect(command.evidence_additions).toEqual([
      expect.objectContaining({
        evidence_type: "RECEIPT",
        display_name: "corrected.pdf",
        content_sha256: "d".repeat(64),
      }),
    ]);
  });

  it("omits correction evidence additions from an ordinary draft revision", async () => {
    const fetchImpl = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) => response(DRAFT));
    const client = createBusinessVoucherClient({
      mode: "fetch",
      baseUrl: "/ae-api",
      fetchImpl: fetchImpl as unknown as typeof fetch,
    });

    await client.revise(DRAFT, {
      recognitionDate: DRAFT.recognition_date,
      lines: DRAFT.lines,
    });

    const requestInit = fetchImpl.mock.calls[0]?.[1];
    expect(requestInit).toBeDefined();
    const command = JSON.parse(String(requestInit?.body));
    expect(command).not.toHaveProperty("evidence_additions");
  });
});

const DRAFT: BusinessVoucherDraft = {
  candidate_id: "d1000000-0000-4000-8000-000000000051",
  state: "DRAFT" as const,
  version: 2,
  current_revision_no: 2,
  candidate_hash: "sha256:" + "a".repeat(64),
  company_id: "31000000-0000-4000-8000-000000000001",
  project_code: "VO00D260001",
  recognition_date: "2026-11-26",
  transaction_currency: "KRW",
  source_kind: "EXPENSE_CLAIM",
  source_record_ref: "expense:51",
  business_work_code: "FL0004011",
  document_envelope_id: "d2000000-0000-4000-8000-000000000051",
  journey: {
    schema_version: "eos_business_journey.v1",
    journey_kind: "ACCOUNTING_VOUCHER",
    current_stage: "VOUCHER_REVIEW",
    terminal: false,
    approval_stage_count: null,
    steps: [
      { order: 1, code: "VOUCHER_REVIEW", label: "전표 검토", status: "CURRENT" },
      { order: 2, code: "ACCOUNTING_APPROVAL", label: "회계 결재", status: "UPCOMING" },
      { order: 3, code: "JOURNAL_POSTING", label: "총계정원장 반영", status: "UPCOMING" },
    ],
  },
  approved_document: null,
  evidence_attachments: { attachment_count: 0, total_size_bytes: 0, items: [] },
  lines: [],
  balance: { debit: "1000.0000", credit: "1000.0000", balanced: true },
};

function response(payload: unknown, status = 200) {
  return new Response(JSON.stringify(payload), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}
