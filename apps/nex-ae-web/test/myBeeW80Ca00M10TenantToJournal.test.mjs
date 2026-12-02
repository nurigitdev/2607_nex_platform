import assert from "node:assert/strict";
import test from "node:test";

import {
  effectiveAuthorizationScopes,
  singleJourneyChecks
} from "../scripts/runMyBeeW80Ca00M10TenantToJournal.mjs";

test("effective authorization reads the admitted OA response envelope", () => {
  assert.deepEqual(
    effectiveAuthorizationScopes({ authorization: { scopes: ["approval:decide"] } }),
    ["approval:decide"]
  );
  assert.equal(effectiveAuthorizationScopes({ scopes: ["legacy:shape"] }), null);
  assert.equal(effectiveAuthorizationScopes({ authorization: { scopes: "invalid" } }), null);
});

function result(overrides = {}) {
  return {
    business_stage_count: 2,
    business_decisions: [{}, {}],
    approved_envelope_present: true,
    voucher_created: true,
    terminal_status: "SUCCEEDED",
    decision_replay_statuses: [200, 200, 200, 200, 200],
    screen_capture_count: 7,
    accounting_documents: [
      {
        approval_domain: "BUSINESS_FORMAL",
        document_identity: "T001D260001:Candidate rev. 2"
      },
      {
        approval_domain: "NSL_WRITE",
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
