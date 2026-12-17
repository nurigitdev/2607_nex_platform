import { describe, expect, it, vi } from "vitest";

import {
  AdministrationClientError,
  createAdministrationClient,
  projectCapabilities,
} from "./administrationClientPort";

const CAPABILITIES = {
  projection_schema_version: "ae_administration_capabilities.v1",
  tenant_ref: { type: "oa.tenant", id: "VO00" },
  capabilities: {
    platform_tenant_admin: false,
    platform_observe: false,
    platform_control: false,
    tenant_identity_admin: true,
    tenant_authorization_admin: true,
    tenant_authorization_read: true,
    tenant_organization_read: true,
    tenant_organization_admin: true,
    tenant_audit_read: true,
    tenant_observe: true,
  },
};

describe("administration client", () => {
  it("projects server-issued capability booleans without role inference", () => {
    expect(projectCapabilities(CAPABILITIES)).toEqual({
      tenantId: "VO00",
      platformTenantAdmin: false,
      platformObserve: false,
      platformControl: false,
      tenantIdentityAdmin: true,
      tenantAuthorizationAdmin: true,
      tenantAuthorizationRead: true,
      tenantOrganizationRead: true,
      tenantOrganizationAdmin: true,
      tenantAuditRead: true,
      tenantObserve: true,
    });
    expect(() => projectCapabilities({ roles: ["admin"] })).toThrow(AdministrationClientError);
  });

  it("uses same-origin AE facade paths and includes browser credentials", async () => {
    const fetchImpl = vi.fn(async (input: RequestInfo | URL, _init?: RequestInit) => new Response(
      JSON.stringify(String(input).endsWith("capabilities") ? CAPABILITIES : { response_schema_version: "test.v1" }),
      { status: 200, headers: { "Content-Type": "application/json" } },
    ));
    const client = createAdministrationClient({ mode: "fetch", baseUrl: "/ae-api", fetchImpl });
    await client.getCapabilities();
    await client.createUser("VO00", { command_id: "one" });
    await client.getUser("VO00", "EMP 1");
    await client.updateUser("VO00", "EMP 1", { command_id: "name" });
    await client.transitionUser("VO00", "EMP 1", { command_id: "two" });
    await client.getEmployeeProfile("VO00", "EMP 1");
    await client.updateEmployeeProfile("VO00", "EMP 1", { expected_version: 1 });
    await client.getOrganization("VO00");
    await client.getObservability("VO00", { windowHours: 72, cursor: "cursor/value", limit: 25 });

    expect(fetchImpl.mock.calls[0][0]).toBe("/ae-api/api/v1/administration/capabilities");
    expect(fetchImpl.mock.calls[1][0]).toBe("/ae-api/api/v1/administration/tenants/VO00/users");
    expect(fetchImpl.mock.calls[2][0]).toBe("/ae-api/api/v1/administration/tenants/VO00/users/EMP%201");
    expect(fetchImpl.mock.calls[3][0]).toBe("/ae-api/api/v1/administration/tenants/VO00/users/EMP%201");
    expect(fetchImpl.mock.calls[4][0]).toBe("/ae-api/api/v1/administration/tenants/VO00/users/EMP%201/lifecycle");
    expect(fetchImpl.mock.calls[5][0]).toBe("/ae-api/api/v1/administration/tenants/VO00/employee-directory/EMP%201");
    expect(fetchImpl.mock.calls[6][0]).toBe("/ae-api/api/v1/administration/tenants/VO00/employee-directory/EMP%201");
    expect(fetchImpl.mock.calls[7][0]).toBe("/ae-api/api/v1/administration/tenants/VO00/organization");
    expect(fetchImpl.mock.calls[8][0]).toBe("/ae-api/api/v1/administration/tenants/VO00/observability?window_hours=72&cursor=cursor%2Fvalue&limit=25");
    expect(fetchImpl.mock.calls[0][1]).toMatchObject({ credentials: "include" });
  });

  it("maps denial, network failure, and malformed capabilities", async () => {
    const denied = createAdministrationClient({
      mode: "fetch",
      fetchImpl: vi.fn(async () => new Response(JSON.stringify({ error_code: "OA_DENIED" }), { status: 403 })),
    });
    await expect(denied.getAuthorization("VO00")).rejects.toMatchObject({ statusCode: 403, status: "OA_DENIED" });
    const unavailable = createAdministrationClient({ mode: "fetch", fetchImpl: vi.fn(async () => { throw new Error("private"); }) });
    await expect(unavailable.getCapabilities()).rejects.toMatchObject({ status: "NETWORK_ERROR", retryable: true });
    const malformed = createAdministrationClient({ mode: "fetch", fetchImpl: vi.fn(async () => new Response("{}", { status: 200 })) });
    await expect(malformed.getCapabilities()).rejects.toMatchObject({ status: "ADMINISTRATION_CAPABILITIES_INVALID" });
  });
});
