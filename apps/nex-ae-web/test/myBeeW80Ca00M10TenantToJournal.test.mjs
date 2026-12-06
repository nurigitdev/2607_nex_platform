import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

import {
  accessHistoryIdentityChecks,
  activeLeadershipPosition,
  admittedApprovedProject,
  effectiveAuthorizationScopes,
  hasActiveLeadershipAssignment,
  projectCommandAdmission,
  singleJourneyChecks
} from "../scripts/runMyBeeW80Ca00M10TenantToJournal.mjs";

test("approved Project admission requires the complete downstream handoff", () => {
  const approved = {
    name: "Installed Project",
    state: "APPROVED",
    project_request_code: "T901R260001",
    approved_project_code: "T901D260001",
    handoff_readiness: { downstream_ready: true }
  };
  assert.equal(
    admittedApprovedProject([approved], "Installed Project")?.approved_project_code,
    "T901D260001"
  );
  assert.equal(
    admittedApprovedProject([
      { ...approved, handoff_readiness: { downstream_ready: false } }
    ], "Installed Project"),
    null
  );
  assert.equal(admittedApprovedProject([approved], "Other Project"), null);
});

test("Project command admission preserves submit and approval failure identity", () => {
  assert.deepEqual(
    projectCommandAdmission([
      { command: "submit", status: 200, body: {} },
      { command: "request-approval", status: 200, body: {} }
    ]),
    { submit_status: 200, approval_status: 200 }
  );
  assert.throws(
    () => projectCommandAdmission([
      {
        command: "submit",
        status: 403,
        body: { error_code: "eos.project_application_submit_denied" }
      }
    ]),
    /ProjectCommandFailed:submit:403:eos.project_application_submit_denied/
  );
  assert.throws(
    () => projectCommandAdmission([
      { command: "submit", status: 200, body: {} },
      {
        command: "request-approval",
        status: 409,
        body: { error_code: "eos.project_application_policy_missing" }
      }
    ]),
    /ProjectCommandFailed:request-approval:409:eos.project_application_policy_missing/
  );
  assert.throws(
    () => projectCommandAdmission([{ command: "submit", status: 200, body: {} }]),
    /ProjectCommandMissing:request-approval/
  );
});

test("post-restart access history checks remain available to the final receipt", () => {
  const checks = accessHistoryIdentityChecks(
    [
      {
        subject_identity: { account_id: "tenant-admin", display_name: "Tenant Admin" },
        occurred_at: "2026-12-02T09:00:00+09:00"
      },
      {
        subject_identity: { account_id: "requester", display_name: "Requester" },
        created_at: "2026-12-02T09:01:00+09:00"
      }
    ],
    ["tenant-admin", "requester"],
    ["Tenant Admin", "Requester"]
  );

  assert.deepEqual(checks, {
    accounts_present: true,
    names_present: true,
    timestamps_present: true
  });
  assert.equal(
    accessHistoryIdentityChecks([], ["tenant-admin"], ["Tenant Admin"]).accounts_present,
    false
  );
});

test("effective authorization reads the admitted OA response envelope", () => {
  assert.deepEqual(
    effectiveAuthorizationScopes({ authorization: { scopes: ["approval:decide"] } }),
    ["approval:decide"]
  );
  assert.equal(effectiveAuthorizationScopes({ scopes: ["legacy:shape"] }), null);
  assert.equal(effectiveAuthorizationScopes({ authorization: { scopes: "invalid" } }), null);
});

test("organization leadership admission reuses active product master data", () => {
  const positions = [
    {
      position_id: "position-team-lead",
      org_unit_id: "unit-business",
      position_type: "TEAM_LEAD",
      status: "ACTIVE"
    },
    {
      position_id: "position-inactive",
      org_unit_id: "unit-business",
      position_type: "CEO",
      status: "INACTIVE"
    }
  ];
  const assignments = [
    {
      position_id: "position-team-lead",
      principal_id: "approver-one",
      status: "ACTIVE"
    }
  ];
  assert.equal(
    activeLeadershipPosition(positions, "unit-business", "TEAM_LEAD")?.position_id,
    "position-team-lead"
  );
  assert.equal(activeLeadershipPosition(positions, "unit-business", "CEO"), null);
  assert.equal(
    hasActiveLeadershipAssignment(assignments, "position-team-lead", "approver-one"),
    true
  );
  assert.equal(
    hasActiveLeadershipAssignment(assignments, "position-team-lead", "approver-two"),
    false
  );
});

function result(overrides = {}) {
  return {
    business_stage_count: 2,
    business_decisions: [{}, {}],
    approved_envelope_present: true,
    spend_evidence_ready: true,
    voucher_created: true,
    terminal_status: "SUCCEEDED",
    decision_replay_statuses: [200, 200, 200, 200, 200],
    screen_capture_count: 7,
    accounting_documents: [
      {
        approval_domain: "BUSINESS_FORMAL",
        evidence_name: "receipt-installed-journey.pdf",
        document_identity: "T001D260001:Candidate rev. 2"
      },
      {
        approval_domain: "NSL_WRITE",
        evidence_name: "receipt-installed-journey.pdf",
        document_identity: "T001D260001:Candidate rev. 2"
      }
    ],
    ...overrides
  };
}

test("single installed journey requires two business stages and immutable journal", () => {
  assert.equal(Object.values(singleJourneyChecks([result()])).every(Boolean), true);
  assert.equal(
    singleJourneyChecks([result({ business_decisions: [{}] })])
      .two_distinct_business_stages,
    false
  );
  assert.equal(
    singleJourneyChecks([result({ terminal_status: "FAILED" })])
      .immutable_journal_completed,
    false
  );
  assert.equal(
    singleJourneyChecks([result({ spend_evidence_ready: false })])
      .spend_evidence_ready_before_voucher,
    false
  );
});

test("single installed journey rejects accounting lineage drift and replay conflict", () => {
  const drifted = result({
    accounting_documents: [
      { approval_domain: "BUSINESS_FORMAL", document_identity: "one" },
      { approval_domain: "NSL_WRITE", document_identity: "two" }
    ]
  });
  assert.equal(singleJourneyChecks([drifted]).accounting_lineage_visible, false);
  assert.equal(
    singleJourneyChecks([result({ decision_replay_statuses: [200, 409] })])
      .all_replays_idempotent,
    false
  );
  assert.equal(singleJourneyChecks([]).exactly_one_journey, false);
});

test("Project approval diagnostics remain identity and route bounded", async () => {
  const source = await readFile(
    new URL("../scripts/runMyBeeW80Ca00M10TenantToJournal.mjs", import.meta.url),
    "utf8"
  );
  assert.match(source, /ProjectApprovalFailure:/);
  assert.match(source, /requestfailed/);
  assert.match(source, /ApprovedProjectFetchFailure:/);
  assert.match(source, /approvedFetchFailures \+= 1/);
  assert.match(source, /draftActionDeadline = Date\.now\(\) \+ 30_000/);
  assert.match(source, /while \(Date\.now\(\) < draftActionDeadline && await createButton\.isDisabled\(\)\)/);
  assert.match(source, /ProjectDraftCreateFailure:/);
  assert.match(source, /ProjectAttachmentSaveFailure:/);
  assert.match(source, /ProjectAttachmentSaveIncomplete:/);
  assert.match(source, /saveProjectDraftAttachment\(page, projectRequestCode\)/);
  assert.match(source, /waitForApprovedProjectProjection\(/);
  assert.match(source, /ApprovedProjectProjectionTimeout/);
  const projectionWait = source.slice(
    source.indexOf("async function waitForApprovedProjectProjection"),
    source.indexOf("async function authenticatedPage")
  );
  assert.match(projectionWait, /name: projectName,[\s\S]+exact: true/);
  assert.match(projectionWait, /filter\(\{ has: projectNameCell \}\)/);
  assert.doesNotMatch(
    projectionWait,
    /filter\(\{ hasText: projectName \}\)/
  );
  assert.match(source, /name: "Project 신청 내용", exact: true/);
  assert.doesNotMatch(source, /name: "Project 신청 결재", exact: true/);
  assert.match(source, /diagnostic-project-approval-/);
  assert.match(source, /approvalResponses\.slice\(-6\)/);
  assert.match(source, /error\.message\.replace\([^\n]+\.slice\(0, 512\)/);
  assert.doesNotMatch(source, /networkFailures\.push\([^)]*postData/s);
});
