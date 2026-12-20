import assert from "node:assert/strict";
import test from "node:test";

import {
  materializeReadCase,
  organizationReadCases,
  privacySafe,
  resultHeading
} from "../scripts/runMyBeeW80Ca00Yb10OrganizationRead.mjs";

const ENV = {
  NEX_MYBEE_W80_CA00YB10_ORGANIZATION_NAME: "기술연구소",
  NEX_MYBEE_W80_CA00YB10_MEMBER_NAME: "장수빈",
  NEX_MYBEE_W80_CA00YB10_PROJECT_CODE: "VO00D260001",
  NEX_MYBEE_W80_CA00YB10_PERIOD_START: "2026-12-01",
  NEX_MYBEE_W80_CA00YB10_PERIOD_END: "2027-01-01",
  NEX_MYBEE_W80_CA00YB10_HISTORY_OBSERVED_FROM: "2026-12-20T09:29:55Z",
  NEX_MYBEE_W80_CA00YB10_HISTORY_OBSERVED_UNTIL: "2026-12-20T09:30:00Z",
  NEX_MYBEE_W80_CA00YB10_FISCAL_YEAR: "2026",
  NEX_MYBEE_W80_CA00YB10_PERIOD_NO: "12"
};

test("defines all eight canonical organization READ operations without authority IDs", () => {
  const cases = organizationReadCases(ENV);
  assert.equal(cases.length, 10);
  assert.deepEqual(
    new Set(cases.map(item => item.operationId)),
    new Set([
      "PROJECT.PROJECT.LIST",
      "PROJECT.PROJECT.GET",
      "BUSINESS.PROPOSAL.LIST",
      "BUSINESS.PROPOSAL.GET",
      "FINANCE.VOUCHER.LIST",
      "FINANCE.VOUCHER.GET",
      "FINANCE.PROJECT_PNL.LIST",
      "FINANCE.PROJECT_PNL.GET"
    ])
  );
  const serialized = JSON.stringify(cases);
  assert.equal(serialized.includes("subject_id"), false);
  assert.equal(serialized.includes("organization_id"), false);
  assert.equal(serialized.includes("authority_hash"), false);
  assert.match(cases[2].prompt, /장수빈/u);
  assert.equal(cases[1].payload.organization_scope.roster_time_mode, "DURING");
  assert.equal(
    cases[1].payload.organization_scope.period_start,
    "2026-12-20T09:29:55.000Z"
  );
  assert.equal(
    cases[1].payload.organization_scope.period_end,
    "2026-12-20T09:30:00.000Z"
  );
  assert.match(cases[1].prompt, /조직 이력 관측 구간/u);
  assert.equal(
    materializeReadCase(cases[5], { proposal: "BP-2026-0001" }).payload.proposal_no,
    "BP-2026-0001"
  );
  assert.match(cases[5].prompt, /업무자료 기간은 2026-12-01부터 2027-01-01 전까지/u);
  assert.match(cases[5].prompt, /조직 이력 관측 구간은/u);
  assert.match(cases[7].prompt, /업무자료 기간은 2026-12-01부터 2027-01-01 전까지/u);
  assert.match(cases[7].prompt, /조직 이력 관측 구간은/u);
});

test("maps operation families to user-facing headings", () => {
  assert.equal(resultHeading("PROJECT.PROJECT.LIST"), "Project 조회 결과");
  assert.equal(resultHeading("BUSINESS.PROPOSAL.LIST"), "품의 조회 결과");
  assert.equal(resultHeading("FINANCE.VOUCHER.LIST"), "전표 조회 결과");
  assert.equal(
    resultHeading("FINANCE.PROJECT_PNL.GET"),
    "Project 손익 조회 결과"
  );
});

test("rejects owner projections containing internal identity or receipts", () => {
  assert.equal(privacySafe({ items: [{ project_code: "VO00D260001" }] }), true);
  assert.equal(privacySafe({ subject_id: "private" }), false);
  assert.equal(privacySafe({ receipt_hash: `sha256:${"a".repeat(64)}` }), false);
});
