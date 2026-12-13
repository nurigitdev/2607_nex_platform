import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  ApprovalClientError,
  approvalDecisionRoute,
  approvalGateRoute,
  approvalInboxRoute,
  approvalProjectionRoute,
  assertApprovalPayloadSafe,
  buildApprovalDecisionRequest,
  buildDefaultMockApprovalInbox,
  createFetchApprovalClient,
  createMockApprovalClient,
  isApprovalGateExpired,
  normalizeApprovalDecision,
  normalizeApprovalGateDetail,
  normalizeApprovalInbox,
  normalizeUserApprovalProjection
} from "../src/approvalClient.js";

const GATE_ID = "42000000-0000-4000-8000-000000000001";
const DENIED_ID = "42000000-0000-4000-8000-000000000002";
const BUSINESS_ID = "42000000-0000-4000-8000-000000000003";
const EXPIRED_ID = "42000000-0000-4000-8000-000000000004";

function userProjection(overrides = {}) {
  return {
    schema_version: "ae_user_approval_projection.v1",
    tenant_id: "tenant-local",
    gate_id: GATE_ID,
    approval_domain: "NSL_WRITE",
    state: "PENDING",
    title: "승인 요청",
    summary: "전표 등록 요청을 검토합니다.",
    expires_at: "2026-11-09T09:00:00Z",
    approval_provider_type: "NSL",
    approval_target_ref: "approval-request-s08",
    business_operation_id: "operation-s08",
    requester: { status: "AVAILABLE", display_name: "김승인" },
    requested_at: { status: "AVAILABLE", value: "2026-11-08T08:00:00Z" },
    project: {
      id_status: "AVAILABLE",
      project_id: "project-nvt",
      display_status: "AVAILABLE",
      display_name: "NVT 프로젝트"
    },
    amount: { status: "AVAILABLE", value: "125000.00", currency: "KRW" },
    business_date: { status: "AVAILABLE", value: "2026-11-08" },
    accounts: {
      status: "AVAILABLE",
      items: [{ code: "8110", display_name: "여비교통비" }]
    },
    risk: { status: "AVAILABLE", level: "LOW", explanation: "예산 범위 내" },
    line_items: {
      status: "AVAILABLE",
      items: [
        {
          line_no: 1,
          description: "출장 교통비",
          account_code: "8110",
          amount: "125000.00",
          currency: "KRW"
        }
      ]
    },
    metadata: {
      source_contract: "wc_approval_gate_detail.v1",
      browser_join_required: false,
      protected_fields_included: false
    },
    ...overrides
  };
}

function accountingDocumentProjection(overrides = {}) {
  return {
    schema_version: "ae_accounting_document_projection.v1",
    status: "AVAILABLE",
    diagnostic_code: null,
    header: {
      project_code: "T001D260001",
      company_id: "company-1",
      approved_document_ref: "eos.approved-document-envelope:one",
      recognition_date: "2026-11-27",
      currency: "KRW",
      requester_subject_id: "employee-1001"
    },
    lines: [
      {
        line_no: 1,
        account_code: "520100",
        account_name: "외주인건비",
        description: "외주 인건비",
        debit: "125000.0000",
        credit: "0.0000",
        currency: "KRW"
      },
      {
        line_no: 2,
        account_code: "210200",
        account_name: "미지급금",
        description: null,
        debit: "0.0000",
        credit: "125000.0000",
        currency: "KRW"
      }
    ],
    totals: {
      debit: "125000.0000",
      credit: "125000.0000",
      difference: "0.0000",
      balanced: true
    },
    lineage: {
      candidate_id: "84000000-0000-4000-8000-000000000053",
      candidate_revision: 3,
      candidate_hash: `sha256:${"b".repeat(64)}`,
      approval_case_id: "case-1"
    },
    ...overrides
  };
}

function projectApplicationProjection(overrides = {}) {
  return {
    schema_version: "ae_project_application_review_projection.v1",
    project_request_code: "VO00R260001",
    application_revision: 3,
    application_state: "SUBMITTED",
    approval_state: "PENDING",
    name: "신규 개발 Project",
    overview: "고객용 개발 환경과 운영 절차를 구축합니다.",
    purpose_type: "D",
    requester_subject_id: "employee-1001",
    project_owner_subject_id: "employee-1001",
    project_manager_subject_id: "employee-2001",
    company_id: "company-1",
    nvt_project_id: "nvt-1",
    start_date: "2026-12-01",
    end_date: "2027-11-30",
    currency: "KRW",
    initial_members: [
      { subject_id: "employee-1001", member_role: "OWNER" },
      { subject_id: "employee-2001", member_role: "MANAGER" }
    ],
    attachment_count: 1,
    ...overrides
  };
}

describe("AE Web approval client", () => {
  it("builds bounded same-origin routes and exact decision requests", () => {
    const fetchClient = createFetchApprovalClient({
      baseUrl: "/ae-api",
      fetchImpl: async () => new Response("{}", { status: 200 })
    });
    const mockClient = createMockApprovalClient();
    assert.equal(approvalInboxRoute(), "/api/v1/approval-gates?limit=50");
    assert.equal(
      fetchClient.resolveResourceRoute("/api/v1/approval-gates/gate/attachments/item/content"),
      "/ae-api/api/v1/approval-gates/gate/attachments/item/content"
    );
    assert.equal(
      mockClient.resolveResourceRoute("/api/v1/approval-gates/gate/attachments/item/content"),
      "/api/v1/approval-gates/gate/attachments/item/content"
    );
    assert.throws(
      () => fetchClient.resolveResourceRoute("https://untrusted.example/evidence"),
      error => error.status === "APPROVAL_RESOURCE_ROUTE_INVALID"
    );
    assert.equal(approvalGateRoute(GATE_ID), `/api/v1/approval-gates/${GATE_ID}`);
    assert.equal(
      approvalDecisionRoute(GATE_ID),
      `/api/v1/approval-gates/${GATE_ID}/decisions`
    );
    assert.equal(
      approvalProjectionRoute(GATE_ID),
      `/api/v1/approval-gates/${GATE_ID}/user-projection`
    );
    assert.deepEqual(
      buildApprovalDecisionRequest({
        decision: "APPROVE",
        decisionComment: " Reviewed. ",
        correlationId: "conversation-s42",
        causationId: "interaction-s42"
      }),
      {
        schema_version: "wc_approval_decision_request.v1",
        decision: "APPROVE",
        decision_comment: "Reviewed.",
        correlation_id: "conversation-s42",
        causation_id: "interaction-s42"
      }
    );
    assert.throws(() => approvalInboxRoute(0), ApprovalClientError);
    assert.throws(() => approvalInboxRoute(101), ApprovalClientError);
    assert.throws(() => approvalGateRoute("bad"), ApprovalClientError);
    assert.throws(
      () => buildApprovalDecisionRequest({ decision: "DELETE" }),
      error => error.status === "APPROVAL_DECISION_INVALID"
    );
    assert.throws(
      () =>
        buildApprovalDecisionRequest({
          decision: "REJECT",
          decisionComment: "x".repeat(2001)
        }),
      error => error.status === "APPROVAL_DECISION_COMMENT_INVALID"
    );
  });

  it("normalizes authoritative user-facing values and explicit OPEN fields", () => {
    const available = normalizeUserApprovalProjection(userProjection());
    const open = normalizeUserApprovalProjection(
      userProjection({
        requester: { status: "OPEN", display_name: null },
        project: {
          id_status: "OPEN",
          project_id: null,
          display_status: "OPEN",
          display_name: null
        },
        amount: { status: "OPEN", value: null, currency: null },
        business_date: { status: "OPEN", value: null },
        accounts: { status: "OPEN", items: [] },
        risk: { status: "OPEN", level: null, explanation: null },
        line_items: { status: "OPEN", items: [] }
      })
    );

    assert.equal(available.requester.display_name, "김승인");
    assert.equal(available.project.display_name, "NVT 프로젝트");
    assert.equal(available.amount.value, "125000.00");
    assert.equal(available.accounts.items[0].code, "8110");
    assert.equal(open.requester.status, "OPEN");
    assert.equal(open.project.project_id, null);
    assert.equal(open.line_items.items.length, 0);
    assert.throws(
      () =>
        normalizeUserApprovalProjection(
          userProjection({ summary: '{"service_token":"private"}' })
        ),
      error => error.status === "APPROVAL_PROJECTION_INVALID"
    );
    assert.throws(
      () =>
        normalizeUserApprovalProjection(
          userProjection({
            requested_at: { status: "AVAILABLE", value: "2026-11-08T08:00:00" }
          })
        ),
      error => error.status === "APPROVAL_PROJECTION_INVALID"
    );
  });

  it("normalizes accounting documents and rejects malformed authority projections", () => {
    const available = normalizeUserApprovalProjection(
      userProjection({ accounting_document: accountingDocumentProjection() })
    );
    const unavailable = normalizeUserApprovalProjection(
      userProjection({
        accounting_document: accountingDocumentProjection({
          status: "UNAVAILABLE",
          diagnostic_code: "ae.eos_accounting_display_rejected",
          header: null,
          lines: [],
          totals: null,
          lineage: null
        })
      })
    );

    assert.equal(available.accounting_document.status, "AVAILABLE");
    assert.equal(available.accounting_document.lines.length, 2);
    assert.equal(unavailable.accounting_document.status, "UNAVAILABLE");
    assert.equal(unavailable.accounting_document.header, null);
    assert.throws(
      () =>
        normalizeUserApprovalProjection(
          userProjection({
            accounting_document: accountingDocumentProjection({
              lines: [
                accountingDocumentProjection().lines[0],
                accountingDocumentProjection().lines[0]
              ]
            })
          })
        ),
      error => error.status === "APPROVAL_PROJECTION_INVALID"
    );
    assert.throws(
      () =>
        normalizeUserApprovalProjection(
          userProjection({
            accounting_document: accountingDocumentProjection({
              lineage: {
                ...accountingDocumentProjection().lineage,
                candidate_hash: "sha256:bad"
              }
            })
          })
        ),
      error => error.status === "APPROVAL_PROJECTION_INVALID"
    );
  });

  it("preserves authority-bound Project application review projections", () => {
    const budget_intent = {
      schema_version: "ae_project_budget_intent.v1",
      mode: "ACCOUNT_DETAILED",
      context_kind: "CHILD_PROJECT",
      requested_posting_policy: null,
      fiscal_year: 2027,
      effective_from: "2027-01-01",
      effective_until: "2027-12-31",
      rationale: "Reviewed account plan",
      rough: null,
      account_lines: [{
        line_no: 1,
        account_code: "8110",
        currency: "KRW",
        amount: "1000000.0000",
        effective_from: "2027-01-01",
        effective_until: "2027-12-31",
        rationale: "External labor",
        partition_intent: null
      }]
    };
    const projected = normalizeUserApprovalProjection(
      userProjection({ project_application: projectApplicationProjection({ nvt_project_id: null, budget_intent }) })
    );

    assert.equal(projected.project_application.project_request_code, "VO00R260001");
    assert.equal(projected.project_application.initial_members.length, 2);
    assert.equal(projected.project_application.attachment_count, 1);
    assert.equal(projected.project_application.nvt_project_id, null);
    assert.equal(projected.project_application.budget_intent.account_lines[0].amount, "1000000.0000");
    assert.throws(
      () => normalizeUserApprovalProjection(
        userProjection({
          project_application: projectApplicationProjection({
            initial_members: [],
          })
        })
      ),
      error => error.status === "APPROVAL_PROJECTION_INVALID"
    );
  });

  it("normalizes and redacts inbox, detail, and decision contracts", () => {
    const inbox = normalizeApprovalInbox(buildDefaultMockApprovalInbox(), {
      clientMode: "mock",
      route: approvalInboxRoute()
    });
    const detail = normalizeApprovalGateDetail({
      schema_version: "wc_approval_gate_detail.v1",
      gate: inbox.gates[0],
      created_at: "2026-10-22T08:00:00Z",
      version: 1,
      decision_options: ["APPROVE", "REJECT"]
    });
    const decision = normalizeApprovalDecision({
      schema_version: "wc_approval_decision.v1",
      tenant_id: "tenant-local",
      decision_id: "42100000-0000-4000-8000-000000000001",
      approval_work_item_id: GATE_ID,
      decision: "APPROVE",
      decided_by: "owner-local",
      decision_comment: null,
      decision_version: 1,
      authorized_by_oa: true,
      oa_decision_ref: "oa-decision-s42",
      authorization_revision_hash: `sha256:${"a".repeat(64)}`,
      authorization_checked_at: "2026-10-22T09:00:00Z",
      decided_at: "2026-10-22T09:00:00Z"
    });

    assert.equal(inbox.gates.length, 4);
    assert.deepEqual(
      [...new Set(inbox.gates.map(gate => gate.approval_domain))].sort(),
      ["AGENT_FORMAL", "BUSINESS_FORMAL", "NSL_WRITE"]
    );
    assert.deepEqual(
      inbox.gates.find(gate => gate.gate_id === BUSINESS_ID).formal_approval,
      {
        schema_version: "business_formal_gate_view.p8.v1",
        current_stage: 1,
        stage_count: 2,
        requested_role: "TEAM_LEAD",
        eos_target_ref: "eos-stage-p8-s42",
        org_unit_id: "org-finance",
        project_id: "project-p8-s42",
        terminal_state: null
      }
    );
    assert.equal(detail.gate.gate_id, GATE_ID);
    assert.equal(decision.authorized_by_oa, true);
    assert.doesNotMatch(
      JSON.stringify({ inbox, detail, decision }),
      /protected_request|semantic_hash|resume_target_ref|service_token|source_ref/
    );
    assert.throws(
      () => assertApprovalPayloadSafe({ protected_request_ref: "private" }),
      error => error.status === "APPROVAL_PAYLOAD_UNSAFE"
    );
  });

  it("supports approve, reject, exact replay, conflict, denial, and expiry", async () => {
    const client = createMockApprovalClient({
      now: () => new Date("2026-10-22T09:00:00Z")
    });
    const request = buildApprovalDecisionRequest({ decision: "APPROVE" });
    const first = await client.submitApprovalDecision(GATE_ID, request);
    const replay = await client.submitApprovalDecision(GATE_ID, request);
    const rejected = await client.submitApprovalDecision(
      BUSINESS_ID,
      buildApprovalDecisionRequest({ decision: "REJECT" })
    );

    assert.equal(first.decision_id, replay.decision_id);
    assert.equal(client.getDecisionCallCount(), 3);
    assert.equal(rejected.decision, "REJECT");
    const rejectedDetail = await client.getApprovalGate(BUSINESS_ID);
    assert.equal(rejectedDetail.gate.state, "REJECTED");
    assert.equal(rejectedDetail.gate.formal_approval.terminal_state, "REJECTED");
    await assert.rejects(
      () =>
        client.submitApprovalDecision(
          GATE_ID,
          buildApprovalDecisionRequest({ decision: "REJECT" })
        ),
      error => error.status === "APPROVAL_DECISION_CONFLICT"
    );
    await assert.rejects(
      () => client.submitApprovalDecision(DENIED_ID, request),
      error => error.status === "APPROVAL_DECISION_UNAUTHORIZED" && error.httpStatus === 403
    );
    await assert.rejects(
      () => client.submitApprovalDecision(EXPIRED_ID, request),
      error => error.status === "APPROVAL_EXPIRED" && error.httpStatus === 409
    );
    const inbox = await client.listApprovalGates({ limit: 50 });
    assert.equal(inbox.gates.some(gate => gate.gate_id === GATE_ID), false);
    assert.equal(inbox.gates.some(gate => gate.gate_id === BUSINESS_ID), false);
  });

  it("loads safe mock detail and rejects missing identities and malformed requests", async () => {
    const client = createMockApprovalClient();
    const detail = await client.getApprovalGate(GATE_ID);
    const projection = await client.getApprovalProjection(BUSINESS_ID);
    assert.deepEqual(detail.decision_options, ["APPROVE", "REJECT"]);
    assert.equal(projection.project.project_id, "project-p8-s42");
    assert.equal(projection.project.display_status, "OPEN");
    await assert.rejects(
      () => client.getApprovalGate("42000000-0000-4000-8000-000000000099"),
      error => error.status === "APPROVAL_GATE_NOT_FOUND"
    );
    await assert.rejects(
      () => client.submitApprovalDecision(GATE_ID, { schema_version: "old" }),
      error => error.status === "APPROVAL_DECISION_REQUEST_INVALID"
    );
  });

  it("uses same-origin fetch without browser service headers", async () => {
    const calls = [];
    const inbox = buildDefaultMockApprovalInbox();
    const detail = {
      schema_version: "wc_approval_gate_detail.v1",
      gate: inbox.gates[0],
      created_at: "2026-10-22T08:00:00Z",
      version: 1,
      decision_options: ["APPROVE", "REJECT"]
    };
    const decision = {
      schema_version: "wc_approval_decision.v1",
      tenant_id: "tenant-local",
      decision_id: "42100000-0000-4000-8000-000000000001",
      approval_work_item_id: GATE_ID,
      decision: "APPROVE",
      decided_by: "owner-local",
      decision_comment: null,
      decision_version: 1,
      authorized_by_oa: true,
      oa_decision_ref: "oa-decision-s42",
      authorization_revision_hash: `sha256:${"a".repeat(64)}`,
      authorization_checked_at: "2026-10-22T09:00:00Z",
      decided_at: "2026-10-22T09:00:00Z"
    };
    const projection = userProjection({
      accounting_document: accountingDocumentProjection()
    });
    const responses = [inbox, detail, projection, decision];
    const client = createFetchApprovalClient({
      baseUrl: "/ae-api/",
      fetchImpl: async (url, options) => {
        calls.push({ url, options });
        return { ok: true, status: 200, json: async () => responses.shift() };
      }
    });

    await client.listApprovalGates();
    await client.getApprovalGate(GATE_ID);
    const normalizedProjection = await client.getApprovalProjection(GATE_ID);
    await client.submitApprovalDecision(
      GATE_ID,
      buildApprovalDecisionRequest({ decision: "APPROVE" })
    );

    assert.equal(calls[0].url, "/ae-api/api/v1/approval-gates?limit=50");
    assert.equal(calls[0].options.credentials, "same-origin");
    assert.equal(
      calls[2].url,
      `/ae-api/api/v1/approval-gates/${GATE_ID}/user-projection`
    );
    assert.equal(
      normalizedProjection.accounting_document.header.project_code,
      "T001D260001"
    );
    assert.equal(normalizedProjection.accounting_document.lines[0].account_name, "외주인건비");
    assert.equal(calls[3].options.method, "POST");
    for (const call of calls) {
      assert.equal(call.options.headers.Authorization, undefined);
      assert.equal(call.options.headers["X-NeX-Tenant-Id"], undefined);
      assert.equal(call.options.headers["X-NeX-Subject-Id"], undefined);
    }
  });

  it("maps fetch HTTP, network, malformed response, and missing fetch failures", async () => {
    const httpClient = createFetchApprovalClient({
      fetchImpl: async () => ({
        ok: false,
        status: 403,
        json: async () => ({
          error_code: "wc.approval_authorization_denied",
          detail: "Denied.",
          retryable: false
        })
      })
    });
    await assert.rejects(
      () => httpClient.listApprovalGates(),
      error => error.status === "wc.approval_authorization_denied" && error.httpStatus === 403
    );

    const networkClient = createFetchApprovalClient({
      fetchImpl: async () => {
        throw new Error("private");
      }
    });
    await assert.rejects(
      () => networkClient.listApprovalGates(),
      error => error.status === "APPROVAL_NETWORK_ERROR" && error.retryable
    );

    const malformedClient = createFetchApprovalClient({
      fetchImpl: async () => ({
        ok: true,
        status: 200,
        json: async () => ({ bad: true })
      })
    });
    await assert.rejects(
      () => malformedClient.listApprovalGates(),
      error => error.status === "APPROVAL_INBOX_INVALID"
    );

    assert.throws(
      () => createFetchApprovalClient({ fetchImpl: "bad" }),
      error => error.status === "APPROVAL_FETCH_REQUIRED"
    );
    assert.throws(
      () => createFetchApprovalClient({ baseUrl: 1, fetchImpl: async () => {} }),
      error => error.status === "APPROVAL_BASE_URL_INVALID"
    );
  });

  it("classifies expiration deterministically", () => {
    const gate = buildDefaultMockApprovalInbox().gates.at(-1);
    assert.equal(isApprovalGateExpired(gate, new Date("2026-10-22T09:00:00Z")), true);
    assert.equal(isApprovalGateExpired({ expires_at: null }), false);
    assert.equal(isApprovalGateExpired({ expires_at: "bad" }), false);
  });

  it("rejects malformed contract branches", () => {
    const inbox = buildDefaultMockApprovalInbox();
    assert.throws(() => normalizeApprovalInbox({}), ApprovalClientError);
    assert.throws(
      () => normalizeApprovalInbox({ ...inbox, returned_count: 1 }),
      ApprovalClientError
    );
    assert.throws(
      () => normalizeApprovalInbox({ ...inbox, subject_ref: { type: "bad", id: "x" } }),
      error => error.status === "APPROVAL_SUBJECT_INVALID"
    );
    assert.throws(
      () =>
        normalizeApprovalGateDetail({
          schema_version: "wc_approval_gate_detail.v1",
          gate: inbox.gates[0],
          created_at: "now",
          version: 0,
          decision_options: ["APPROVE", "REJECT"]
        }),
      error => error.status === "APPROVAL_INTEGER_INVALID"
    );
    assert.throws(
      () => normalizeApprovalDecision({ schema_version: "old" }),
      error => error.status === "APPROVAL_DECISION_RESPONSE_INVALID"
    );

    const missingFormal = structuredClone(inbox);
    delete missingFormal.gates[2].formal_approval;
    assert.throws(
      () => normalizeApprovalInbox(missingFormal),
      error => error.status === "BUSINESS_FORMAL_PROJECTION_INVALID"
    );

    const mismatchedTarget = structuredClone(inbox);
    mismatchedTarget.gates[2].formal_approval.eos_target_ref = "eos-stage-other";
    assert.throws(
      () => normalizeApprovalInbox(mismatchedTarget),
      error => error.status === "BUSINESS_FORMAL_TARGET_INVALID"
    );

    const invalidProgress = structuredClone(inbox);
    invalidProgress.gates[2].formal_approval.current_stage = 3;
    assert.throws(
      () => normalizeApprovalInbox(invalidProgress),
      error => error.status === "BUSINESS_FORMAL_PROGRESS_INVALID"
    );

    const crossedDomain = structuredClone(inbox);
    crossedDomain.gates[0].formal_approval = crossedDomain.gates[2].formal_approval;
    assert.throws(
      () => normalizeApprovalInbox(crossedDomain),
      error => error.status === "BUSINESS_FORMAL_DOMAIN_INVALID"
    );
  });
});
