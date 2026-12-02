import { describe, expect, it, vi } from "vitest";

import { createSpendExecutionClient } from "./spendExecutionClientPort";

describe("spend execution client", () => {
  it("uploads immutable evidence before recording the authoritative execution", async () => {
    const fetchImpl = vi.fn()
      .mockResolvedValueOnce(json({ attachment_batch_id: "batch-1" }, 201))
      .mockResolvedValueOnce(json({
        attachment: {
          media_type: "application/pdf",
          size_bytes: 8,
          content_sha256: "a".repeat(64),
        },
        resolution: { object_ref: "ae-voucher-object://receipt-1" },
      }, 201))
      .mockResolvedValueOnce(json({ state: "READY" }))
      .mockResolvedValueOnce(json({ state: "LOCKED" }))
      .mockResolvedValueOnce(json({
        spend_execution: {
          execution_id: "execution-1",
          state: "EVIDENCE_READY",
          spend_execution_no: "VO00E260000000000000001",
        },
        product_resume: { matched: true },
      }));
    const client = createSpendExecutionClient({
      mode: "fetch",
      baseUrl: "/ae-api",
      fetchImpl: fetchImpl as unknown as typeof fetch,
    });

    const receipt = await client.recordEvidence(input());

    expect(receipt.productResumeMatched).toBe(true);
    expect(fetchImpl).toHaveBeenCalledTimes(5);
    expect(fetchImpl.mock.calls.map(call => String(call[0]))).toEqual([
      "/ae-api/api/v1/voucher-attachments/batches",
      expect.stringContaining("/items"),
      expect.stringContaining("/finalize"),
      expect.stringContaining("/lock"),
      "/ae-api/api/v1/spend-executions:record-evidence",
    ]);
    expect(JSON.parse(String(fetchImpl.mock.calls[0][1].body))).toMatchObject({
      conversation_id: "81000000-0000-4000-8000-000000000001",
      interaction_id: "81000000-0000-4000-8000-000000000003",
    });
    expect(JSON.parse(String(fetchImpl.mock.calls[4][1].body))).toMatchObject({
      proposal_id: "81000000-0000-4000-8000-000000000001",
      evidence: {
        object_ref: "ae-voucher-object://receipt-1",
        content_sha256: "a".repeat(64),
      },
    });
  });

  it("fails closed when fetch is unavailable", () => {
    expect(() => createSpendExecutionClient({ mode: "fetch" })).toThrow("Fetch is unavailable");
  });

  it("does not report success before the Product wait resumes", async () => {
    const fetchImpl = vi.fn()
      .mockResolvedValueOnce(json({ attachment_batch_id: "batch-1" }, 201))
      .mockResolvedValueOnce(json({
        attachment: {
          media_type: "application/pdf",
          size_bytes: 8,
          content_sha256: "a".repeat(64),
        },
        resolution: { object_ref: "ae-voucher-object://receipt-1" },
      }, 201))
      .mockResolvedValueOnce(json({ state: "READY" }))
      .mockResolvedValueOnce(json({ state: "LOCKED" }))
      .mockResolvedValueOnce(json({
        spend_execution: {
          execution_id: "execution-1",
          state: "EVIDENCE_READY",
        },
        product_resume: { matched: false },
      }));
    const client = createSpendExecutionClient({
      mode: "fetch",
      baseUrl: "/ae-api",
      fetchImpl: fetchImpl as unknown as typeof fetch,
    });

    await expect(client.recordEvidence(input())).rejects.toMatchObject({
      status: "INVALID_RESPONSE",
    });
  });
});

function input() {
  return {
    proposalId: "81000000-0000-4000-8000-000000000001",
    envelopeId: "81000000-0000-4000-8000-000000000002",
    executionId: "81000000-0000-4000-8000-000000000003",
    executionDate: "2026-12-02",
    sourceType: "CORPORATE_CARD",
    sourceRef: "card-1",
    allocations: [{
      projectId: "project-1",
      projectCode: "VO00D260001",
      allocatedAmount: "1000000",
    }],
    evidenceId: "evidence-1",
    evidenceType: "CARD_RECEIPT",
    sourceIdentity: null,
    externalDocumentNo: "slip-1",
    issueDate: "2026-12-02",
    file: new File(["receipt"], "receipt.pdf", { type: "application/pdf" }),
  } as const;
}

function json(value: unknown, status = 200) {
  return new Response(JSON.stringify(value), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}
