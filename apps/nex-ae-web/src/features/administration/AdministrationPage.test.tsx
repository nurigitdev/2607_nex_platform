import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { AdministrationClientPort } from "../../app/api/administrationClientPort";
import { PlatformAdministrationPage, TenantAdministrationPage } from "./AdministrationPage";

function client(overrides: Partial<AdministrationClientPort> = {}): AdministrationClientPort {
  return {
    clientMode: "mock",
    getCapabilities: vi.fn(async () => ({
      tenantId: "VO00", platformTenantAdmin: false, platformObserve: false, platformControl: false,
      tenantIdentityAdmin: true, tenantAuthorizationAdmin: true, tenantAuthorizationRead: true,
      tenantOrganizationRead: true, tenantOrganizationAdmin: true,
      tenantAuditRead: true, tenantObserve: true,
    })),
    provisionTenant: vi.fn(async () => ({})), transitionTenant: vi.fn(async () => ({})),
    createUser: vi.fn(async () => ({})), transitionUser: vi.fn(async () => ({})),
    getAuthorization: vi.fn(async () => ({ roles: [{ role_id: "finance", display_name: "회계", status: "ACTIVE" }], groups: [{ group_id: "reviewers", display_name: "검토자", status: "ACTIVE" }] })),
    upsertRole: vi.fn(async () => ({})), upsertGroup: vi.fn(async () => ({})),
    getOrganization: vi.fn(async () => ({ org_units: [{ org_unit_id: "unit-company", org_unit_code: "VO00", name: "VO00 회사", org_unit_type: "COMPANY", parent_org_unit_id: null, status: "ACTIVE", version: 1 }, { org_unit_id: "unit-fin", org_unit_code: "FIN", name: "재무팀", org_unit_type: "TEAM", parent_org_unit_id: "unit-company", status: "ACTIVE", version: 1 }], positions: [], memberships: [{ org_membership_id: "membership-1", org_unit_id: "unit-fin", principal_id: "EMP-1", membership_kind: "PRIMARY", status: "ACTIVE", version: 1 }], position_assignments: [] })),
    createOrgUnit: vi.fn(async () => ({})), reviseOrgUnit: vi.fn(async () => ({})), createPosition: vi.fn(async () => ({})),
    assignOrganizationMembership: vi.fn(async () => ({})), transitionOrganizationMembership: vi.fn(async () => ({})),
    assignPosition: vi.fn(async () => ({})), transitionPositionAssignment: vi.fn(async () => ({})),
    getAccessEvents: vi.fn(async () => [{ event_id: "event-1", occurred_at: "2026-12-01T02:00:00Z", subject_ref: { type: "oa.user", id: "EMP-1" }, subject_identity: { account_id: "EMP-1", display_name: "홍길동" }, event_type: "LOGIN_SUCCEEDED", outcome: "SUCCESS" }]),
    getObservability: vi.fn(async () => ({
      projection_schema_version: "ag_tenant_observability.v1",
      services: { "nex-cx": { availability: "AVAILABLE", storage: { active_document_count: 3, active_storage_bytes: 2048 }, index: { status: "READY", chunk_count: 8 } }, "nex-mo": { availability: "AVAILABLE", capabilities: [{ capability: "generation", availability: "AVAILABLE" }] } },
      operations: {
        projection_schema_version: "ag_tenant_safe_issues.v1", projection_status: "PARTIAL",
        service_statuses: { "nex-ae-api": { availability: "AVAILABLE", last_observed_at: "2026-12-17T07:00:00Z" }, "nex-eos": { availability: "DEGRADED", last_observed_at: "2026-12-17T07:30:00Z" } },
        issues: [{ service_id: "nex-eos", event_code: "ACCOUNTING.POSTING.FAILED", category: "SERVICE", severity_band: "ERROR", current_status: "ACTIVE", last_observed_at: "2026-12-17T07:30:00Z", occurrence_band: "1-2", support_correlation_reference: "sha256:1234567890abcdef1234567890abcdef" }],
        public_incidents: [{ incident_ref: "sha256:abcdef1234567890", status: "INVESTIGATING", last_observed_at: "2026-12-17T07:40:00Z" }],
        pagination: { limit: 25, returned: 1, has_more: false, next_cursor: null },
      },
    })),
    ...overrides,
  };
}

describe("role-aware administration pages", () => {
  it("renders Tenant administration workflows and privacy-safe status", async () => {
    const source = client();
    render(<TenantAdministrationPage client={source} />);
    expect(await screen.findByRole("heading", { name: "Tenant 관리" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "사용자 계정" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: "Role과 Group" }));
    expect(await screen.findByText("finance")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: "조직도" }));
    expect(screen.getByText("VO00 회사")).toBeInTheDocument();
    expect(screen.getAllByText("재무팀").length).toBeGreaterThan(0);
    expect(screen.getByText("EMP-1")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: "접속 이력 1건" }));
    expect(screen.getByText("LOGIN_SUCCEEDED")).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "계정" })).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "이름" })).toBeInTheDocument();
    expect(screen.getByText("EMP-1")).toBeInTheDocument();
    expect(screen.getByText("홍길동")).toBeInTheDocument();
    expect(screen.getByText("2026/12/01 11:00:00")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: "서비스 상태" }));
    expect(screen.getByText("CX 저장·색인")).toBeInTheDocument();
    expect(screen.getByText("ACCOUNTING.POSTING.FAILED")).toBeInTheDocument();
    expect(screen.getByText("공개 Incident 안내")).toBeInTheDocument();
    expect(screen.queryByText(/raw message|private.module|container|endpoint/i)).toBeNull();
    expect(document.body.textContent).not.toMatch(/endpoint|model_revision|service_token|object_ref/i);
  });

  it("keeps Tenant operations pagination server-bound without a mutable Tenant selector", async () => {
    const getObservability = vi.fn(async () => ({
      projection_schema_version: "ag_tenant_observability.v1",
      services: { "nex-cx": { availability: "AVAILABLE", storage: {}, index: {} }, "nex-mo": { availability: "AVAILABLE", capabilities: [] } },
      operations: { projection_status: "READY", service_statuses: {}, issues: [], public_incidents: [], pagination: { returned: 0, next_cursor: null } },
    }));
    render(<TenantAdministrationPage client={client({ getObservability })} />);
    await screen.findByRole("heading", { name: "Tenant 관리" });
    await userEvent.click(screen.getByRole("tab", { name: "서비스 상태" }));
    await userEvent.selectOptions(screen.getByLabelText("조회 기간"), "72");

    await waitFor(() => expect(getObservability).toHaveBeenLastCalledWith("VO00", { windowHours: 72, cursor: null, limit: 25 }));
    expect(screen.queryByLabelText(/Tenant ID|Tenant 선택/)).toBeNull();
    expect(screen.queryByRole("button", { name: /purge|삭제|재실행|제어/i })).toBeNull();
  });

  it("keeps organization administration available when an optional projection fails", async () => {
    const source = client({ getObservability: vi.fn(async () => { throw new Error("observability unavailable"); }) });
    render(<TenantAdministrationPage client={source} />);
    expect(await screen.findByRole("heading", { name: "Tenant 관리" })).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("observability unavailable");
    await userEvent.click(screen.getByRole("tab", { name: "조직도" }));
    expect(screen.getByText("VO00 회사")).toBeInTheDocument();
    expect(screen.getAllByText("재무팀").length).toBeGreaterThan(0);
  });

  it("creates a user and explains soft suspension", async () => {
    const source = client();
    const user = userEvent.setup();
    render(<TenantAdministrationPage client={source} />);
    await screen.findByRole("heading", { name: "Tenant 관리" });
    await user.type(screen.getAllByLabelText(/^사번/)[0], "EMP-2");
    await user.type(screen.getByLabelText(/^이름/), "홍길동");
    await user.type(screen.getByLabelText(/Credential Bootstrap Ref/), "credential:EMP-2");
    await user.click(screen.getByRole("button", { name: "사용자 추가" }));
    await waitFor(() => expect(source.createUser).toHaveBeenCalled());
    expect(source.createUser).toHaveBeenCalledWith(
      "VO00",
      expect.objectContaining({ authority_profile: "ORDINARY_USER" }),
    );
    expect(screen.getByText(/물리 삭제가 아니라 접근 정지/)).toBeInTheDocument();
  });

  it("offers explicit attendance profiles without upgrading the ordinary default", async () => {
    const source = client();
    const user = userEvent.setup();
    render(<TenantAdministrationPage client={source} />);
    await screen.findByRole("heading", { name: "Tenant 관리" });
    const profiles = screen.getByLabelText(/^권한 프로필/);
    expect(profiles).toHaveValue("ORDINARY_USER");
    expect(screen.getByRole("option", { name: "근태 본인 조회" })).toHaveValue("ATTENDANCE_EMPLOYEE");
    expect(screen.getByRole("option", { name: "근태 조직 조회" })).toHaveValue("ATTENDANCE_MANAGER");
    expect(screen.getByRole("option", { name: "휴가 취소 신청" })).toHaveValue("LEAVE_CANCELLATION_EMPLOYEE");
    expect(screen.getByRole("option", { name: "휴가 취소 반영 복구" })).toHaveValue("LEAVE_CANCELLATION_OPERATOR");
    expect(screen.getByRole("option", { name: "HR 문서 신청" })).toHaveValue("HR_DOCUMENT_REQUESTER");
    expect(screen.getByRole("option", { name: "HR 합의 승인자" })).toHaveValue("HR_CONSENT_APPROVER");
    await user.selectOptions(profiles, "ATTENDANCE_OPERATOR");
    await user.type(screen.getAllByLabelText(/^사번/)[0], "HR-OP");
    await user.type(screen.getByLabelText(/^이름/), "근태 운영자");
    await user.type(screen.getByLabelText(/Credential Bootstrap Ref/), "credential:hr-operator");
    await user.click(screen.getByRole("button", { name: "사용자 추가" }));
    await waitFor(() => expect(source.createUser).toHaveBeenCalledWith("VO00", expect.objectContaining({ authority_profile: "ATTENDANCE_OPERATOR" })));
  });

  it.each(["HR_DOCUMENT_REQUESTER", "HR_CONSENT_APPROVER"])("submits explicitly chosen %s without changing the default", async profile => {
    const source = client();
    const user = userEvent.setup();
    render(<TenantAdministrationPage client={source} />);
    await screen.findByRole("heading", { name: "Tenant 관리" });
    expect(screen.getByLabelText(/^권한 프로필/)).toHaveValue("ORDINARY_USER");
    await user.selectOptions(screen.getByLabelText(/^권한 프로필/), profile);
    await user.type(screen.getAllByLabelText(/^사번/)[0], "HR-USER");
    await user.type(screen.getByLabelText(/^이름/), "HR 사용자");
    await user.type(screen.getByLabelText(/Credential Bootstrap Ref/), "credential:hr-user");
    await user.click(screen.getByRole("button", { name: "사용자 추가" }));
    await waitFor(() => expect(source.createUser).toHaveBeenCalledWith("VO00", expect.objectContaining({ authority_profile: profile })));
  });

  it("falls back to the subject reference for unmatched audit identities", async () => {
    const source = client({
      getAccessEvents: vi.fn(async () => [{ event_id: "event-legacy", occurred_at: "invalid", subject_ref: { type: "oa.user", id: "EMP-LEGACY" }, event_type: "LOGIN_FAILED", outcome: "BLOCKED" }]),
    });
    render(<TenantAdministrationPage client={source} />);
    await screen.findByRole("heading", { name: "Tenant 관리" });
    await userEvent.click(screen.getByRole("tab", { name: "접속 이력 1건" }));
    const account = screen.getByText("EMP-LEGACY");
    const cells = within(account.closest("tr") as HTMLTableRowElement).getAllByRole("cell");
    expect(cells[0]).toHaveTextContent("-");
    expect(cells[2]).toHaveTextContent("-");
  });

  it("paginates long access history without dropping audit records", async () => {
    const events = Array.from({ length: 30 }, (_, index) => ({
      event_id: `event-${index + 1}`,
      occurred_at: `2026-12-01T${String(index % 24).padStart(2, "0")}:00:00Z`,
      subject_ref: { type: "oa.user", id: `EMP-${index + 1}` },
      subject_identity: { account_id: `EMP-${index + 1}`, display_name: `사용자 ${index + 1}` },
      event_type: "LOGIN_SUCCEEDED",
      outcome: "SUCCESS",
    }));
    render(<TenantAdministrationPage client={client({ getAccessEvents: vi.fn(async () => events) })} />);
    await screen.findByRole("heading", { name: "Tenant 관리" });
    await userEvent.click(screen.getByRole("tab", { name: "접속 이력 30건" }));

    expect(screen.getByText("1-25 / 30건")).toBeInTheDocument();
    expect(screen.getByText("EMP-1")).toBeInTheDocument();
    expect(screen.queryByText("EMP-26")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "다음" }));
    expect(screen.getByText("26-30 / 30건")).toBeInTheDocument();
    expect(screen.getByText("EMP-26")).toBeInTheDocument();
    expect(screen.queryByText("EMP-1")).toBeNull();
  });

  it("renders Platform lifecycle controls only with Platform authority", async () => {
    const admitted = client({ getCapabilities: vi.fn(async () => ({ tenantId: "PLAT", platformTenantAdmin: true, platformObserve: true, platformControl: false, tenantIdentityAdmin: false, tenantAuthorizationAdmin: false, tenantAuthorizationRead: false, tenantOrganizationRead: false, tenantOrganizationAdmin: false, tenantAuditRead: false, tenantObserve: false })) });
    const { rerender } = render(<PlatformAdministrationPage client={admitted} />);
    expect(await screen.findByRole("heading", { name: "Platform 관리" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Tenant 생성" })).toBeInTheDocument();
    const denied = client({ getCapabilities: vi.fn(async () => ({ tenantId: "VO00", platformTenantAdmin: false, platformObserve: false, platformControl: false, tenantIdentityAdmin: true, tenantAuthorizationAdmin: false, tenantAuthorizationRead: false, tenantOrganizationRead: false, tenantOrganizationAdmin: false, tenantAuditRead: false, tenantObserve: false })) });
    rerender(<PlatformAdministrationPage client={denied} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("접근할 권한이 없습니다");
  });

  it("submits the first Tenant administrator bootstrap reference", async () => {
    const source = client({ getCapabilities: vi.fn(async () => ({ tenantId: "PLAT", platformTenantAdmin: true, platformObserve: true, platformControl: true, tenantIdentityAdmin: false, tenantAuthorizationAdmin: false, tenantAuthorizationRead: false, tenantOrganizationRead: false, tenantOrganizationAdmin: false, tenantAuditRead: false, tenantObserve: false })) });
    const user = userEvent.setup();
    render(<PlatformAdministrationPage client={source} />);
    await screen.findByRole("heading", { name: "Platform 관리" });
    await user.type(screen.getAllByLabelText(/^Tenant ID/)[0], "VO8M");
    await user.type(screen.getByLabelText(/^Tenant 이름/), "Protected Tenant");
    await user.type(screen.getByLabelText(/^최초 관리자 사번/), "TENANT-ADMIN");
    await user.type(screen.getByLabelText(/^최초 관리자 이름/), "Tenant Administrator");
    await user.type(screen.getByLabelText(/^최초 관리자 Credential Bootstrap Ref/), "oa.invitation:w80-ca00m9");
    await user.click(screen.getByRole("button", { name: "Tenant 생성" }));
    await waitFor(() => expect(source.provisionTenant).toHaveBeenCalled());
    expect(source.provisionTenant).toHaveBeenCalledWith(expect.objectContaining({
      tenant_id: "VO8M",
      credential_bootstrap_ref: "oa.invitation:w80-ca00m9",
    }));
  });
});
