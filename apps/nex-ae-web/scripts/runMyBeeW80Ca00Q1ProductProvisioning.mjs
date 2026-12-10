#!/usr/bin/env node
import { createHash } from "node:crypto";
import { chmod, mkdir, readFile } from "node:fs/promises";
import { resolve } from "node:path";

import { chromium } from "@playwright/test";

import {
  login,
  logout
} from "./runMyBeeW70CpM1ProductGoldenJourney.mjs";

const PHASES = new Set(["platform", "provision", "verify", "post-restart"]);

function required(name) {
  const value = String(process.env[name] ?? "").trim();
  if (!value) throw new Error(`MissingEnvironment:${name}`);
  return value;
}

async function protectedText(name) {
  return (await readFile(required(name), "utf8")).replace(/[\r\n]+$/u, "");
}

async function profile() {
  return JSON.parse(await protectedText("NEX_MYBEE_LIVE_PROFILE_FILE"));
}

function actorByAlias(value, alias) {
  const actor = value.actors.find(item => item.alias === alias);
  if (!actor) throw new Error(`ProfileActorMissing:${alias}`);
  return actor;
}

function selectedAuthorityProfile(actor) {
  const profiles = new Set(actor.authority_profiles ?? []);
  if (profiles.has("TENANT_ADMIN")) return "TENANT_ADMIN";
  if (profiles.has("ACCOUNTING_APPROVER")) return "ACCOUNTING_APPROVER";
  if (profiles.has("BUSINESS_APPROVER")) return "BUSINESS_APPROVER";
  return "ORDINARY_USER";
}

function stableUuid(domain, ...values) {
  const hex = createHash("sha256")
    .update([domain, ...values].join("\u001f"), "utf8")
    .digest("hex")
    .slice(0, 32)
    .split("");
  hex[12] = "5";
  hex[16] = ((Number.parseInt(hex[16], 16) & 0x3) | 0x8).toString(16);
  const value = hex.join("");
  return `${value.slice(0, 8)}-${value.slice(8, 12)}-${value.slice(12, 16)}-${value.slice(16, 20)}-${value.slice(20)}`;
}

function hashRef(value) {
  return `sha256:${createHash("sha256").update(JSON.stringify(value)).digest("hex")}`;
}

function initialPeriod(value) {
  const source = required("NEX_MYBEE_W80_CA00Q1_EFFECTIVE_DATE");
  if (!/^\d{4}-\d{2}-\d{2}$/u.test(source)) {
    throw new Error("InvalidProvisioningEffectiveDate");
  }
  const start = new Date(`${source.slice(0, 7)}-01T00:00:00Z`);
  const end = new Date(Date.UTC(start.getUTCFullYear(), start.getUTCMonth() + 1, 0));
  return {
    period_id: stableUuid("ca00q1-period", value.profile_id, source.slice(0, 7)),
    fiscal_year: start.getUTCFullYear(),
    period_no: start.getUTCMonth() + 1,
    start_date: start.toISOString().slice(0, 10),
    end_date: end.toISOString().slice(0, 10)
  };
}

function effectiveTimestamp(date) {
  const parsed = new Date(`${date}T00:00:00Z`);
  if (Number.isNaN(parsed.getTime())) throw new Error("InvalidEffectiveDate");
  return parsed.toISOString();
}

async function capture(page, name) {
  const directory = resolve(required("NEX_MYBEE_W80_CA00Q1_SCREENSHOT_DIR"));
  await mkdir(directory, { recursive: true, mode: 0o700 });
  await chmod(directory, 0o700);
  const target = resolve(directory, name);
  await page.evaluate(() => {
    const active = document.activeElement;
    if (active instanceof HTMLElement) active.blur();
  });
  const skip = page.getByRole("link", { name: "본문으로 건너뛰기", exact: true });
  if (await skip.count() > 0 && await skip.isVisible()) {
    throw new Error("SkipLinkVisibleDuringCapture");
  }
  await page.screenshot({ path: target, fullPage: true, animations: "disabled" });
  await chmod(target, 0o600);
  return target;
}

async function fetchJson(page, path, options = {}) {
  return page.evaluate(async ({ requestPath, requestOptions }) => {
    const response = await fetch(requestPath, {
      credentials: "same-origin",
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json",
        ...(requestOptions.headers ?? {})
      },
      ...requestOptions
    });
    let body = {};
    try { body = await response.json(); } catch { body = {}; }
    return { status: response.status, body };
  }, { requestPath: path, requestOptions: options });
}

async function reconcileOaUser(page, { tenantId, actor, value }) {
  const userPath = `/ae-api/api/v1/administration/tenants/${tenantId}/users/${encodeURIComponent(actor.employee_id)}`;
  let current = await fetchJson(page, userPath);
  if (current.status === 404) {
    const created = await fetchJson(
      page,
      `/ae-api/api/v1/administration/tenants/${tenantId}/users`,
      {
        method: "POST",
        body: JSON.stringify({
          command_id: `ca00q1:${value.profile_id}:user:${actor.alias}`,
          subject_id: actor.employee_id,
          display_name: actor.display_name,
          credential_bootstrap_ref: `oa.invitation:${tenantId}:${actor.employee_id}`,
          authority_profile: selectedAuthorityProfile(actor),
          metadata: { profile_alias: actor.alias }
        })
      }
    );
    if (![200, 201].includes(created.status)) {
      throw new Error(`TenantUserStatus${created.status}`);
    }
    return { operation: "CREATED", result: created.body };
  }
  if (current.status !== 200 || !current.body?.user) {
    throw new Error(`TenantUserReadStatus${current.status}`);
  }
  if (current.body.user.display_name === actor.display_name) {
    return { operation: "UNCHANGED", result: current.body };
  }
  const updated = await fetchJson(page, userPath, {
    method: "PATCH",
    body: JSON.stringify({
      command_id: `ca00r1:${value.profile_id}:oa-name:${actor.alias}:${current.body.user.subject_revision}`,
      expected_revision: current.body.user.subject_revision,
      display_name: actor.display_name
    })
  });
  if (updated.status !== 200 || updated.body?.user?.display_name !== actor.display_name) {
    throw new Error(`TenantUserReconciliationStatus${updated.status}`);
  }
  return { operation: "UPDATED", result: updated.body };
}

async function reconcileEosEmployee(page, { tenantId, actor, orgUnitId }) {
  const base = `/ae-api/api/v1/administration/tenants/${tenantId}/employee-directory`;
  const profilePath = `${base}/${encodeURIComponent(actor.employee_id)}`;
  const current = await fetchJson(page, profilePath);
  if (current.status === 404) {
    const created = await fetchJson(page, base, {
      method: "POST",
      body: JSON.stringify({
        subject_id: actor.employee_id,
        employee_id: actor.employee_id,
        display_name: actor.display_name,
        org_unit_id: orgUnitId,
        position_name: actor.position_type,
        work_responsibility: actor.work_responsibility ?? null,
        contact: actor.contact
      })
    });
    if (![200, 201].includes(created.status)) {
      throw new Error(`EmployeeDirectoryStatus${created.status}`);
    }
    return { operation: "CREATED", result: created.body };
  }
  if (current.status !== 200 || !current.body?.result) {
    throw new Error(`EmployeeDirectoryReadStatus${current.status}`);
  }
  if (current.body.result.display_name === actor.display_name) {
    return { operation: "UNCHANGED", result: current.body };
  }
  const updated = await fetchJson(page, profilePath, {
    method: "PATCH",
    body: JSON.stringify({
      expected_version: current.body.result.version,
      display_name: actor.display_name
    })
  });
  if (updated.status !== 200 || updated.body?.result?.display_name !== actor.display_name) {
    throw new Error(`EmployeeDirectoryReconciliationStatus${updated.status}`);
  }
  return { operation: "UPDATED", result: updated.body };
}

async function authenticatedPage(browser, employeeId, password) {
  const context = await browser.newContext({
    ignoreHTTPSErrors: true,
    viewport: { width: 1440, height: 1050 }
  });
  const page = await context.newPage();
  await page.goto(required("NEX_MYBEE_W80_CA00Q1_WEB_URL"), {
    waitUntil: "domcontentloaded",
    timeout: 60_000
  });
  await login(page, {
    tenantId: required("NEX_MYBEE_W80_CA00Q1_TENANT_ID"),
    employeeId,
    password,
    timeout: 60_000
  });
  return { context, page };
}

async function openAdministration(page, linkName, headingName) {
  await page.getByRole("button", { name: "관리", exact: true }).click();
  await page.getByRole("link", { name: linkName, exact: true }).click();
  await page.getByRole("heading", { name: headingName, exact: true }).waitFor();
}

async function platformPhase(browser, value, password) {
  const tenant = value.tenant;
  const tenantAdmin = actorByAlias(value, "tenant_admin");
  const { context, page } = await authenticatedPage(
    browser,
    required("NEX_MYBEE_W80_CA00Q1_PLATFORM_EMPLOYEE_ID"),
    password
  );
  try {
    await openAdministration(page, "Platform 관리", "Platform 관리");
    await page.getByLabel("Tenant ID").first().fill(tenant.tenant_id);
    await page.getByLabel("Tenant 이름").fill(tenant.display_name);
    await page.getByLabel("최초 관리자 사번").fill(tenantAdmin.employee_id);
    await page.getByLabel("최초 관리자 이름").fill(tenantAdmin.display_name);
    await page.getByLabel("최초 관리자 Credential Bootstrap Ref")
      .fill(`oa.invitation:${tenant.tenant_id}:${tenantAdmin.employee_id}`);
    const responsePromise = page.waitForResponse(response =>
      response.url().includes("/api/v1/administration/platform/tenants") &&
      response.request().method() === "POST"
    );
    await page.getByRole("button", { name: "Tenant 생성" }).click();
    const response = await responsePromise;
    if (![200, 201].includes(response.status())) {
      throw new Error(`TenantProvisionStatus${response.status()}`);
    }
    await page.getByRole("status")
      .filter({ hasText: "Tenant와 최초 관리자를 생성했습니다." }).waitFor();
    const requestBody = response.request().postDataJSON();
    const replay = await fetchJson(
      page,
      "/ae-api/api/v1/administration/platform/tenants",
      { method: "POST", body: JSON.stringify(requestBody) }
    );
    return {
      status: "PASS",
      tenant_id: tenant.tenant_id,
      first_admin_subject_id: tenantAdmin.employee_id,
      creation_status: response.status(),
      replay_status: replay.status,
      replay_same_tenant: replay.body?.tenant?.tenant_id === tenant.tenant_id,
      screenshots: [await capture(page, "01-platform-tenant-created.png")],
      secret_included: false,
      contact_values_included: false
    };
  } finally {
    await context.close();
  }
}

async function provisionPhase(browser, value, password) {
  const tenant = value.tenant;
  const tenantId = tenant.tenant_id;
  const tenantAdmin = actorByAlias(value, "tenant_admin");
  const { context, page } = await authenticatedPage(
    browser, tenantAdmin.employee_id, password
  );
  try {
    const company = tenant.legal_entity;
    const period = initialPeriod(value);
    const organizationEffectiveFrom = effectiveTimestamp(period.start_date);
    const foundationId = stableUuid("ca00q1-foundation", value.profile_id, tenantId);
    const foundation = await fetchJson(
      page,
      `/ae-api/api/v1/administration/tenants/${tenantId}/business-foundations`,
      {
        method: "POST",
        body: JSON.stringify({
          foundation_id: foundationId,
          company_id: stableUuid("ca00q1-company", value.profile_id, tenantId, company.company_code),
          company_code: company.company_code,
          company_name: company.name,
          functional_currency: company.functional_currency,
          presentation_currency: company.functional_currency,
          business_timezone: company.business_timezone,
          tenant_code: tenantId,
          entity_code: company.company_code.replaceAll(/[^A-Za-z0-9]/g, "").slice(0, 4).padEnd(4, "X"),
          effective_from: company.effective_from,
          initial_period: period,
          finance_authority_subject_id: tenantAdmin.employee_id,
          approval_proof_hash: hashRef({ tenant_id: tenantId, subject_id: tenantAdmin.employee_id, authority: "TENANT_FOUNDATION" }),
          profile_id: required("NEX_MYBEE_W80_CA00Q1_FOUNDATION_PROFILE_ID"),
          profile_digest: required("NEX_MYBEE_W80_CA00Q1_FOUNDATION_PROFILE_DIGEST")
        })
      }
    );
    if (![200, 201].includes(foundation.status) || foundation.body?.state !== "FOUNDATION_READY") {
      throw new Error(`TenantFoundationStatus${foundation.status}`);
    }

    const organizationBase = `/ae-api/api/v1/administration/tenants/${tenantId}/organization`;
    const orgIds = new Map();
    let pending = [...value.organizations];
    while (pending.length > 0) {
      const admitted = pending.filter(item => item.parent_alias === null || orgIds.has(item.parent_alias));
      if (admitted.length === 0) throw new Error("OrganizationHierarchyCycle");
      for (const organization of admitted) {
        const orgUnitId = stableUuid("ca00q1-org", value.profile_id, tenantId, organization.alias);
        const response = await fetchJson(page, `${organizationBase}/units`, {
          method: "POST",
          body: JSON.stringify({
            org_unit_id: orgUnitId,
            org_unit_code: organization.organization_code,
            name: organization.display_name,
            org_unit_type: organization.organization_type,
            parent_org_unit_id: organization.parent_alias === null ? null : orgIds.get(organization.parent_alias),
            effective_from: organizationEffectiveFrom
          })
        });
        if (![200, 201].includes(response.status)) {
          throw new Error(`OrganizationUnitStatus${response.status}`);
        }
        orgIds.set(organization.alias, orgUnitId);
      }
      const admittedAliases = new Set(admitted.map(item => item.alias));
      pending = pending.filter(item => !admittedAliases.has(item.alias));
    }

    const users = [];
    const identityReconciliation = [];
    for (const actor of value.actors) {
      const oaIdentity = await reconcileOaUser(page, { tenantId, actor, value });

      const orgUnitId = orgIds.get(actor.organization_alias);
      const membership = await fetchJson(page, `${organizationBase}/memberships`, {
        method: "POST",
        body: JSON.stringify({
          org_membership_id: stableUuid("ca00q1-membership", value.profile_id, tenantId, actor.alias),
          org_unit_id: orgUnitId,
          principal_ref: { type: "oa.user", id: actor.employee_id },
          membership_kind: "PRIMARY",
          effective_from: organizationEffectiveFrom
        })
      });
      if (![200, 201].includes(membership.status)) {
        throw new Error(`OrganizationMembershipStatus${membership.status}`);
      }

      if (actor.position_type !== "EMPLOYEE") {
        const positionId = stableUuid("ca00q1-position", value.profile_id, tenantId, actor.organization_alias, actor.position_type);
        const position = await fetchJson(page, `${organizationBase}/positions`, {
          method: "POST",
          body: JSON.stringify({
            position_id: positionId,
            position_type: actor.position_type,
            org_unit_id: orgUnitId
          })
        });
        if (![200, 201].includes(position.status)) {
          throw new Error(`OrganizationPositionStatus${position.status}`);
        }
        const assignment = await fetchJson(page, `${organizationBase}/position-assignments`, {
          method: "POST",
          body: JSON.stringify({
            position_assignment_id: stableUuid("ca00q1-position-assignment", value.profile_id, tenantId, actor.alias),
            position_id: positionId,
            principal_ref: { type: "oa.user", id: actor.employee_id },
            effective_from: organizationEffectiveFrom
          })
        });
        if (![200, 201].includes(assignment.status)) {
          throw new Error(`OrganizationPositionAssignmentStatus${assignment.status}`);
        }
      }

      const eosIdentity = await reconcileEosEmployee(
        page, { tenantId, actor, orgUnitId }
      );
      identityReconciliation.push({
        alias: actor.alias,
        employee_id: actor.employee_id,
        display_name: actor.display_name,
        oa_operation: oaIdentity.operation,
        eos_operation: eosIdentity.operation
      });
      users.push({
        alias: actor.alias,
        subject_id: actor.employee_id,
        authority_profile: selectedAuthorityProfile(actor),
        org_unit_id: orgUnitId
      });
    }

    const authority = {};
    for (const actor of value.actors) {
      const response = await fetchJson(
        page,
        `/ae-api/api/v1/administration/tenants/${tenantId}/authorization/subjects/${encodeURIComponent(actor.employee_id)}/effective-authorization`
      );
      const scopes = response.body?.authorization?.scopes;
      if (response.status !== 200 || !Array.isArray(scopes)) {
        throw new Error(`EffectiveAuthorizationStatus${response.status}`);
      }
      authority[actor.alias] = scopes;
    }
    const directory = await fetchJson(
      page,
      `/ae-api/api/v1/administration/tenants/${tenantId}/employee-directory`
    );
    if (directory.status !== 200 || directory.body?.contact_redacted !== true) {
      throw new Error(`EmployeeDirectoryProjectionStatus${directory.status}`);
    }
    const namesByEmployee = new Map(
      directory.body.items.map(item => [item.employee_id, item.display_name])
    );
    for (const actor of value.actors) {
      if (namesByEmployee.get(actor.employee_id) !== actor.display_name) {
        throw new Error(`EmployeeDirectoryNameDrift:${actor.alias}`);
      }
    }
    const organizationSnapshot = await fetchJson(page, organizationBase);
    if (
      organizationSnapshot.status !== 200 ||
      !Array.isArray(organizationSnapshot.body?.org_units) ||
      organizationSnapshot.body.org_units.length !== orgIds.size
    ) {
      throw new Error(`OrganizationSnapshotStatus${organizationSnapshot.status}`);
    }
    await openAdministration(page, "Tenant 관리", "Tenant 관리");
    const refreshPromise = page.waitForResponse(response =>
      response.url().includes(`/api/v1/administration/tenants/${tenantId}/organization`) &&
      response.request().method() === "GET"
    );
    await page.getByRole("button", { name: "새로고침", exact: true }).click();
    await refreshPromise;
    await page.getByRole("tab", { name: "조직도" }).click();
    try {
      await page.getByRole("region", { name: "Tenant 조직도" }).waitFor();
    } catch (error) {
      await capture(page, "02-tenant-product-provisioning-failed.png");
      throw error;
    }
    return {
      status: "PASS",
      foundation_id: foundationId,
      foundation_state: foundation.body.state,
      organization_count: orgIds.size,
      user_count: users.length,
      employee_profile_count: directory.body?.items?.length ?? 0,
      authority,
      users,
      identity_reconciliation: identityReconciliation,
      screenshots: [await capture(page, "02-tenant-product-provisioned.png")],
      secret_included: false,
      contact_values_included: false
    };
  } finally {
    await context.close();
  }
}

function requireAuthority(value, authority) {
  const requester = actorByAlias(value, "requester");
  const accounting = actorByAlias(value, "accounting_team_lead");
  const business = value.actors.filter(actor => actor.authority_profiles.includes("BUSINESS_APPROVER"));
  const checks = {
    requester_cannot_decide: !(authority[requester.alias] ?? []).includes("approval:decide"),
    business_can_decide: business.every(actor => (authority[actor.alias] ?? []).includes("approval:decide")),
    business_cannot_post: business.every(actor => !(authority[actor.alias] ?? []).includes("finance:journal:approve")),
    accounting_can_post: (authority[accounting.alias] ?? []).includes("finance:journal:approve")
  };
  if (!Object.values(checks).every(Boolean)) throw new Error("TenantAuthoritySoDFailed");
  return checks;
}

async function verifyPhase(browser, value, password, postRestart = false) {
  const sessions = [];
  const screenshots = [];
  for (const actor of value.actors) {
    const { context, page } = await authenticatedPage(browser, actor.employee_id, password);
    try {
      const session = await fetchJson(page, "/ae-api/api/v1/auth/session");
      if (session.status !== 200 || session.body?.subject_ref?.id !== actor.employee_id) {
        throw new Error(`ActorSessionStatus${session.status}`);
      }
      const capabilities = await fetchJson(page, "/ae-api/api/v1/administration/capabilities");
      if (capabilities.status !== 200) throw new Error(`ActorCapabilitiesStatus${capabilities.status}`);
      if (actor.alias === "tenant_admin" && capabilities.body?.capabilities?.tenant_identity_admin !== true) {
        throw new Error("TenantAdminCapabilityMissing");
      }
      if (actor.alias === "requester" && capabilities.body?.capabilities?.platform_control === true) {
        throw new Error("OrdinaryUserPlatformControlLeak");
      }
      sessions.push({
        alias: actor.alias,
        subject_id: actor.employee_id,
        tenant_id: session.body?.tenant_ref?.id,
        tenant_admin: capabilities.body?.capabilities?.tenant_identity_admin === true,
        platform_control: capabilities.body?.capabilities?.platform_control === true
      });
      if (["tenant_admin", "requester", "accounting_team_lead"].includes(actor.alias)) {
        screenshots.push(await capture(page, `${postRestart ? "04" : "03"}-${actor.alias}-workspace.png`));
      }
      await logout(page, 60_000);
    } finally {
      await context.close();
    }
  }
  return {
    status: "PASS",
    phase: postRestart ? "post-restart" : "verify",
    authenticated_actor_count: sessions.length,
    sessions,
    screenshots,
    secret_included: false,
    contact_values_included: false
  };
}

async function main() {
  const phase = required("NEX_MYBEE_W80_CA00Q1_PHASE");
  if (!PHASES.has(phase)) throw new Error(`UnsupportedPhase:${phase}`);
  const value = await profile();
  const password = await protectedText("NEX_MYBEE_LIVE_INITIAL_PASSWORD_FILE");
  const browser = await chromium.launch({
    headless: true,
    args: ["--host-resolver-rules=MAP ae.nex-staging.test 127.0.0.1"],
    ...(process.env.NEX_PLAYWRIGHT_CHROMIUM_EXECUTABLE
      ? { executablePath: process.env.NEX_PLAYWRIGHT_CHROMIUM_EXECUTABLE }
      : {})
  });
  try {
    const result = phase === "platform"
      ? await platformPhase(browser, value, password)
      : phase === "provision"
        ? await provisionPhase(browser, value, password)
        : await verifyPhase(browser, value, password, phase === "post-restart");
    if (phase === "provision") result.sod = requireAuthority(value, result.authority);
    console.log(JSON.stringify({ ...result, phase }));
  } finally {
    await browser.close();
  }
}

main().catch(error => {
  console.error(error instanceof Error ? error.message : String(error));
  process.exitCode = 1;
});
