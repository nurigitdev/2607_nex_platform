#!/usr/bin/env node
import { createHash, randomUUID } from "node:crypto";
import { chmod, mkdir, readFile } from "node:fs/promises";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { chromium, expect } from "@playwright/test";
import { login } from "./runMyBeeW70CpM1ProductGoldenJourney.mjs";
import { fetchJson } from "./runMyBeeW80Ca00Q3ProposalReentry.mjs";
import { historicalPopulation } from "./hrInstalledRosterInputs.mjs";

export function historicalSource(config, { correction = false } = {}) {
  const left = new Date(`${config.period_start}T00:00:00Z`);
  left.setUTCDate(left.getUTCDate() - 1);
  const right = new Date(`${config.period_end}T00:00:00Z`);
  right.setUTCDate(right.getUTCDate() + 2);
  const period = { valid_from: `${left.toISOString().slice(0, 10)}T00:00:00+09:00`, valid_until: `${right.toISOString().slice(0, 10)}T00:00:00+09:00` };
  const result = {
    schema_version: "eos.organization-history-input.v2", source_kind: "CUSTODIAN_LEDGER",
    source_ref: `${config.source_ref}${correction ? ":reviewed-correction" : ""}`,
    custodian_attestation: "Synthetic development input submitted for actual independent review; not real company historical records.",
    root_org_unit_id: config.org_id, population_subject_ids: historicalPopulation(config),
    coverage: { scope: "COMPANY_ROSTER", primary_membership_windows: "EXHAUSTIVE" },
    organizations: [{ org_unit_id: config.org_id, org_unit_type: "COMPANY", ...period }],
    memberships: historicalPopulation(config).map((subject, index) => ({ source_record_ref: index ? `reviewed-primary-window:${subject}` : "reviewed-primary-window", org_unit_id: config.org_id, subject_id: subject, ...period })),
    ...(correction ? { supersedes_document_id: config.history_document_id } : {}), ...period
  };
  if (config.history_source_facts === undefined) return result;
  const facts = config.history_source_facts;
  if (!facts || typeof facts !== "object" || Array.isArray(facts)
      || Object.keys(facts).some(key => !["organizations", "memberships", "leadership"].includes(key))
      || !Array.isArray(facts.organizations) || !facts.organizations.length
      || !Array.isArray(facts.memberships) || !facts.memberships.length
      || (facts.leadership !== undefined && !Array.isArray(facts.leadership))) {
    throw new Error("HR_HISTORY_INPUT_FACTS_INVALID");
  }
  return { ...result, ...structuredClone(facts) };
}

export function selectDocumentApprovalGate(gates, document) {
  if (!Array.isArray(gates) || typeof document.approval_case_id !== "string" || !document.approval_case_id) throw new Error("HR_HISTORY_CASE_SELECTION_INVALID");
  const target = `eos.scoped-approval-case:${document.approval_case_id}`;
  const candidates = gates.map((gate, index) => ({ gate, index })).filter(({ gate }) => gate.approval_target_ref === target && gate.approval_domain === "BUSINESS_FORMAL" && gate.approval_provider_type === "EOS" && gate.state === "PENDING" && gate.participation_type === "DECISION");
  if (candidates.length > 1) throw new Error("HR_HISTORY_CASE_SELECTION_AMBIGUOUS");
  return candidates[0] ?? null;
}

export async function runHistoryBrowser(config, phase, env = process.env) {
  const browser = await chromium.launch({
    headless: env.NEX_MYBEE_PLAYWRIGHT_HEADED !== "1",
    executablePath: env.NEX_PLAYWRIGHT_CHROMIUM_EXECUTABLE || "/usr/bin/google-chrome",
    args: ["--host-resolver-rules=MAP ae.nex-staging.test 127.0.0.1"]
  });
  const contexts = [], commands = [], screenshots = [];
  const origin = "https://ae.nex-staging.test:8443";
  const base = `/ae-api/api/v1/administration/tenants/${config.tenant_id}`;
  const history = "/ae-api/api/v1/organization/history-admissions";
  const period = { company_id: config.company_id, period_start: config.period_start, period_end: config.period_end };
  const digest = value => `sha256:${createHash("sha256").update(JSON.stringify(value)).digest("hex")}`;
  const requireValue = (value, code) => { if (!value) throw new Error(`HR_HISTORY_${code}`); };
  const actorPasswords = {
    admin: env.NEX_HR_HISTORY_ADMIN_PASSWORD, custodian: env.NEX_HR_HISTORY_CUSTODIAN_PASSWORD,
    reviewer: env.NEX_HR_HISTORY_REVIEWER_PASSWORD, hr: env.NEX_HR_HISTORY_HR_PASSWORD
  };
  async function session(actor) {
    const context = await browser.newContext({ ignoreHTTPSErrors: true, viewport: { width: 1440, height: 1050 } });
    contexts.push(context);
    const page = await context.newPage();
    await page.goto(origin, { waitUntil: "domcontentloaded" });
    await login(page, { tenantId: config.tenant_id, employeeId: config[`${actor}_user`], password: actorPasswords[actor], timeout: 60_000 });
    return page;
  }
  async function request(page, method, path, payload, allowed = [200, 201]) {
    const reply = await fetchJson(page, path, { method, ...(payload ? { body: JSON.stringify(payload) } : {}) });
    commands.push({ method, path, status: reply.status, response_hash: digest(reply.body) });
    requireValue(allowed.includes(reply.status), `PUBLIC_COMMAND:${method}:${path}:${reply.status}:${reply.body?.error_code || "unknown"}`);
    return reply.body;
  }
  async function capture(page, name) {
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await page.locator("body").click({ position: { x: 1000, y: 100 } });
    await expect(page.getByRole("link", { name: "본문으로 건너뛰기", exact: true })).not.toBeVisible();
    requireValue(!await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1), "SCREEN_OVERFLOW");
    await mkdir(config.screenshot_dir, { recursive: true, mode: 0o700 });
    const numbered = Number.isInteger(config.screen_sequence_start)
      ? `${String(config.screen_sequence_start + screenshots.length).padStart(3, "0")}_${name.replace(/^\d+_/, "")}` : name;
    const file = resolve(config.screenshot_dir, numbered);
    await page.screenshot({ path: file, fullPage: true, animations: "disabled" });
    await chmod(file, 0o600);
    screenshots.push({ file, sha256: createHash("sha256").update(await readFile(file)).digest("hex"), dom_asserted: true });
  }
  async function documentScreen(page, title, state) {
    await page.goto(origin + "/electronic-approval", { waitUntil: "domcontentloaded" });
    await expect(page.getByRole("heading", { name: "전자결재", exact: true })).toBeVisible();
    await page.getByRole("button").filter({ hasText: title }).first().click();
    await expect(page.getByRole("textbox", { name: "제목", exact: true })).toHaveValue(title);
    await expect(page.getByText(`${state} · revision 1`, { exact: true }).first()).toBeVisible();
  }
  async function createSource(page, documentId, title, source, concurrent = false) {
    const payload = { company_id: config.company_id, definition_id: config.history_definition_id, document_id: documentId, revision_id: randomUUID(), title, source_input: source };
    const copies = await Promise.all(Array.from({ length: concurrent ? 4 : 1 }, () => request(page, "POST", history, payload)));
    requireValue(copies.every(row => row.document_id === documentId && row.current_revision_no === 1 && row.current_revision.content_hash === copies[0].current_revision.content_hash && row.state === "DRAFT"), "DRAFT_REPLAY_DIFFERED");
    requireValue((await request(page, "GET", `${history}/${documentId}`)).admission === null, "DRAFT_ALREADY_ADMITTED");
    await request(page, "POST", history, { ...payload, title: title + " altered replay" }, [409]);
    return copies[0];
  }
  async function submit(page, draft) {
    const path = `/ae-api/api/v1/electronic-approval/documents/${draft.document_id}`;
    const at = new Date().toISOString();
    const preview = await request(page, "POST", path + ":preview-approval", { effective_at: at });
    const selected = preview.required_stages.map(stage => {
      const candidate = stage.candidates.find(value => value.subject_id === config.reviewer_user);
      requireValue(Boolean(candidate), "CURRENT_REVIEWER_NOT_ELIGIBLE");
      return { stage_order: stage.stage_order, subject_id: candidate.subject_id };
    });
    return request(page, "POST", path + ":submit", { effective_at: at, expected_version: draft.version, expected_revision: draft.current_revision_no, content_hash: draft.current_revision.content_hash, preview_hash: preview.preview_hash, selected_approvers: selected });
  }
  async function decide(page, document, decision, screenshot) {
    await page.goto(origin + "/approvals", { waitUntil: "domcontentloaded" });
    await expect(page.getByRole("heading", { name: "승인함", exact: true })).toBeVisible();
    let selected, gates;
    await expect.poll(async () => {
      const inbox = await request(page, "GET", "/ae-api/api/v1/approval-gates");
      gates = inbox.gates;
      selected = selectDocumentApprovalGate(gates, document);
      await page.getByRole("button", { name: "새로고침", exact: true }).click();
      return Boolean(selected);
    }, { timeout: 120_000 }).toBe(true);
    const items = page.getByLabel("대기 중인 승인 요청").getByRole("button");
    await expect(items).toHaveCount(gates.length);
    await items.nth(selected.index).click();
    const projection = await request(page, "GET", `/ae-api/api/v1/approval-gates/${selected.gate.gate_id}/user-projection`);
    requireValue(projection.gate_id === selected.gate.gate_id && projection.approval_target_ref === selected.gate.approval_target_ref && projection.title === document.current_revision.title, "REVIEW_CASE_BINDING_DIFFERED");
    await expect(page.getByRole("heading", { name: document.current_revision.title, exact: true })).toBeVisible();
    requireValue(typeof projection.summary === "string" && projection.summary.length > 0, "REVIEW_CONTENT_MISSING");
    await expect(page.getByText(projection.summary, { exact: true })).toBeVisible();
    await expect(page.getByRole("heading", { name: "승인 결정", exact: true })).toBeVisible();
    await capture(page, screenshot);
    const response = page.waitForResponse(r => r.request().method() === "POST" && new URL(r.url()).pathname.endsWith("/decisions"));
    if (decision === "REJECT") await page.getByLabel(/^반려 사유/).fill("Source coverage requires further independent review.");
    const label = decision === "APPROVE" ? "승인" : "반려";
    await page.getByRole("button", { name: label, exact: true }).click();
    await page.getByRole("alertdialog").getByRole("button", { name: `${label} 확정`, exact: true }).click();
    const recorded = await response;
    const body = await recorded.json();
    requireValue(recorded.ok() && Boolean(body.decision_id), "DECISION_FAILED");
    await expect(page.getByRole("heading", { name: "결정이 기록되었습니다", exact: true })).toBeVisible();
    const replay = await request(page, "POST", new URL(recorded.url()).pathname, recorded.request().postDataJSON());
    requireValue(replay.decision_id === body.decision_id, "DECISION_REPLAY_DIFFERED");
    return body.decision_id;
  }
  async function terminal(page, documentId, state) {
    let value;
    await expect.poll(async () => {
      value = await request(page, "GET", `${history}/${documentId}`);
      return value.state;
    }, { timeout: 120_000, intervals: [500, 1000, 2000] }).toBe(state);
    requireValue(state === "APPROVED" ? Boolean(value.admission?.admission_hash) : value.admission === null, "TERMINAL_ADMISSION_DIFFERED");
    return value;
  }
  try {
    if (phase === "provision-history") {
      const page = await session("admin");
      for (const [actor, profile, name] of [["custodian", "ORGANIZATION_HISTORY_CUSTODIAN", "과거자료 담당자"], ["reviewer", "ORGANIZATION_HISTORY_REVIEWER", "독립 검토자"]]) {
        const subject = config[`${actor}_user`];
        await request(page, "POST", base + "/users", { command_id: config[`${actor}_command_id`], subject_id: subject, display_name: name, credential_bootstrap_ref: `oa.invitation:${config.tenant_id}:${subject}`, authority_profile: profile });
        await request(page, "POST", base + "/organization/memberships", { org_membership_id: config[`${actor}_membership_id`], org_unit_id: config.org_id, principal_ref: { type: "oa.user", id: subject }, membership_kind: "PRIMARY", effective_from: config.activation_time });
        await request(page, "POST", base + "/employee-directory", { subject_id: subject, employee_id: subject, display_name: name, org_unit_id: config.org_id, position_name: actor === "reviewer" ? "TEAM_LEAD" : "EMPLOYEE", contact: { email: `${actor}@example.invalid`, phone: "010-0000-0000" } });
        const stored = await request(page, "GET", `${base}/users/${subject}`);
        requireValue(stored.user?.display_name === name, "ACTOR_IDENTITY_DIFFERED");
      }
      await request(page, "POST", base + "/organization/positions", { position_id: config.reviewer_position_id, org_unit_id: config.org_id, position_type: "TEAM_LEAD" });
      await request(page, "POST", base + "/organization/position-assignments", { position_assignment_id: config.reviewer_assignment_id, position_id: config.reviewer_position_id, principal_ref: { type: "oa.user", id: config.reviewer_user }, effective_from: config.activation_time });
      await page.goto(origin + "/tenant-administration", { waitUntil: "domcontentloaded" });
      await page.getByRole("tab", { name: "조직도", exact: true }).click();
      const memberships = page.getByRole("table", { name: "조직 소속", exact: true });
      await expect(memberships.getByRole("cell", { name: config.custodian_user, exact: true })).toBeVisible();
      await expect(memberships.getByRole("cell", { name: config.reviewer_user, exact: true })).toBeVisible();
      await capture(page, "003_separate-history-actors.png");
      return { status: "PASS", public_history_actors: true, screenshots, commands };
    }
    if (phase === "history-approve") {
      const hr = await session("hr");
      const denied = await request(hr, "POST", "/ae-api/api/v1/hr/attendance/periods:preview-close", period, [404]);
      requireValue(denied.error_code === "HR_OWNER_REQUEST_DENIED", "MISSING_SOURCE_NOT_DENIED");
      const page = await session("custodian");
      let definition = await request(page, "POST", history + "/definitions", { company_id: config.company_id, definition_id: config.history_definition_id, approval_policy_id: config.approval_policy_id, catalog_version: "installed-historical-review", definition_version: 1 });
      for (const state of ["REVIEWED", "ADMITTED_INACTIVE", "ACTIVE"]) definition = await request(page, "POST", `${history}/definitions/${config.history_definition_id}:transition`, { company_id: config.company_id, expected_version: definition.activation.version, target_state: state, ...(state === "ACTIVE" ? { effective_from: config.activation_time } : {}) });
      const draft = await createSource(page, config.history_document_id, config.history_title, historicalSource(config), true);
      await documentScreen(page, config.history_title, "초안");
      await capture(page, "004_unapproved-history-draft.png");
      const submitted = await submit(page, draft);
      requireValue(submitted.state === "SUBMITTED" && !submitted.admission, "SUBMIT_ALREADY_ADMITTED");
      await documentScreen(page, config.history_title, "결재 중");
      await capture(page, "005_history-awaiting-independent-review.png");
      const reviewer = await session("reviewer");
      const decisionId = await decide(reviewer, submitted, "APPROVE", "006_independent-wc-history-review.png");
      const approved = await terminal(page, config.history_document_id, "APPROVED");
      await documentScreen(page, config.history_title, "승인");
      await capture(page, "007_approved-historical-source.png");
      const administrator = await session("admin");
      const cross = await request(administrator, "GET", `/ae-api/api/v1/administration/tenants/${config.other_tenant_id}/organization`, null, [403]);
      requireValue(Boolean(cross.error_code), "CROSS_TENANT_NOT_DENIED");
      return { status: "PASS", missing_history_denied: true, source_input_version: 2, draft_concurrent_replay: true, changed_replay_denied: true, installed_worker_delivery: true, decision_replay_stable: true, decision_id: decisionId, admission_hash: approved.admission.admission_hash, source_hash: approved.admission.source_hash, definition_version: definition.activation.version, cross_tenant_denied: true, screenshots, commands };
    }
    requireValue(phase === "history-restart-rollback", "UNKNOWN_PHASE");
    const page = await session("custodian");
    const approved = await terminal(page, config.history_document_id, "APPROVED");
    requireValue(approved.admission.admission_hash === config.expected_admission_hash, "RESTART_PROOF_CHANGED");
    await documentScreen(page, config.history_title, "승인");
    await capture(page, "011_source-proof-after-restart.png");
    const rejectedTitle = config.history_title + " rejected input";
    const rejected = await createSource(page, config.rejected_document_id, rejectedTitle, historicalSource(config));
    const rejectedSubmission = await submit(page, rejected);
    const reviewer = await session("reviewer");
    await decide(reviewer, rejectedSubmission, "REJECT", "012_source-rejection-review.png");
    await terminal(page, config.rejected_document_id, "REJECTED");
    const correctionTitle = config.history_title + " reviewed correction";
    const correction = await createSource(page, config.correction_document_id, correctionTitle, historicalSource(config, { correction: true }));
    const correctionSubmission = await submit(page, correction);
    await decide(reviewer, correctionSubmission, "APPROVE", "013_correction-independent-review.png");
    const corrected = await terminal(page, config.correction_document_id, "APPROVED");
    requireValue(corrected.admission.admission_hash !== approved.admission.admission_hash, "CORRECTION_NOT_VERSIONED");
    const hr = await session("hr");
    const historyPath = `/ae-api/api/v1/hr/attendance/period-closes?${new URLSearchParams({ ...period, scope_kind: "COMPANY", page: "1", page_size: "25" })}`;
    const before = await request(hr, "GET", historyPath);
    requireValue(before.items?.some(item => item.close_id === config.expected_close_id && item.close_state === "CLOSED"), "CORRECTION_REWROTE_CLOSE");
    await request(page, "POST", `${history}/definitions/${config.history_definition_id}:transition`, { company_id: config.company_id, expected_version: config.history_definition_version, target_state: "RETIRED", effective_until: new Date().toISOString() });
    const rollback = await request(hr, "POST", "/ae-api/api/v1/hr/attendance/periods:preview-close", period, [409]);
    requireValue(rollback.error_code === "HR_OWNER_REQUEST_DENIED", "RETIRED_SOURCE_CONSUMED");
    requireValue((await request(page, "GET", `${history}/${config.history_document_id}`)).admission.admission_hash === config.expected_admission_hash, "ROLLBACK_DELETED_AUDIT");
    const after = await request(hr, "GET", historyPath);
    requireValue(digest(before) === digest(after), "ROLLBACK_CHANGED_CLOSE");
    await hr.goto(origin + "/attendance-operations", { waitUntil: "domcontentloaded" });
    await expect(hr.getByRole("heading", { name: "근태 운영", exact: true })).toBeVisible();
    await hr.getByRole("textbox", { name: "시작일", exact: true }).fill(config.period_start.replaceAll("-", "/"));
    await hr.getByRole("textbox", { name: "종료일", exact: true }).fill(config.period_end.replaceAll("-", "/"));
    await hr.getByRole("button", { name: "새로고침", exact: true }).click();
    await expect(hr.getByRole("cell", { name: "마감", exact: true }).first()).toBeVisible();
    await capture(hr, "014_closed-history-survives-source-retirement.png");
    const admin = await session("admin");
    const subject = (await request(admin, "GET", `${base}/users/${config.custodian_user}`)).user;
    await request(admin, "PATCH", `${base}/users/${config.custodian_user}/lifecycle`, { command_id: randomUUID(), target_state: "SUSPENDED", expected_subject_revision: subject.subject_revision, expected_membership_revision: subject.membership_revision, reason_code: "INSTALLED_AUTHORITY_REVOCATION" });
    await request(page, "GET", `${history}/${config.history_document_id}`, null, [401, 403]);
    await page.goto(origin + "/electronic-approval", { waitUntil: "domcontentloaded" });
    await expect(page.getByLabel(/사번/).first()).toBeVisible();
    await capture(page, "015_revoked-custodian-session-denied.png");
    return { status: "PASS", restart_preserved_admission: true, rejected_source_not_admitted: true, correction_admission_hash: corrected.admission.admission_hash, corrected_source_versioned: true, closed_snapshot_preserved: true, rollback_typed_refusal: true, approved_audit_preserved: true, current_session_revoked: true, screenshots, commands };
  } finally {
    for (const context of contexts) await context.close();
    await browser.close();
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  try {
    const config = JSON.parse(await readFile(process.env.NEX_HR_SETUP_PROFILE_FILE, "utf8"));
    console.log(JSON.stringify(await runHistoryBrowser(config, process.env.NEX_HR_SETUP_PHASE)));
  } catch (error) {
    let message = String(error.message);
    for (const [key, value] of Object.entries(process.env)) if (key.endsWith("PASSWORD") && value) message = message.replaceAll(value, "<redacted>");
    console.log(JSON.stringify({ status: "FAIL", phase: process.env.NEX_HR_SETUP_PHASE, error: message, secret_included: false }));
    process.exitCode = 1;
  }
}
