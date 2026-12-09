import { describe, expect, it } from "vitest";

import type { ProjectPnlBusinessSummary } from "./BusinessResultCard";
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
