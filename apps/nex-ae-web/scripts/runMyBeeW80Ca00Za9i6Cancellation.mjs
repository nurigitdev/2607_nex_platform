#!/usr/bin/env node
import { createHash, randomUUID } from "node:crypto";
import { appendFile, chmod, mkdir, readFile } from "node:fs/promises";
import { dirname, isAbsolute, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium, expect } from "@playwright/test";
import { login } from "./runMyBeeW70CpM1ProductGoldenJourney.mjs";
import { fetchJson } from "./runMyBeeW80Ca00Q3ProposalReentry.mjs";
import { selectDocumentApprovalGate } from "./runMyBeeW80Ca00Za9h4History.mjs";

export function selectedApprovers(preview, subject) {
  const stages = preview.required_stages.filter(row => row.line_type !== "CONSENT");
  if (!stages.length || stages.some(row => !row.candidates.some(person => person.subject_id === subject))) throw new Error("HR_I6_CURRENT_APPROVER_MISSING");
  return stages.map(row => ({ stage_order: row.stage_order, subject_id: subject }));
}

export function cancellationInput(original, { firstOnly = false, minutes = null } = {}) {
  const days = original.days.filter(day => day.application_state === "APPLIED" && day.remaining_minutes > 0);
  const selected = firstOnly ? days.slice(0, 1) : days;
  if (!selected.length || selected.some(day => minutes !== null && (!Number.isSafeInteger(minutes) || minutes <= 0 || minutes > day.remaining_minutes))) throw new Error("HR_I6_ORIGINAL_QUANTITY_INVALID");
  return { original_document_id: original.document_id, original_document_revision: original.document_revision,
    original_document_content_hash: original.document_content_hash, reason: "검토 후 휴가 일정 변경",
    targets: selected.map(day => ({ original_effect_id: day.effect_id, quantity_minutes: minutes ?? day.remaining_minutes })) };
}

export function requireLeaveDefinition(catalog, config) {
  const definition = catalog.items?.find(row => row.definition_id === config.leave_definition_id && row.document_type_code === "HR.LEAVE.REQUEST");
  const choices = definition?.template_definition?.fields?.find(field => field.key === "leave_class")?.options;
  if (!Array.isArray(choices) || config.leave_classes.some(kind => !choices.includes(kind))) throw new Error("HR_I6_EXISTING_LEAVE_DEFINITION_DIFFERS");
  return definition;
}

export async function captureEntitlementReplay(config, method, path, payload, reply) {
  if (!config.replay_commands_file || method !== "POST" || path !== "/ae-api/api/v1/hr/leave-entitlements:issue" || reply.status !== 200) return;
  const file = resolve(config.replay_commands_file);
  const root = resolve(fileURLToPath(new URL("../../../reports/private/", import.meta.url)));
  if (!isAbsolute(config.replay_commands_file) || !file.startsWith(root + "/") || typeof reply.body?.effect_receipt_id !== "string") throw new Error("HR_I6_REPLAY_CAPTURE_BOUNDARY");
  await mkdir(dirname(file), { recursive: true, mode: 0o700 });
  await appendFile(file, JSON.stringify({ method, path, payload, effect_receipt_id: reply.body.effect_receipt_id }) + "\n", { mode: 0o600 });
  await chmod(file, 0o600);
}

export async function runCancellationBrowser(config, phase, env = process.env, extension = null) {
  const browser = await chromium.launch({ headless: env.NEX_MYBEE_PLAYWRIGHT_HEADED !== "1",
    executablePath: env.NEX_PLAYWRIGHT_CHROMIUM_EXECUTABLE || "/usr/bin/google-chrome",
    args: ["--host-resolver-rules=MAP ae.nex-staging.test 127.0.0.1"] });
  const contexts = [], commands = [], screenshots = [], sessions = new Map();
  const origin = "https://ae.nex-staging.test:8443", ea = "/ae-api/api/v1/electronic-approval";
  const hrPath = "/ae-api/api/v1/hr", adminPath = `/ae-api/api/v1/administration/tenants/${config.tenant_id}`;
  const digest = value => `sha256:${createHash("sha256").update(JSON.stringify(value)).digest("hex")}`;
  const requireValue = (value, code) => { if (!value) throw new Error("HR_I6_" + code); };
  async function session(actor) {
    if (sessions.has(actor)) return sessions.get(actor);
    const context = await browser.newContext({ ignoreHTTPSErrors: true, viewport: { width: 1440, height: 1050 } });
    contexts.push(context);
    const page = await context.newPage();
    await page.goto(origin, { waitUntil: "domcontentloaded" });
    await login(page, { tenantId: config.tenant_id, employeeId: config[`${actor}_user`],
      password: env[`NEX_HR_HISTORY_${actor.toUpperCase()}_PASSWORD`], timeout: 60_000 });
    sessions.set(actor, page);
    return page;
  }
  async function request(page, method, path, payload, allowed = [200, 201]) {
    const reply = await fetchJson(page, path, { method, ...(payload ? { body: JSON.stringify(payload) } : {}) });
    commands.push({ method, path, status: reply.status, response_hash: digest(reply.body) });
    requireValue(allowed.includes(reply.status), `PUBLIC_COMMAND:${method}:${path}:${reply.status}:${reply.body?.error_code || reply.body?.title || "unknown"}`);
    if (phase === "originals") await captureEntitlementReplay(config, method, path, payload, reply);
    return reply.body;
  }
  async function capture(page, label) {
    const dialog = page.getByRole("dialog");
    if (await dialog.count()) {
      await expect(dialog.getByRole("heading")).toBeVisible();
      await dialog.getByRole("heading").click();
    } else {
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      await page.getByRole("heading", { level: 1 }).click();
    }
    await expect(page.getByRole("link", { name: "본문으로 건너뛰기", exact: true })).not.toBeVisible();
    requireValue(!await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1), "SCREEN_OVERFLOW");
    const name = `${String(config.screen_sequence_start + screenshots.length).padStart(3, "0")}_${label}.png`;
    const file = resolve(config.screenshot_dir, name);
    await mkdir(config.screenshot_dir, { recursive: true, mode: 0o700 });
    await page.screenshot({ path: file, fullPage: true, animations: "disabled" });
    await chmod(file, 0o600);
    screenshots.push({ file, sha256: createHash("sha256").update(await readFile(file)).digest("hex"), dom_asserted: true });
  }
  async function documentScreen(page, document) {
    await page.goto(origin + "/electronic-approval", { waitUntil: "domcontentloaded" });
    await expect(page.getByRole("heading", { name: "전자결재", exact: true })).toBeVisible();
    await page.getByRole("button").filter({ hasText: document.current_revision.title }).first().click();
    await expect(page.getByRole("textbox", { name: "제목", exact: true })).toHaveValue(document.current_revision.title);
  }
  async function terminal(page, id, state) {
    let document;
    await expect.poll(async () => {
      document = await request(page, "GET", `${ea}/documents/${id}`);
      return document.state;
    }, { timeout: 120_000, intervals: [500, 1000, 2000] }).toBe(state);
    return document;
  }
  async function decide(page, document, decision, label, rejectionReason = "휴가 취소 범위를 다시 검토해 주세요.") {
    await page.goto(origin + "/approvals", { waitUntil: "domcontentloaded" });
    await expect(page.getByRole("heading", { name: "승인함", exact: true })).toBeVisible();
    let selected, gates;
    await expect.poll(async () => {
      gates = (await request(page, "GET", "/ae-api/api/v1/approval-gates")).gates;
      selected = selectDocumentApprovalGate(gates, document);
      await page.getByRole("button", { name: "새로고침", exact: true }).click();
      return Boolean(selected);
    }, { timeout: 120_000 }).toBe(true);
    const items = page.getByLabel("대기 중인 승인 요청").getByRole("button");
    await expect(items).toHaveCount(gates.length);
    await items.nth(selected.index).click();
    await expect(page.getByRole("heading", { name: document.current_revision.title, exact: true })).toBeVisible();
    const claim = page.getByRole("button", { name: "담당하기", exact: true });
    if (await claim.count()) {
      await claim.click();
      await expect(page.getByRole("button", { name: "승인", exact: true })).toBeEnabled();
    }
    if (decision === "REJECT") await page.getByLabel(/^반려 사유/).fill(rejectionReason);
    await capture(page, label);
    const response = page.waitForResponse(reply => reply.request().method() === "POST" && new URL(reply.url()).pathname.endsWith("/decisions"));
    const text = decision === "APPROVE" ? "승인" : "반려";
    await page.getByRole("button", { name: text, exact: true }).click();
    await page.getByRole("alertdialog").getByRole("button", { name: text + " 확정", exact: true }).click();
    const recorded = await response, receipt = await recorded.json();
    requireValue(recorded.ok() && receipt.decision_id, "DECISION_DENIED");
    const replay = await request(page, "POST", new URL(recorded.url()).pathname, recorded.request().postDataJSON());
    requireValue(replay.decision_id === receipt.decision_id, "DECISION_REPLAY_CHANGED");
    return receipt.decision_id;
  }
  async function status(page, id, expected, operator = false) {
    let receipt;
    await expect.poll(async () => {
      receipt = await request(page, "GET", `${hrPath}/leave-cancellations/${id}${operator ? "/effect-status" : ""}`);
      return receipt.effect_state;
    }, { timeout: 120_000, intervals: [500, 1000, 2000] }).toBe(expected);
    return receipt;
  }
  async function cancel(original, label, { partial = false, reject = false, deferEffect = false } = {}) {
    const page = await session("hr");
    const facts = await request(page, "GET", `${hrPath}/leave-cancellations/originals/${original.document_id}`);
    const payload = cancellationInput(facts, partial ? { firstOnly: true, minutes: config.partial_minutes } : {});
    const created = await request(page, "POST", `${ea}/leave-cancellations`, { document_id: randomUUID(), revision_id: randomUUID(),
      definition_id: config.cancel_definition_id, title: `휴가 취소 ${label}`, payload });
    await documentScreen(page, created);
    await expect(page.getByRole("table").filter({ hasText: "취소 일자 및 분 단위 수량" })).toBeVisible();
    await page.getByRole("button", { name: "결재선 조회", exact: true }).click();
    await page.getByLabel("1단계 결재자", { exact: true }).selectOption(config.reviewer_user);
    await expect(page.getByText(/인사 담당 합의/)).toBeVisible();
    await page.getByRole("button", { name: "취소 내용 확인", exact: true }).click();
    await expect(page.getByText("취소 내용 확인 완료", { exact: true })).toBeVisible();
    await capture(page, `${label}-cancellation-review`);
    const submittedResponse = page.waitForResponse(reply => reply.request().method() === "POST" && new URL(reply.url()).pathname.endsWith(":submit"));
    await page.getByRole("button", { name: "취소 상신", exact: true }).click();
    const response = await submittedResponse, submitted = await response.json();
    commands.push({ method: "POST", path: new URL(response.url()).pathname, status: response.status(), response_hash: digest(submitted) });
    requireValue(response.ok() && submitted.state === "SUBMITTED", `CANCELLATION_SUBMIT_FAILED:${response.status()}:${submitted.error_code || submitted.state || "unknown"}`);
    await decide(await session("reviewer"), submitted, reject ? "REJECT" : "APPROVE", `${label}-organization-review`);
    if (reject) {
      await terminal(page, submitted.document_id, "REJECTED");
      const refused = await status(page, submitted.document_id, "REJECTED");
      requireValue(!refused.event_id, "REJECTION_CREATED_EFFECT");
      const after = await request(page, "GET", `${hrPath}/leave-cancellations/originals/${original.document_id}`);
      requireValue(digest(after.days) === digest(facts.days), "REJECTION_CHANGED_ORIGINAL");
      return { document_id: submitted.document_id, rejected_without_effect: true };
    }
    const pending = await status(page, submitted.document_id, "AWAITING_APPROVAL");
    requireValue(!pending.event_id, "CONSENT_BYPASSED");
    await decide(await session("custodian"), submitted, "APPROVE", `${label}-independent-hr-consent`);
    await terminal(page, submitted.document_id, "APPROVED");
    const applied = await status(page, submitted.document_id, deferEffect ? "AWAITING_EFFECT" : "APPLIED");
    await documentScreen(page, submitted);
    await page.getByRole("button", { name: "반영 상태 새로고침", exact: true }).click();
    await expect(page.getByText(deferEffect ? "반영: 승인됨 · 반영 대기" : "반영: 반영 완료", { exact: true })).toBeVisible();
    await capture(page, `${label}-${deferEffect ? "awaiting-effect" : "applied"}`);
    return { document_id: submitted.document_id, targets: payload.targets, status: applied };
  }
  try {
    if (extension) return await extension({ session, request, capture, documentScreen, terminal, decide,
      origin, ea, hrPath, adminPath, commands, screenshots });
    if (phase === "provision") {
      const page = await session("admin"), prior = await session("hr");
      for (const [role, scopes, actor] of [
        ["hr-document-request", ["hr:document:submit", "hr:leave:cancel"], "hr"],
        ["hr_approver", ["approval:read", "approval:decide", "approval:consent"], "custodian"],
        ["hr-cancellation-recovery", ["hr:leave-cancellation:retry"], "reviewer"],
      ]) {
        await request(page, "PUT", `${adminPath}/authorization/roles/${role}`, { command_id: randomUUID(), scopes, expected_revision: 0 });
        await request(page, "PUT", `${adminPath}/authorization/groups/${role}`, { command_id: randomUUID(), expected_revision: 0 });
        await request(page, "PUT", `${adminPath}/authorization/groups/${role}/roles/${role}`, { command_id: randomUUID(), expected_revision: 0 });
        const payload = { command_id: randomUUID(), expected_revision: 0 };
        const first = await request(page, "PUT", `${adminPath}/authorization/groups/${role}/members/${config[`${actor}_user`]}`, payload);
        const replay = await request(page, "PUT", `${adminPath}/authorization/groups/${role}/members/${config[`${actor}_user`]}`, payload);
        requireValue(first.record.revision === replay.record.revision, "ASSIGNMENT_REPLAY_CHANGED");
      }
      await request(prior, "GET", `${hrPath}/leave-cancellations/originals`, null, [401, 403]);
      await request(page, "GET", `${hrPath}/leave-cancellations/originals`, null, [403]);
      await request(page, "POST", `${adminPath}/approval-policies`, { approval_policy_id: config.cancel_policy_id,
        policy_key: "HR_CANCELLATION_REVIEW", name: "조직 승인과 독립 HR 합의", approval_domain: "BUSINESS_FORMAL",
        transaction_type: "DOCUMENT_SIGNOFF", effective_from: config.activation_time,
        stages: [{ position_type: "TEAM_LEAD", quorum_count: 1, separation_policy: "REQUESTER_EXCLUDED" },
          { routing_mode: "AUTHORITY_ROLE", authority_role: "hr_approver", quorum_count: 1, separation_policy: "REQUESTER_EXCLUDED" }] });
      await page.goto(origin + "/tenant-administration", { waitUntil: "domcontentloaded" });
      await page.getByRole("tab", { name: "Role과 Group", exact: true }).click();
      await expect(page.getByText("hr_approver", { exact: true }).first()).toBeVisible();
      await capture(page, "explicit-hr-role-group-provisioning");
      return { status: "PASS", current_role_group_provisioning: true, stale_session_denied: true, admin_not_hr: true, screenshots, commands };
    }
    if (phase === "originals") {
      const page = await session("hr");
      async function activate(path, payload) {
        let definition = await request(page, "POST", path, payload);
        for (const target_state of ["REVIEWED", "ADMITTED_INACTIVE", "ACTIVE"]) definition = await request(page, "POST", `${path}/${payload.definition_id}:transition`, {
          company_id: config.company_id, expected_version: definition.activation.version, target_state,
          ...(target_state === "ACTIVE" ? { effective_from: config.activation_time } : {}) });
        return definition;
      }
      requireLeaveDefinition(await request(page, "GET", `${ea}/catalog?renderer_version=2`), config);
      await activate(`${hrPath}/leave-cancellation-definitions`, { company_id: config.company_id, definition_id: config.cancel_definition_id,
        document_type_code: "HR.LEAVE.CANCEL", catalog_version: "hr-installed-cancellation", definition_version: 1,
        approval_policy_ref: config.cancel_policy_id, renderer_compatibility_version: 2,
        template_definition: { template_kind: "FIELD_LIST", title: { default: "휴가 취소 신청서", editable: true, required: true },
          fields: Object.entries({ original_document_id: "TEXT", original_document_revision: "NUMBER", original_document_content_hash: "TEXT", targets: "LEAVE_CANCELLATION_TARGETS", reason: "MULTILINE_TEXT" }).map(([key, control]) => ({ key, label: key, control, required: true })),
          handler_policy: { schema_version: "hr.leave-cancellation-policy.v1", policy_id: config.cancel_rules_id, version: 1,
            approval_policy_id: config.cancel_policy_id, effective_from: config.activation_time, allow_retroactive: true,
            requester_mode: "ORIGINAL_ACTIVE_EMPLOYEE", closed_period_mode: "EXPLICIT_REOPEN_REQUIRED", entitlement_period_mode: "ORIGINAL_ONLY", require_hr_consent: true } } });
      const originals = [];
      for (const kind of config.leave_classes) {
        const source = { employee: config.hr_user, kind, period_start: config.entitlement_start, period_end: config.entitlement_end, minutes: config.opening_minutes };
        const grant = { command_id: randomUUID(), company_id: config.company_id, employee_ref: config.hr_user, leave_class: kind,
          period_start: config.entitlement_start, period_end: config.entitlement_end, effective_date: config.entitlement_start,
          quantity_minutes: config.opening_minutes, source_kind: "OPENING_BALANCE", source_reference: `input:${config.tenant_id}:${kind}`,
          source_revision: 1, source_hash: digest(source), policy_reference: "declared-acceptance-leave-policy", policy_version: 1,
          policy_hash: digest({ policy: "explicit-test-input", kind }), reason: "독립된 개발 입력의 HR 권한 기반 휴가 부여" };
        const first = await request(page, "POST", `${hrPath}/leave-entitlements:issue`, grant);
        const replay = await request(page, "POST", `${hrPath}/leave-entitlements:issue`, grant);
        requireValue(first.effect_receipt_id === replay.effect_receipt_id, "ENTITLEMENT_REPLAY_CHANGED");
        const input = { document_id: randomUUID(), revision_id: randomUUID(), definition_id: config.leave_definition_id,
          company_code: config.company_code, title: `설치형 휴가 ${kind}`, project_code: null, attachment_manifest: [],
          payload: { leave_class: kind, leave_dates: { start: config.leave_start, end: config.leave_end }, quantity_minutes: config.original_minutes } };
        const draft = await request(page, "POST", `${ea}/documents`, input);
        await request(page, "POST", `${ea}/documents`, { ...input, title: "Altered replay" }, [409]);
        const preview = await request(page, "POST", `${ea}/documents/${draft.document_id}:preview-approval`, { effective_at: new Date().toISOString() });
        const submitted = await request(page, "POST", `${ea}/documents/${draft.document_id}:submit`, {
          effective_at: preview.effective_at ?? new Date().toISOString(), expected_version: draft.version,
          expected_revision: draft.current_revision_no, content_hash: draft.current_revision.content_hash,
          preview_hash: preview.preview_hash, selected_approvers: selectedApprovers(preview, config.reviewer_user) });
        await documentScreen(page, submitted);
        await capture(page, `${kind}-original-submitted`);
        await decide(await session("reviewer"), submitted, "APPROVE", `${kind}-original-organization-approval`);
        await terminal(page, submitted.document_id, "APPROVED");
        let facts;
        await expect.poll(async () => { facts = await request(page, "GET", `${hrPath}/leave-cancellations/originals/${submitted.document_id}`);
          return facts.days.every(day => day.application_state === "APPLIED"); }, { timeout: 120_000 }).toBe(true);
        originals.push({ ...facts, leave_class: kind });
      }
      return { status: "PASS", five_classes: true, originals, screenshots, commands };
    }
    if (phase === "normal") {
      const cancellations = [], annual = config.originals[0];
      cancellations.push(await cancel(annual, "annual-rejected", { reject: true }));
      cancellations.push(await cancel(annual, "annual-partial", { partial: true }));
      cancellations.push(await cancel(annual, "annual-remaining"));
      for (const original of config.originals.slice(1, -1)) cancellations.push(await cancel(original, original.leave_class));
      return { status: "PASS", cancellations, independent_consent_required: true, screenshots, commands };
    }
    if (phase === "fault") {
      const cancellation = await cancel(config.originals.at(-1), "restart-recovery", { deferEffect: true });
      return { status: "PASS", cancellation, publisher_paused_before_commit: true, screenshots, commands };
    }
    if (phase === "recover") {
      const page = await session("reviewer"), id = config.fault_cancellation.document_id;
      const blocked = await status(page, id, "BLOCKED", true);
      requireValue(blocked.can_retry && !blocked.reopen_required, "RECOVERY_NOT_READY");
      await page.goto(origin + "/electronic-approval", { waitUntil: "domcontentloaded" });
      await page.getByLabel("취소 문서 참조", { exact: true }).fill(id);
      await page.getByRole("button", { name: "반영 상태 조회", exact: true }).click();
      await page.getByLabel(/^복구 사유/).fill("HR 정상 복구 후 동일 승인 이벤트 재전달");
      await capture(page, "blocked-cancellation-after-owner-restart");
      const response = page.waitForResponse(reply => reply.request().method() === "POST" && new URL(reply.url()).pathname.endsWith(":retry-effect"));
      await page.getByRole("button", { name: "동일 요청 반영 재시도", exact: true }).click();
      const recorded = await response, receipt = await recorded.json();
      requireValue(recorded.ok() && receipt.event_id === blocked.event_id && receipt.event_payload_hash === blocked.event_payload_hash, "RECOVERY_IDENTITY_CHANGED");
      const applied = await status(page, id, "APPLIED", true);
      await page.getByRole("button", { name: "반영 상태 조회", exact: true }).click();
      await expect(page.getByText("반영: 반영 완료", { exact: true })).toBeVisible();
      await capture(page, "same-event-recovery-applied");
      return { status: "PASS", status_receipt: applied, retry_command: recorded.request().postDataJSON(), screenshots, commands };
    }
    requireValue(phase === "replay", "UNKNOWN_PHASE");
    const operator = await session("reviewer"), id = config.fault_cancellation.document_id;
    const replay = await request(operator, "POST", `${hrPath}/leave-cancellations/${id}:retry-effect`, config.retry_command);
    requireValue(replay.replayed === true && replay.event_id === config.recovered_status.event_id && replay.event_payload_hash === config.recovered_status.event_payload_hash, "RECOVERY_REPLAY_CHANGED");
    await request(operator, "POST", `${hrPath}/leave-cancellations/${id}:retry-effect`, { ...config.retry_command, reason: "Changed replay" }, [409]);
    const requester = await session("hr"), oldConsent = await session("custodian"), admin = await session("admin");
    for (const original of config.originals) {
      const current = await request(requester, "GET", `${hrPath}/leave-cancellations/originals/${original.document_id}`);
      requireValue(current.days.every(day => day.remaining_minutes === 0 && day.original_minutes === day.committed_cancelled_minutes), "CUMULATIVE_QUANTITY_DIFFERS");
    }
    await request(oldConsent, "GET", `${hrPath}/leave-cancellations/originals/${config.originals[0].document_id}`, null, [403]);
    const authority = await request(admin, "GET", `${adminPath}/authorization`);
    const membership = authority.group_members.find(row => row.group_id === "hr_approver" && row.subject_id === config.custodian_user);
    requireValue(Boolean(membership), "CONSENT_ASSIGNMENT_MISSING");
    await request(admin, "PUT", `${adminPath}/authorization/groups/hr_approver/members/${config.custodian_user}`,
      { command_id: randomUUID(), expected_revision: membership.revision, status: "DISABLED" });
    await request(oldConsent, "GET", `${ea}/documents`, null, [401, 403]);
    await oldConsent.goto(origin + "/electronic-approval", { waitUntil: "domcontentloaded" });
    await expect(oldConsent.getByLabel(/사번/).first()).toBeVisible();
    await capture(oldConsent, "revoked-hr-consent-session-denied");
    return { status: "PASS", exact_recovery_replay: true, changed_replay_denied: true,
      owner_boundary_denied: true, current_consent_revoked: true, all_original_quantities_cancelled: true, screenshots, commands };
  } catch (error) {
    await mkdir(config.screenshot_dir, { recursive: true, mode: 0o700 });
    return { status: "FAIL", phase, error: error.message, completed_commands: commands, screenshots, secret_included: false };
  } finally {
    for (const context of contexts) await context.close();
    await browser.close();
  }
}

if (process.argv[1] && fileURLToPath(import.meta.url) === resolve(process.argv[1])) {
  const config = JSON.parse(await readFile(process.env.NEX_HR_SETUP_PROFILE_FILE, "utf8"));
  const receipt = await runCancellationBrowser(config, process.env.NEX_HR_SETUP_PHASE);
  console.log(JSON.stringify(receipt));
  process.exitCode = receipt.status === "PASS" ? 0 : 1;
}
