import { describe, expect, it, vi } from "vitest";

import { createProjectApplicationClient, projectApplication, ProjectApplicationClientError } from "./projectApplicationClientPort";

describe("project application client port", () => {
  it("uses session-bound facade routes and projects stable business identities", async () => {
    const fetchImpl = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/api/v1/project-application-references/nvt-projects")) return response({
        schema_version: "ae_project_application_nvt_reference_list.v1",
        items: [{ nvt_project_id: NVT_ID, nvt_project_code: "NVT0", name: "NVT" }],
      });
      if (url.endsWith("/api/v1/project-application-references/legal-entities")) return response({
        schema_version: "ae_project_application_company_reference_list.v1",
        items: [{ company_id: COMPANY_ID, company_code: "VO00", name: "VO00 Company", functional_currency: "KRW" }],
      });
      if (url.endsWith("/api/v1/project-application-references/subjects")) return response({
        schema_version: "ae_project_application_subject_directory.v1",
        items: [{ subject_id: "employee-3", account_id: "1003", display_name: "홍길동", department_code: "DEV", department_name: "개발팀" }],
      });
      if (url.endsWith(":request-approval")) return response(APPROVAL_RECEIPT);
      if (url.endsWith(":admit-budget-detail")) return response({
        schema_version: "ae_project_initial_budget_detail_admission.v1",
        project_request_code: "VO00R260001",
        project_code: "VO00D260001",
        budget_readiness: "BUDGET_APPROVED",
        spending_authority: "AVAILABLE",
        detail_admission_hash: `sha256:${"2".repeat(64)}`,
      });
      if (init?.method === "POST") return response(APPLICATION, 201);
      return response({ schema_version: "ae_project_application_list.v1", items: [APPLICATION], next_cursor: null });
    }) as unknown as typeof globalThis.fetch;
    const client = createProjectApplicationClient({ mode: "fetch", baseUrl: "/ae-api", fetchImpl });

    expect((await client.list())[0]).toMatchObject({ projectRequestCode: "VO00R260001", name: "Project 신청", applicantSubjectId: "employee-1" });
    expect((await client.list(undefined, "BUDGET_DETAIL_REVIEW"))[0]).toMatchObject({ projectRequestCode: "VO00R260001" });
    expect((await client.listNvtProjects())[0]).toEqual({ nvtProjectId: NVT_ID, nvtProjectCode: "NVT0", name: "NVT" });
    expect((await client.listCompanies())[0]).toEqual({ companyId: COMPANY_ID, companyCode: "VO00", name: "VO00 Company", functionalCurrency: "KRW" });
    expect((await client.listSubjects())[0]).toEqual({ subjectId: "employee-3", accountId: "1003", displayName: "홍길동", departmentCode: "DEV", departmentName: "개발팀" });
    await client.create(INPUT);
    await expect(client.requestApproval("VO00R260001", 2)).resolves.toMatchObject({
      approvalCaseId: "00000000-0000-4000-8000-000000000001",
      applicationRevision: 1,
      approvalLineSummary: {
        counts: { approval: 1, consent: 1, reference: 1 },
        referenceSubjectIds: ["employee-4"],
        referenceDeliveryCount: 1,
      },
    });
    await expect(client.admitBudgetDetail("VO00R260001", BUDGET_INPUT)).resolves.toMatchObject({
      projectCode: "VO00D260001",
      spendingAuthority: "AVAILABLE",
    });
    expect(fetchImpl).toHaveBeenCalledWith("/ae-api/api/v1/project-applications?limit=100", expect.objectContaining({ credentials: "include" }));
    expect(fetchImpl).toHaveBeenCalledWith("/ae-api/api/v1/project-applications?limit=100&view=BUDGET_DETAIL_REVIEW", expect.objectContaining({ credentials: "include" }));
    expect(fetchImpl).toHaveBeenCalledWith("/ae-api/api/v1/project-applications", expect.objectContaining({ method: "POST", body: JSON.stringify(INPUT) }));
    expect(fetchImpl).toHaveBeenCalledWith(
      "/ae-api/api/v1/project-applications/VO00R260001:request-approval",
      expect.objectContaining({ method: "POST", body: JSON.stringify({ expected_version: 2 }) }),
    );
  });

  it("sends expected-version commands and fails closed on malformed responses", async () => {
    const fetchMock = vi.fn(async (_input: RequestInfo | URL, _init?: RequestInit) => response(APPLICATION));
    const client = createProjectApplicationClient({ mode: "fetch", fetchImpl: fetchMock as unknown as typeof globalThis.fetch });
    await client.revise("VO00R260001", 2, INPUT);
    await client.submit("VO00R260001", 3);
    expect(JSON.parse(String(fetchMock.mock.calls[0]?.[1]?.body))).toMatchObject({ expected_version: 2 });
    expect(JSON.parse(String(fetchMock.mock.calls[1]?.[1]?.body))).toEqual({ expected_version: 3 });

    const malformed = createProjectApplicationClient({ mode: "fetch", fetchImpl: vi.fn(async () => response({ schema_version: "bad", items: [] })) as unknown as typeof globalThis.fetch });
    await expect(malformed.list()).rejects.toBeInstanceOf(ProjectApplicationClientError);
  });

  it("admits only an internally consistent approved Project handoff", () => {
    const approved = {
      ...APPLICATION,
      state: "APPROVED",
      approved_project_code: "VO00D260001",
      handoff_readiness: {
        schema_version: "ae_project_handoff_readiness.v1",
        project_code: "VO00D260001",
        project_status: "ACTIVE",
        project_version: 1,
        authorization_sync_state: "IN_SYNC",
        agent_sync_state: "IN_SYNC",
        downstream_ready: true,
      },
    };
    expect(projectApplication(approved).handoffReadiness?.downstreamReady).toBe(true);
    expect(() => projectApplication({
      ...approved,
      handoff_readiness: { ...approved.handoff_readiness, agent_sync_state: "PENDING" },
    })).toThrow(ProjectApplicationClientError);
  });

  it("uploads Project evidence through the owner-scoped safe manifest route", async () => {
    const calls: string[] = [];
    const fetchImpl = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      calls.push(`${init?.method ?? "GET"} ${url}`);
      if (url.endsWith("/attachments/batches")) return response({ attachment_batch_id: BATCH_ID }, 201);
      if (url.endsWith("/items")) return response({ attachment_batch_id: BATCH_ID, attachment: {} }, 201);
      return response(ATTACHMENT_MANIFEST);
    }) as unknown as typeof globalThis.fetch;
    const client = createProjectApplicationClient({ mode: "fetch", baseUrl: "/ae-api", fetchImpl });
    const manifest = await client.uploadAttachments("VO00R260001", [new File(["scope"], "scope.pdf", { type: "application/pdf" })]);
    expect(manifest.attachment_count).toBe(1);
    expect(calls).toEqual([
      "POST /ae-api/api/v1/project-applications/VO00R260001/attachments/batches",
      `POST /ae-api/api/v1/project-applications/VO00R260001/attachments/batches/${BATCH_ID}/items`,
      `POST /ae-api/api/v1/project-applications/VO00R260001/attachments/batches/${BATCH_ID}/lock`,
    ]);
    expect(() => projectApplication({
      ...APPLICATION,
      attachment_manifest: {
        ...ATTACHMENT_MANIFEST,
        items: [{ ...ATTACHMENT_MANIFEST.items[0], object_ref: "private-ref" }],
      },
    })).toThrow(ProjectApplicationClientError);
  });

  it("turns a rejected application into a clean new draft revision", async () => {
    const rejected = {
      ...projectApplication(APPLICATION),
      state: "REJECTED" as const,
      currentRevision: 1,
      version: 4,
      submittedAt: "2026-12-01T00:00:00Z",
      decidedAt: "2026-12-02T00:00:00Z",
      rejectionReceipt: {
        rejectedAt: "2026-12-02T00:00:00Z",
        rejectionReason: "범위를 보완해 주세요.",
        stageOrder: 1,
      },
    };
    const client = createProjectApplicationClient({
      mode: "mock",
      applications: [rejected],
    });

    const revised = await client.revise(
      rejected.projectRequestCode,
      rejected.version,
      { ...INPUT, overview: "보완된 범위" },
    );

    expect(revised.state).toBe("DRAFT");
    expect(revised.currentRevision).toBe(2);
    expect(revised.rejectionReceipt).toBeNull();
    expect(revised.submittedAt).toBeNull();
    expect(revised.decidedAt).toBeNull();
  });
});

const NVT_ID = "47e623c0-2bb4-4c63-ac4f-2026eef209da";
const COMPANY_ID = "3c746864-fc1a-4df1-adab-eb7f9087b725";
const BATCH_ID = "00000000-0000-4000-8000-000000000099";
const INPUT = {
  purpose_type: "D" as const,
  name: "Project 신청",
  project_manager_subject_id: "employee-3",
  initial_members: [{ subject_id: "employee-4", member_role: "MEMBER" as const }],
  reference_subject_ids: ["employee-5"],
  start_date: "2027-01-01",
  end_date: null,
  currency: "KRW",
  overview: "Project 개요",
  attachment_manifest: null,
};
const BUDGET_INPUT = {
  schema_version: "eos_project_budget_intent.v1" as const,
  mode: "ACCOUNT_DETAILED" as const,
  requested_posting_policy: null,
  fiscal_year: 2027,
  effective_from: "2027-01-01",
  effective_until: null,
  rationale: "Reviewed detail",
  rough: null,
  account_lines: [{
    line_no: 1,
    account_code: "8110",
    currency: "KRW",
    amount: "1000000.0000",
    partition_intent: null,
    effective_from: "2027-01-01",
    effective_until: null,
    rationale: "External labor",
  }],
};
const APPLICATION = {
  schema_version: "ae_project_application.v1",
  project_request_code: "VO00R260001",
  approved_project_code: null,
  handoff_readiness: null,
  state: "DRAFT",
  purpose_type: "D",
  applicant_subject_id: "employee-1",
  project_owner_subject_id: "employee-2",
  project_manager_subject_id: "employee-3",
  current_revision: 1,
  version: 1,
  name: "Project 신청",
  initial_members: [{ subject_id: "employee-2", member_role: "OWNER" }, { subject_id: "employee-3", member_role: "MANAGER" }],
  reference_subject_ids: ["employee-5"],
  parent_project_id: null,
  nvt_project_id: NVT_ID,
  company_id: COMPANY_ID,
  start_date: "2027-01-01",
  end_date: null,
  currency: "KRW",
  overview: "Project 개요",
  attachment_manifest: null,
  rejection_receipt: null,
  created_at: "2026-12-04T01:00:00Z",
  updated_at: "2026-12-04T01:00:00Z",
  submitted_at: null,
  decided_at: null,
};
const APPROVAL_RECEIPT = {
  schema_version: "eos_project_application_approval_receipt.v1",
  approval_case_id: "00000000-0000-4000-8000-000000000001",
  project_request_code: "VO00R260001",
  application_revision: 1,
  application_state: "SUBMITTED",
  approval_state: "PENDING",
  active_stage_order: 1,
  stage_count: 2,
  approval_line_summary: {
    schema_version: "ae_project_application_approval_line_summary.v1",
    line_revision_id: "00000000-0000-4000-8000-000000000002",
    semantic_hash: `sha256:${"2".repeat(64)}`,
    counts: { approval: 1, consent: 1, reference: 1 },
    reference_subject_ids: ["employee-4"],
    reference_delivery_count: 1,
  },
};
const ATTACHMENT_MANIFEST = {
  schema_version: "ae_project_application_attachment_manifest.v1",
  attachment_batch_id: BATCH_ID,
  attachment_manifest_hash: `sha256:${"1".repeat(64)}`,
  attachment_count: 1,
  total_size_bytes: 5,
  items: [{
    attachment_id: "00000000-0000-4000-8000-000000000001",
    display_name: "scope.pdf",
    media_type: "application/pdf",
    size_bytes: 5,
    content_sha256: "0".repeat(64),
  }],
};

function response(value: unknown, status = 200) {
  return new Response(JSON.stringify(value), { status, headers: { "Content-Type": "application/json" } });
}
