import assert from "node:assert/strict";
import { mkdir, writeFile } from "node:fs/promises";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "@playwright/test";
import { createAeWebServer } from "./serve.mjs";

// Mocked presentation proof only. No owner state, grants or HR effect is created.
const root = fileURLToPath(new URL("..", import.meta.url));
const evidence = resolve(process.argv[2] ?? resolve(root, "../../reports/mybee/w80-ca00za9i4-ui-r1"));
await mkdir(evidence, { recursive: false });
const hash = `sha256:${"a".repeat(64)}`;
const originalId = "83000000-0000-4000-8000-000000000001";
const definitionId = "83000000-0000-4000-8000-000000000002";
let document = null;
let session = null;
const definition = { definition_id: definitionId, document_type_code: "HR.LEAVE.CANCEL", display_name_ko: "휴가 취소 신청서",
  aggregate_class: "NON_FINANCIAL_APPROVAL", amount_policy: "FORBIDDEN", project_policy: "FORBIDDEN", privacy_classification: "RESTRICTED_HR",
  definition_digest: hash, template_definition: { template_kind: "FIELD_LIST", title: { default: "휴가 취소 신청서", editable: true, required: true },
    fields: [{ key: "targets", label: "휴가 취소", control: "LEAVE_CANCELLATION_TARGETS", required: true }] } };
const original = { document_id: originalId, document_revision: 1, document_content_hash: hash, title: "연말 연차 신청",
  days: [{ effect_id: "83000000-0000-4000-8000-000000000003", leave_date: "2026-12-30", leave_class: "ANNUAL_LEAVE", original_minutes: 480, committed_cancelled_minutes: 120, remaining_minutes: 360, application_state: "APPLIED" }] };
function approval() {
  return { document_id: document.document_id, preview_hash: hash, revision_no: 1, document_version: 1, effective_at: new Date().toISOString(), required_stages: [
    { stage_order: 1, position_type: "TEAM_LEAD", line_type: "APPROVAL", candidates: [{ subject_id: "lead", display_name: "인사 팀장", authority_hash: hash }] },
    { stage_order: 2, position_type: "", line_type: "CONSENT", authority_role: "hr_approver", candidates: [] },
  ] };
}
const server = createAeWebServer({ rootDir: resolve(root, "dist") });
let browser;
const calls = [];
try {
  await new Promise(done => server.listen(0, "127.0.0.1", done));
  const origin = `http://127.0.0.1:${server.address().port}`;
  browser = await chromium.launch({ headless: process.env.NEX_MYBEE_PLAYWRIGHT_HEADED !== "1" });
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  await page.route("**/ae-api/**", async route => {
    const request = route.request();
    const path = new URL(request.url()).pathname.slice("/ae-api".length);
    calls.push({ path, method: request.method() });
    const reply = (value, status = 200) => route.fulfill({ status, json: value });
    if (path.endsWith("/session") && request.method() === "GET") return reply(session ?? {}, session ? 200 : 401);
    if (path.endsWith("/session/login")) {
      const now = Date.now();
      session = { browser_session_schema_version: "oa_browser_session.v1", session_id: "focused-ui-session", status: "ACTIVE", issuer: "nex-oa", audience: "nex-ae-api", token_use: "user",
        tenant_ref: { type: "oa.tenant", id: request.postDataJSON().tenant_id }, subject_ref: { type: "oa.user", id: "focused-owner" },
        scopes: ["workspace:use", "hr:leave:cancel"], roles: ["employee"], issued_at: new Date(now).toISOString(), expires_at: new Date(now + 3600000).toISOString(),
        metadata: { raw_token_included: false, service_token_included: false, password_included: false, browser_payload_owner_authoritative: false, claim_owner_authoritative: true } };
      return reply(session);
    }
    if (path === "/api/v1/workspaces" && request.method() === "POST") return reply({ workspace_schema_version: "ae_workspace_state.v1", workspace_id: "focused-workspace", chat_document_id: "focused-conversation", title: "내 업무 공간" });
    if (path === "/api/v1/electronic-approval/catalog") return reply({ items: [definition] });
    if (path === "/api/v1/electronic-approval/documents") return reply({ items: document ? [document] : [] });
    if (path === "/api/v1/hr/leave-cancellations/originals") return reply({ items: [{ document_id: originalId, title: original.title }], next_cursor: null });
    if (path.endsWith("/originals/" + originalId)) return reply(original);
    if (path === "/api/v1/electronic-approval/leave-cancellations") {
      const input = request.postDataJSON();
      assert.equal(input.company_id, undefined);
      assert.equal(input.actor_subject_id, undefined);
      document = { document_id: input.document_id, definition_id: definitionId, document_type_code: "HR.LEAVE.CANCEL", company_id: "company-private", state: "DRAFT", version: 1, current_revision_no: 1,
        current_revision: { revision_id: input.revision_id, title: input.title, project_code: null, payload: input.payload, content_hash: hash }, rejection_reason: null };
      return reply(document, 201);
    }
    if (path.endsWith(":preview-approval")) return reply(approval());
    if (path.endsWith(":preview-cancellation")) return reply({ preview: { preview_hash: hash, ready_to_submit: true, blocking_codes: [], targets: [{ quantity_minutes: 120, committed_cancelled_minutes: 120, original: { effect: { effective_date: "2026-12-30", quantity_minutes: 480 } } }] }, approval_preview: approval() });
    if (path.endsWith(":submit")) { document = { ...document, state: "APPROVED", version: 2 }; return reply(document); }
    if (document && path === "/api/v1/hr/leave-cancellations/" + document.document_id) return reply({ document_id: document.document_id, approval_state: document.state,
      effect_state: document.state === "DRAFT" ? "NOT_REQUESTED" : "APPLIED", delivery_state: document.state === "DRAFT" ? "NOT_REQUESTED" : "BLOCKED", attempt_count: 5, error_code: null, reopen_required: false, can_retry: false });
    return reply({}, 404);
  });
  await page.goto(origin);
  await page.getByLabel(/^사번\s*\*?$/).fill("UI-I4");
  await page.getByLabel(/^비밀번호\s*\*?$/).fill("focused-ui-only");
  await page.getByRole("button", { name: "로그인", exact: true }).click();
  await page.waitForURL("**/workspace");
  await page.goto(origin + "/electronic-approval");
  await page.getByRole("button", { name: /휴가 취소 신청서/ }).click();
  await page.getByLabel("승인된 원본 휴가").selectOption(originalId);
  await page.getByLabel("2026/12/30 취소 선택").check();
  await page.getByLabel("2026/12/30 취소 분").fill("120");
  await page.getByLabel(/취소 사유/).fill("휴가 일정 변경으로 일부 취소를 요청합니다.");
  await page.screenshot({ path: resolve(evidence, "001_cancellation-selection-desktop.png"), fullPage: true });
  await page.getByRole("button", { name: "초안 저장", exact: true }).click();
  await page.getByRole("button", { name: "결재선 조회" }).click();
  await page.getByText("2단계 · 인사 담당 합의").waitFor();
  await page.getByRole("button", { name: "취소 내용 확인" }).click();
  await page.getByText("취소 내용 확인 완료").waitFor();
  await page.screenshot({ path: resolve(evidence, "002_cancellation-review-desktop.png"), fullPage: true });
  await page.getByRole("button", { name: "취소 상신", exact: true }).click();
  await page.getByText("반영은 완료되었으며 전달 확인이 필요합니다.").waitFor();
  await page.screenshot({ path: resolve(evidence, "003_applied-delivery-blocked.png"), fullPage: true });
  const desktopFits = await fits(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: resolve(evidence, "004_cancellation-mobile.png"), fullPage: true });
  const mobileFits = await fits(page);
  assert(desktopFits && mobileFits, "Page horizontal overflow");
  const body = await page.locator("body").innerText();
  assert(!body.includes("company-private") && !body.includes(hash));
  const receipt = { status: "PASS", evidence_level: "FOCUSED_MOCKED_BROWSER_NOT_INSTALLED_ACCEPTANCE", screenshot_count: 4,
    checks: { desktop_fits: desktopFits, mobile_fits: mobileFits, mandatory_hr_consent: true, approval_effect_delivery_distinct: true, no_company_authority_input: true }, calls };
  await writeFile(resolve(evidence, "receipt.json"), JSON.stringify(receipt, null, 2), { flag: "wx" });
  console.log(JSON.stringify({ status: receipt.status, evidence_level: receipt.evidence_level, evidence, screenshot_count: 4 }));
} finally {
  if (browser) await browser.close();
  await new Promise(done => server.close(done));
}
async function fits(page) { return page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth); }
