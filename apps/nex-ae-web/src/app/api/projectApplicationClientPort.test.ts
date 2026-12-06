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
      if (init?.method === "POST") return response(APPLICATION, 201);
      return response({ schema_version: "ae_project_application_list.v1", items: [APPLICATION], next_cursor: null });
    }) as unknown as typeof globalThis.fetch;
    const client = createProjectApplicationClient({ mode: "fetch", baseUrl: "/ae-api", fetchImpl });

    expect((await client.list())[0]).toMatchObject({ projectRequestCode: "VO00R260001", name: "Project 신청", applicantSubjectId: "employee-1" });
    expect((await client.listNvtProjects())[0]).toEqual({ nvtProjectId: NVT_ID, nvtProjectCode: "NVT0", name: "NVT" });
    expect((await client.listCompanies())[0]).toEqual({ companyId: COMPANY_ID, companyCode: "VO00", name: "VO00 Company", functionalCurrency: "KRW" });
    expect((await client.listSubjects())[0]).toEqual({ subjectId: "employee-3", accountId: "1003", displayName: "홍길동", departmentCode: "DEV", departmentName: "개발팀" });
    await client.create(INPUT);
    await client.requestApproval("VO00R260001", 2);
    expect(fetchImpl).toHaveBeenCalledWith("/ae-api/api/v1/project-applications?limit=100", expect.objectContaining({ credentials: "include" }));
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
});

const NVT_ID = "47e623c0-2bb4-4c63-ac4f-2026eef209da";
const COMPANY_ID = "3c746864-fc1a-4df1-adab-eb7f9087b725";
const INPUT = {
  purpose_type: "D" as const,
  name: "Project 신청",
  project_manager_subject_id: "employee-3",
  initial_members: [{ subject_id: "employee-4", member_role: "MEMBER" as const }],
  start_date: "2027-01-01",
  end_date: null,
  currency: "KRW",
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
  parent_project_id: null,
  nvt_project_id: NVT_ID,
  company_id: COMPANY_ID,
  start_date: "2027-01-01",
  end_date: null,
  currency: "KRW",
  created_at: "2026-12-04T01:00:00Z",
  updated_at: "2026-12-04T01:00:00Z",
  submitted_at: null,
  decided_at: null,
};
const APPROVAL_RECEIPT = {
  schema_version: "eos_project_application_approval_receipt.v1",
  project_request_code: "VO00R260001",
  application_state: "SUBMITTED",
  approval_state: "PENDING",
  active_stage_order: 1,
  stage_count: 2,
};

function response(value: unknown, status = 200) {
  return new Response(JSON.stringify(value), { status, headers: { "Content-Type": "application/json" } });
}
