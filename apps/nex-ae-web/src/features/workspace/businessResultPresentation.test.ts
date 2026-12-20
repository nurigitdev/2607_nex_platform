import { describe, expect, it } from "vitest";

import type {
  ProjectPnlBusinessSummary,
  TemporalReadBusinessSummary,
} from "./BusinessResultCard";
import { presentBusinessResult } from "./businessResultPresentation";

const SUMMARY: ProjectPnlBusinessSummary = {
  resultType: "FINANCE.PROJECT_PNL",
  schemaVersion: "ae_business_result_summary.v1",
  outcome: "RECONCILED_AND_VERIFIED",
  projectCode: "VO00D260001",
  fiscalYear: 2026,
  periodNo: 12,
  functionalCurrency: "KRW",
  postedRevenue: "0.0000",
  postedDirectCost: "165000.0000",
  postedAllocatedCost: "0.0000",
  postedOperatingResult: "-165000.0000",
  reconciliationStatus: "VERIFIED",
  freshnessStatus: "CURRENT",
  projectionVersion: 1,
  projectionHash: `sha256:${"f".repeat(64)}`,
  directSourcePoolCount: 2,
};

describe("Project P&L business result presentation", () => {
  it("renders the owner-safe accounting period and signed totals", () => {
    const result = presentBusinessResult({
      status: "SUCCEEDED",
      businessSummary: SUMMARY,
    });

    expect(result).toMatchObject({
      kind: "project-pnl",
      title: "Project 손익 결과",
      projectCode: "VO00D260001",
      periodLabel: "2026년 12월",
      stateLabel: "검증 완료 · 최신",
      revenue: "0",
      directCost: "165,000",
      allocatedCost: "0",
      operatingResult: "-165,000",
    });
  });
});

describe("Temporal Project READ presentation", () => {
  it("renders Korean-default filters and owner-safe Project identity", () => {
    const summary: TemporalReadBusinessSummary = {
      resultType: "MYBEE.TEMPORAL_READ",
      schemaVersion: "ae_business_result_summary.v1",
      operationId: "PROJECT.PROJECT.LIST",
      outcome: "QUERY_COMPLETED",
      filter: {
        mode: "CURRENT",
        rangeStart: "2026-12-17T00:00:00Z",
        rangeEnd: "2026-12-17T00:00:00Z",
        statusFilter: ["ACTIVE"],
      },
      items: [{
        projectCode: "VO00D260001",
        projectName: "Orion",
        status: "ACTIVE",
        startDate: "2026-01-01",
        endDate: null,
        currency: "KRW",
        membershipRole: "MEMBER",
        authorizedAsOf: "2026-12-17T00:00:00Z",
        periodLabel: null,
        freshness: null,
        reconciliationStatus: null,
        postedRevenue: null,
        postedDirectCost: null,
        postedAllocatedCost: null,
        postedOperatingResult: null,
      }],
      nextPageAvailable: false,
      omissionReasonCodes: [],
      fresh: true,
      decidedAt: "2026-12-17T00:00:00Z",
      sourceResultHash: `sha256:${"a".repeat(64)}`,
    };

    expect(presentBusinessResult({ status: "SUCCEEDED", businessSummary: summary }))
      .toMatchObject({
        kind: "temporal-read",
        title: "Project 조회 결과",
        filterLabel: "2026-12-17 ~ 2026-12-17 · ACTIVE",
        items: [{
          identity: "VO00D260001",
          title: "Orion",
          detailLabel: "ACTIVE · MEMBER",
        }],
      });
  });

  it("renders proposal and Voucher READ items without internal payloads", () => {
    const proposal: TemporalReadBusinessSummary = {
      resultType: "MYBEE.TEMPORAL_READ",
      schemaVersion: "ae_business_result_summary.v1",
      operationId: "BUSINESS.PROPOSAL.LIST",
      outcome: "QUERY_COMPLETED",
      filter: {
        mode: "RESOURCE_PERIOD",
        rangeStart: "2026-12-01T00:00:00Z",
        rangeEnd: "2027-01-01T00:00:00Z",
        statusFilter: ["APPROVED"],
      },
      items: [{
        resourceKind: "BUSINESS_PROPOSAL",
        referenceNo: "BP-2026-0001",
        revisionNo: 2,
        title: "개발 장비 도입 품의",
        state: "APPROVED",
        projectCodes: ["VO00D260001"],
        amount: "1000000.0000",
        currency: "KRW",
        submittedAt: "2026-12-17T00:00:00Z",
        decidedAt: "2026-12-18T00:00:00Z",
        content: null,
        attachmentCount: 1,
      }],
      nextPageAvailable: false,
      omissionReasonCodes: [],
      fresh: true,
      decidedAt: null,
      sourceResultHash: `sha256:${"b".repeat(64)}`,
    };
    expect(presentBusinessResult({ status: "SUCCEEDED", businessSummary: proposal }))
      .toMatchObject({
        kind: "temporal-read",
        title: "품의 조회 결과",
        items: [{
          identity: "BP-2026-0001",
          title: "개발 장비 도입 품의",
          amountLabel: "1,000,000",
        }],
      });
  });
});
