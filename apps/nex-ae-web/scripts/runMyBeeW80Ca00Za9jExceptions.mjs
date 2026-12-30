#!/usr/bin/env node
import { randomUUID } from "node:crypto";
import { readFile } from "node:fs/promises";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { expect } from "@playwright/test";
import { runCancellationBrowser, selectedApprovers } from "./runMyBeeW80Ca00Za9i6Cancellation.mjs";

export const EXCEPTION_OPERATIONS = {
  "HR.DIRECT_ATTENDANCE.REQUEST": ["DIRECT_TO_SITE", "BUSINESS_TRIP", "REMOTE_WORK"],
  "HR.ATTENDANCE.ADJUST": ["MISSING_IN", "MISSING_OUT", "DEVICE_FAILURE", "ATTENDANCE_CORRECTION"],
};

export function exceptionDefinition(config, operation) {
  if (!EXCEPTION_OPERATIONS[operation]) throw new Error("HR_J_UNKNOWN_OPERATION");
  return { company_id: config.company_id, definition_id: config.exception_definition_ids[operation],
    document_type_code: operation, catalog_version: "hr-installed-exceptions-v1", definition_version: 1,
    approval_policy_ref: config.approval_policy_id,
    template_definition: { template_kind: "FIELD_LIST", title: { default: "근태 예외 검토 신청", editable: true, required: true },
      fields: [
        { key: "exception_kind", label: "예외 종류", control: "SELECT", required: true, options: EXCEPTION_OPERATIONS[operation] },
        { key: "effective_from", label: "시작 시각", control: "TEXT", required: true },
        { key: "effective_until", label: "종료 시각", control: "TEXT", required: true },
        { key: "recognized_minutes", label: "인정 시간(분)", control: "NUMBER", required: true },
      ] } };
}

export function exceptionInput(config, item) {
  if (!EXCEPTION_OPERATIONS[item.operation]?.includes(item.kind)) throw new Error("HR_J_KIND_OPERATION_MISMATCH");
  return { document_id: item.document_id, revision_id: item.revision_id,
    definition_id: config.exception_definition_ids[item.operation], company_code: config.company_code,
    title: `근태 예외 ${item.kind}${item.reject ? " 반려 검토" : " 승인 검토"}`, project_code: null, attachment_manifest: [],
    payload: { exception_kind: item.kind, effective_from: `${item.day}T09:00:00+09:00`,
      effective_until: `${item.day}T18:00:00+09:00`, recognized_minutes: 480 } };
}

export function requireLockedSubmitReplay(submitted, current, denial) {
  if (denial.error_code !== "EOS_EA_WORKFLOW_CONFLICT" || submitted.state !== "SUBMITTED"
    || current.state !== "SUBMITTED" || !submitted.approval_case_id
    || current.approval_case_id !== submitted.approval_case_id
    || current.version !== submitted.version || current.current_revision_no !== submitted.current_revision_no
    || current.current_revision.content_hash !== submitted.current_revision.content_hash) throw new Error("HR_J_LOCKED_SUBMIT_CHANGED");
}

export async function runExceptionBrowser(config, phase, env = process.env) {
  return runCancellationBrowser(config, phase, env, async ({ session, request, capture, documentScreen, terminal, decide,
    origin, ea, hrPath, adminPath, commands, screenshots }) => {
    const requireValue = (value, code) => { if (!value) throw new Error("HR_J_" + code); };
    if (phase === "provision") {
      const admin = await session("admin"), old = await session("hr"), role = "hr-exception-request";
      await request(admin, "PUT", `${adminPath}/authorization/roles/${role}`, { command_id: randomUUID(), scopes: ["hr:document:submit"], expected_revision: 0 });
      await request(admin, "PUT", `${adminPath}/authorization/groups/${role}`, { command_id: randomUUID(), expected_revision: 0 });
      await request(admin, "PUT", `${adminPath}/authorization/groups/${role}/roles/${role}`, { command_id: randomUUID(), expected_revision: 0 });
      const path = `${adminPath}/authorization/groups/${role}/members/${config.hr_user}`;
      const input = { command_id: randomUUID(), expected_revision: 0 };
      const first = await request(admin, "PUT", path, input), replay = await request(admin, "PUT", path, input);
      requireValue(first.record.revision === replay.record.revision, "ROLE_REPLAY_CHANGED");
      await request(old, "GET", `${ea}/documents`, null, [401, 403]);
      await admin.goto(origin + "/tenant-administration", { waitUntil: "domcontentloaded" });
      await admin.getByRole("tab", { name: "Role과 Group", exact: true }).click();
      await expect(admin.getByText(role, { exact: true }).first()).toBeVisible();
      await capture(admin, "explicit-exception-request-authority");
      return { status: "PASS", stale_session_denied: true, role_replay_identical: true, commands, screenshots };
    }
    const page = await session("hr");
    if (phase === "exceptions") {
      for (const operation of Object.keys(EXCEPTION_OPERATIONS)) {
        const input = exceptionDefinition(config, operation), path = `${hrPath}/document-definitions`;
        let definition = await request(page, "POST", path, input);
        for (const target_state of ["REVIEWED", "ADMITTED_INACTIVE", "ACTIVE"]) {
          definition = await request(page, "POST", `${path}/${input.definition_id}:transition`, {
            company_id: config.company_id, expected_version: definition.activation.version, target_state,
            ...(target_state === "ACTIVE" ? { effective_from: config.activation_time } : {}) });
        }
      }
      const catalog = await request(page, "GET", `${ea}/catalog?renderer_version=2`);
      requireValue(Object.values(config.exception_definition_ids).every(id => catalog.items.some(row => row.definition_id === id)), "ACTIVE_DEFINITION_MISSING");
      const documents = [];
      for (const item of config.exception_inputs) {
        const input = exceptionInput(config, item), draft = await request(page, "POST", `${ea}/documents`, input);
        const replay = await request(page, "POST", `${ea}/documents`, input);
        requireValue(draft.current_revision.content_hash === replay.current_revision.content_hash, "DRAFT_REPLAY_CHANGED");
        await request(page, "POST", `${ea}/documents`, { ...input, title: "Altered replay" }, [409]);
        await documentScreen(page, draft);
        await capture(page, `${item.kind}-${item.reject ? "reject" : "approve"}-draft-review`);
        await expect(page.getByRole("combobox", { name: "예외 종류", exact: true })).toHaveValue(item.kind);
        const preview = await request(page, "POST", `${ea}/documents/${draft.document_id}:preview-approval`, { effective_at: new Date().toISOString() });
        const submit = { effective_at: preview.effective_at ?? new Date().toISOString(), expected_version: draft.version,
          expected_revision: draft.current_revision_no, content_hash: draft.current_revision.content_hash,
          preview_hash: preview.preview_hash, selected_approvers: selectedApprovers(preview, config.reviewer_user) };
        const submitted = await request(page, "POST", `${ea}/documents/${draft.document_id}:submit`, submit);
        const repeated = await request(page, "POST", `${ea}/documents/${draft.document_id}:submit`, submit, [409]);
        requireLockedSubmitReplay(submitted, await request(page, "GET", `${ea}/documents/${draft.document_id}`), repeated);
        await documentScreen(page, submitted);
        await expect(page.getByRole("textbox", { name: "제목", exact: true })).toBeDisabled();
        await capture(page, `${item.kind}-${item.reject ? "reject" : "approve"}-submitted`);
        await decide(await session("reviewer"), submitted, item.reject ? "REJECT" : "APPROVE", `${item.kind}-${item.reject ? "rejection" : "independent-approval"}`, "근태 예외 사유와 적용 기간을 보완해 주세요.");
        const final = await terminal(page, submitted.document_id, item.reject ? "REJECTED" : "APPROVED");
        documents.push({ ...item, state: final.state, content_hash: final.current_revision.content_hash, submit,
          locked_submit_refused_without_change: true });
        await documentScreen(page, final);
        await capture(page, `${item.kind}-${final.state.toLowerCase()}`);
      }
      return { status: "PASS", documents, commands, screenshots };
    }
    requireValue(phase === "restart", "UNKNOWN_PHASE");
    for (const item of config.exception_documents) {
      const input = exceptionInput(config, item);
      const current = await request(page, "GET", `${ea}/documents/${item.document_id}`);
      requireValue(current.state === item.state && current.current_revision.content_hash === item.content_hash, "TERMINAL_DOCUMENT_CHANGED");
      const replay = await request(page, "POST", `${ea}/documents`, input);
      requireValue(replay.document_id === item.document_id && replay.current_revision.content_hash === item.content_hash, "RESTART_REPLAY_CHANGED");
      await request(page, "POST", `${ea}/documents`, { ...input, title: "Changed after restart" }, [409]);
    }
    await documentScreen(page, await request(page, "GET", `${ea}/documents/${config.exception_documents.at(-1).document_id}`));
    await capture(page, "exception-documents-after-owner-worker-restart");
    return { status: "PASS", terminal_documents_immutable: true, exact_replay: true, changed_replay_denied: true, commands, screenshots };
  });
}

if (process.argv[1] && fileURLToPath(import.meta.url) === resolve(process.argv[1])) {
  const config = JSON.parse(await readFile(process.env.NEX_HR_SETUP_PROFILE_FILE, "utf8"));
  const receipt = await runExceptionBrowser(config, process.env.NEX_HR_SETUP_PHASE);
  console.log(JSON.stringify(receipt));
  process.exitCode = receipt.status === "PASS" ? 0 : 1;
}
