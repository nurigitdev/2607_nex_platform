export interface SpendAllocationInput {
  readonly projectId: string;
  readonly projectCode: string;
  readonly allocatedAmount: string;
}

export interface SpendExecutionReviewInput {
  readonly proposalId: string;
  readonly envelopeId: string;
  readonly executionId: string;
  readonly executionDate: string;
  readonly sourceType: string;
  readonly sourceRef: string | null;
  readonly allocations: readonly SpendAllocationInput[];
  readonly evidenceId: string;
  readonly evidenceType: string;
  readonly sourceIdentity: string | null;
  readonly externalDocumentNo: string | null;
  readonly issueDate: string | null;
  readonly file: File;
}

export interface SpendExecutionReviewReceipt {
  readonly executionId: string;
  readonly state: "EVIDENCE_READY";
  readonly spendExecutionNo: string | null;
  readonly productResumeMatched: boolean;
}

export interface SpendExecutionClientPort {
  readonly clientMode: "mock" | "fetch";
  readonly recordEvidence: (
    input: SpendExecutionReviewInput,
  ) => Promise<SpendExecutionReviewReceipt>;
}

export class SpendExecutionClientError extends Error {
  readonly status: string;
  readonly statusCode: number | null;

  constructor(
    message: string,
    status = "SPEND_EXECUTION_REQUEST_FAILED",
    statusCode: number | null = null,
  ) {
    super(message);
    this.name = "SpendExecutionClientError";
    this.status = status;
    this.statusCode = statusCode;
  }
}

export function createSpendExecutionClient({
  mode,
  baseUrl = "",
  fetchImpl,
}: {
  readonly mode: "mock" | "fetch";
  readonly baseUrl?: string;
  readonly fetchImpl?: typeof globalThis.fetch;
}): SpendExecutionClientPort {
  if (mode === "mock") return createMockClient();
  if (typeof fetchImpl !== "function") {
    throw new SpendExecutionClientError("Fetch is unavailable.", "FETCH_UNAVAILABLE");
  }

  async function jsonRequest(path: string, init?: RequestInit) {
    const response = await fetchImpl!(`${baseUrl}${path}`, {
      credentials: "include",
      headers: { Accept: "application/json", "Content-Type": "application/json" },
      ...init,
    });
    const payload = await readJson(response);
    if (!response.ok) throw requestError(payload, response.status);
    return payload;
  }

  const client: SpendExecutionClientPort = {
    clientMode: "fetch",
    async recordEvidence(input) {
      const batchId = crypto.randomUUID();
      await jsonRequest("/api/v1/voucher-attachments/batches", {
        method: "POST",
        body: JSON.stringify({
          attachment_batch_id: batchId,
          conversation_id: input.proposalId,
          interaction_id: input.executionId,
        }),
      });
      const form = new FormData();
      form.append("attachment_id", input.evidenceId);
      form.append("file", input.file);
      const uploadedResponse = await fetchImpl(
        `${baseUrl}/api/v1/voucher-attachments/batches/${encodeURIComponent(batchId)}/items`,
        { method: "POST", credentials: "include", headers: { Accept: "application/json" }, body: form },
      );
      const uploaded = await readJson(uploadedResponse);
      if (!uploadedResponse.ok) throw requestError(uploaded, uploadedResponse.status);
      await jsonRequest(`/api/v1/voucher-attachments/batches/${encodeURIComponent(batchId)}/finalize`, { method: "POST" });
      await jsonRequest(`/api/v1/voucher-attachments/batches/${encodeURIComponent(batchId)}/lock`, { method: "POST" });

      const attachment = object(uploaded.attachment);
      const resolution = object(uploaded.resolution);
      const response = await jsonRequest("/api/v1/spend-executions:record-evidence", {
        method: "POST",
        body: JSON.stringify({
          proposal_id: input.proposalId,
          envelope_id: input.envelopeId,
          execution_id: input.executionId,
          execution_date: input.executionDate,
          source_type: input.sourceType,
          source_ref: input.sourceRef,
          allocations: input.allocations.map(item => ({
            project_id: item.projectId,
            project_code: item.projectCode,
            allocated_amount: item.allocatedAmount,
          })),
          evidence: {
            evidence_id: input.evidenceId,
            evidence_type: input.evidenceType,
            object_ref: text(resolution.object_ref),
            display_name: input.file.name,
            media_type: text(attachment.media_type),
            size_bytes: integer(attachment.size_bytes),
            content_sha256: text(attachment.content_sha256),
            source_identity: input.sourceIdentity,
            external_document_no: input.externalDocumentNo,
            issue_date: input.issueDate,
            evidence_amount: null,
            evidence_currency: null,
          },
        }),
      });
      const spend = object(response.spend_execution);
      const resume = object(response.product_resume);
      if (spend.state !== "EVIDENCE_READY") throw invalidResponse();
      if (resume.matched !== true) throw invalidResponse();
      return Object.freeze({
        executionId: text(spend.execution_id),
        state: "EVIDENCE_READY" as const,
        spendExecutionNo: typeof spend.spend_execution_no === "string"
          ? spend.spend_execution_no
          : null,
        productResumeMatched: resume.matched === true,
      });
    },
  };
  return Object.freeze(client);
}

function createMockClient(): SpendExecutionClientPort {
  return Object.freeze({
    clientMode: "mock" as const,
    async recordEvidence(input: SpendExecutionReviewInput) {
      return Object.freeze({
        executionId: input.executionId,
        state: "EVIDENCE_READY" as const,
        spendExecutionNo: "VO00E260000000000000001",
        productResumeMatched: true,
      });
    },
  });
}

async function readJson(response: Response): Promise<Record<string, unknown>> {
  try {
    return object(await response.json());
  } catch {
    throw invalidResponse();
  }
}

function requestError(payload: Record<string, unknown>, statusCode: number) {
  return new SpendExecutionClientError(
    typeof payload.detail === "string" ? payload.detail : "비용 집행 요청을 처리하지 못했습니다.",
    typeof payload.error_code === "string" ? payload.error_code : "SPEND_EXECUTION_REQUEST_FAILED",
    statusCode,
  );
}

function object(value: unknown): Record<string, unknown> {
  if (typeof value !== "object" || value === null || Array.isArray(value)) throw invalidResponse();
  return value as Record<string, unknown>;
}

function text(value: unknown): string {
  if (typeof value !== "string" || !value) throw invalidResponse();
  return value;
}

function integer(value: unknown): number {
  if (!Number.isInteger(value) || Number(value) < 0) throw invalidResponse();
  return Number(value);
}

function invalidResponse() {
  return new SpendExecutionClientError("비용 집행 응답이 올바르지 않습니다.", "INVALID_RESPONSE");
}
