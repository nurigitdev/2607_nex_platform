import type {
  BusinessSummary,
  ProjectAllocationBusinessSummary,
  ProjectPnlBusinessSummary,
  TemporalReadBusinessSummary,
  VoucherBusinessSummary,
  WorkspaceResultProjection,
} from "./BusinessResultCard";
import { formatMoneyNumber } from "../../shared/money/moneyPolicy";

interface CommonBusinessResultPresentation {
  readonly successful: boolean;
  readonly statusLabel: string;
  readonly title: string;
  readonly description: string;
  readonly artifactLabel: string | null;
  readonly warnings: readonly string[];
}

export interface VoucherResultPresentation extends CommonBusinessResultPresentation {
  readonly kind: "voucher";
  readonly voucherNumber: string;
  readonly projectCode: string;
  readonly currency: string;
  readonly approvalLabel: string;
  readonly lines: readonly {
    readonly lineNo: number;
    readonly side: "차변" | "대변" | "관련";
    readonly accountCode: string;
    readonly debit: string;
    readonly credit: string;
  }[];
  readonly debitTotal: string;
  readonly creditTotal: string;
}

export interface ProjectAllocationResultPresentation extends CommonBusinessResultPresentation {
  readonly kind: "project-allocation";
  readonly headline: string;
  readonly projects: readonly {
    readonly projectCode: string;
    readonly stateLabel: string;
  }[];
}

export interface GenericResultPresentation extends CommonBusinessResultPresentation {
  readonly kind: "generic";
}

export interface ProjectPnlResultPresentation extends CommonBusinessResultPresentation {
  readonly kind: "project-pnl";
  readonly projectCode: string;
  readonly periodLabel: string;
  readonly stateLabel: string;
  readonly revenue: string;
  readonly directCost: string;
  readonly allocatedCost: string;
  readonly operatingResult: string;
}

export interface TemporalReadResultPresentation extends CommonBusinessResultPresentation {
  readonly kind: "temporal-read";
  readonly filterLabel: string;
  readonly items: readonly {
    readonly identity: string;
    readonly title: string;
    readonly periodLabel: string | null;
    readonly detailLabel: string;
    readonly amountLabel: string | null;
  }[];
  readonly notice: string | null;
}

export type BusinessResultPresentation =
  | VoucherResultPresentation
  | ProjectAllocationResultPresentation
  | ProjectPnlResultPresentation
  | TemporalReadResultPresentation
  | GenericResultPresentation;

export function presentBusinessResult(
  result: WorkspaceResultProjection,
): BusinessResultPresentation {
  const common = commonPresentation(result);
  const summary = result.businessSummary ?? null;
  if (summary?.resultType === "FINANCE.VOUCHER_DRAFT") {
    return presentVoucher(summary, common);
  }
  if (summary?.resultType === "FINANCE.PROJECT_ALLOCATION") {
    return presentProjectAllocation(summary, common);
  }
  if (summary?.resultType === "FINANCE.PROJECT_PNL") {
    return presentProjectPnl(summary, common);
  }
  if (summary?.resultType === "MYBEE.TEMPORAL_READ") {
    return presentTemporalRead(summary, common);
  }
  return {
    ...common,
    kind: "generic",
    title: "요청 처리 결과",
    description: common.successful
      ? "요청 처리가 끝났습니다. 표시 가능한 업무 요약을 확인해 주세요."
      : "요청을 완료하지 못했습니다. 아래 안내를 확인해 주세요.",
  };
}

function presentTemporalRead(
  summary: TemporalReadBusinessSummary,
  common: CommonBusinessResultPresentation,
): TemporalReadResultPresentation {
  const pnl = summary.operationId.startsWith("FINANCE.PROJECT_PNL");
  const proposal = summary.operationId.startsWith("BUSINESS.PROPOSAL");
  const voucher = summary.operationId.startsWith("FINANCE.VOUCHER");
  const detail = summary.operationId.endsWith(".GET");
  return {
    ...common,
    kind: "temporal-read",
    title: proposal
      ? "품의 조회 결과"
      : voucher
        ? "전표 조회 결과"
        : pnl
          ? "Project 손익 조회 결과"
          : "Project 조회 결과",
    description: detail
      ? "요청한 Project의 권한 범위 내 상세 결과입니다."
      : "현재 권한과 지정한 기간을 기준으로 조회한 결과입니다.",
    filterLabel: temporalFilterLabel(summary),
    items: summary.items.map(item => temporalReadPresentationItem(item)),
    notice: summary.nextPageAvailable
      ? "추가 결과가 있습니다. 다음 페이지를 조회할 수 있습니다."
      : summary.omissionReasonCodes.length > 0
        ? "권한 또는 증적 조건에 따라 일부 항목이 제외되었습니다."
        : null,
  };
}

function temporalReadPresentationItem(
  item: TemporalReadBusinessSummary["items"][number],
): TemporalReadResultPresentation["items"][number] {
  if ("resourceKind" in item) {
    if (item.resourceKind === "BUSINESS_PROPOSAL") {
      return {
        identity: item.referenceNo,
        title: item.title ?? "품의서",
        periodLabel: null,
        detailLabel: [item.state, ...(item.projectCodes ?? [])].join(" · "),
        amountLabel: item.amount
          ? formatMoneyNumber(item.amount, item.currency)
          : null,
      };
    }
    return {
      identity: item.referenceNo,
      title: item.journalNo ? `회계전표 ${item.journalNo}` : "전표",
      periodLabel: item.recognitionDate ?? null,
      detailLabel: [item.state, item.projectCode].filter(Boolean).join(" · "),
      amountLabel: item.totalDebit
        ? `차변 ${formatMoneyNumber(item.totalDebit, item.currency)} · 대변 ${formatMoneyNumber(item.totalCredit ?? "0", item.currency)}`
        : null,
    };
  }
  return {
    identity: item.projectCode,
    title: item.projectName,
    periodLabel: item.periodLabel,
    detailLabel: item.periodLabel
      ? `${item.periodLabel} · ${freshnessLabel(item.freshness)}`
      : [item.status, item.membershipRole].filter(Boolean).join(" · ") || "조회 가능",
    amountLabel: item.postedOperatingResult === null
      ? null
      : `영업손익 ${formatMoneyNumber(item.postedOperatingResult, item.currency)}`,
  };
}

function temporalFilterLabel(summary: TemporalReadBusinessSummary): string {
  const range = summary.filter.rangeStart && summary.filter.rangeEnd
    ? `${summary.filter.rangeStart.slice(0, 10)} ~ ${summary.filter.rangeEnd.slice(0, 10)}`
    : summary.filter.mode === "CURRENT" ? "현재" : summary.filter.mode;
  const statuses = summary.filter.statusFilter.length > 0
    ? ` · ${summary.filter.statusFilter.join(", ")}`
    : "";
  return `${range}${statuses}`;
}

function freshnessLabel(value: string | null): string {
  return value === "CURRENT" ? "최신" : "갱신 확인 필요";
}

function presentProjectPnl(
  summary: ProjectPnlBusinessSummary,
  common: CommonBusinessResultPresentation,
): ProjectPnlResultPresentation {
  return {
    ...common,
    kind: "project-pnl",
    title: "Project 손익 결과",
    description: "Project 손익 재계산과 검증이 완료되었습니다.",
    projectCode: summary.projectCode,
    periodLabel: `${summary.fiscalYear}년 ${summary.periodNo}월`,
    stateLabel: projectionStateLabel(
      summary.reconciliationStatus,
      summary.freshnessStatus,
    ),
    revenue: formatMoneyNumber(summary.postedRevenue, summary.functionalCurrency),
    directCost: formatMoneyNumber(summary.postedDirectCost, summary.functionalCurrency),
    allocatedCost: formatMoneyNumber(
      summary.postedAllocatedCost,
      summary.functionalCurrency,
    ),
    operatingResult: formatMoneyNumber(
      summary.postedOperatingResult,
      summary.functionalCurrency,
    ),
  };
}

function commonPresentation(
  result: WorkspaceResultProjection,
): CommonBusinessResultPresentation {
  const successful = ["SUCCEEDED", "PARTIAL"].includes(result.status);
  return {
    successful,
    statusLabel: resultStatusLabel(result.status),
    title: businessResultTitle(result.businessSummary ?? null),
    description: "",
    artifactLabel:
      typeof result.artifactCount === "number" && result.artifactCount > 0
        ? `생성된 결과물 ${result.artifactCount}건`
        : null,
    warnings: userFacingWarnings(result.warnings ?? []),
  };
}

function presentVoucher(
  summary: VoucherBusinessSummary,
  common: CommonBusinessResultPresentation,
): VoucherResultPresentation {
  return {
    ...common,
    kind: "voucher",
    title: "전표 등록 결과",
    description: voucherDescription(summary),
    voucherNumber: summary.voucherNumber ?? "발급되지 않음",
    projectCode: summary.projectCode,
    currency: summary.currency,
    approvalLabel: approvalLabel(summary.approvalState),
    lines: summary.accountCodes.map((accountCode, index) => ({
      lineNo: index + 1,
      side: index === 0 ? "차변" : index === 1 ? "대변" : "관련",
      accountCode,
      debit: index === 0 ? formatMoneyNumber(summary.amount, summary.currency) : "-",
      credit: index === 1 ? formatMoneyNumber(summary.amount, summary.currency) : "-",
    })),
    debitTotal: formatMoneyNumber(summary.amount, summary.currency),
    creditTotal: formatMoneyNumber(summary.amount, summary.currency),
  };
}

function presentProjectAllocation(
  summary: ProjectAllocationBusinessSummary,
  common: CommonBusinessResultPresentation,
): ProjectAllocationResultPresentation {
  return {
    ...common,
    kind: "project-allocation",
    title: "프로젝트 배부 결과",
    description: "배부 결과가 프로젝트 손익에 반영되었습니다.",
    headline: `${summary.projectProjections.length}개 프로젝트 반영 완료`,
    projects: summary.projectProjections.map(project => ({
      projectCode: project.projectCode,
      stateLabel: projectionStateLabel(
        project.reconciliationStatus,
        project.freshnessStatus,
      ),
    })),
  };
}

function voucherDescription(summary: VoucherBusinessSummary): string {
  if (summary.outcome === "NOT_COMMITTED") {
    return "전표가 등록되지 않았습니다. 처리 안내를 확인해 주세요.";
  }
  if (summary.outcome === "UNKNOWN_COMMIT_STATE") {
    return "전표 등록 결과를 확인하고 있습니다.";
  }
  return summary.verificationStatus === "VERIFIED"
    ? "전표 등록과 검증이 완료되었습니다."
    : "전표가 등록되었습니다. 검증 상태를 확인해 주세요.";
}

function resultStatusLabel(status: string): string {
  return {
    SUCCEEDED: "완료",
    PARTIAL: "일부 완료",
    FAILED: "처리 실패",
    BLOCKED: "확인 필요",
    CANCELLED: "취소됨",
  }[status] ?? "처리 결과";
}

function businessResultTitle(summary: BusinessSummary | null): string {
  if (summary?.resultType === "FINANCE.VOUCHER_DRAFT") return "전표 등록 결과";
  if (summary?.resultType === "FINANCE.PROJECT_ALLOCATION") return "프로젝트 배부 결과";
  if (summary?.resultType === "FINANCE.PROJECT_PNL") return "Project 손익 결과";
  if (summary?.resultType === "MYBEE.TEMPORAL_READ") {
    return summary.operationId.startsWith("FINANCE.")
      ? "Project 손익 조회 결과"
      : "Project 조회 결과";
  }
  return "요청 처리 결과";
}

function projectionStateLabel(
  reconciliationStatus: string,
  freshnessStatus: string,
): string {
  const reconciliation = reconciliationStatus === "VERIFIED"
    ? "검증 완료"
    : "검증 확인 필요";
  const freshness = freshnessStatus === "CURRENT"
    ? "최신"
    : "갱신 확인 필요";
  return `${reconciliation} · ${freshness}`;
}

function approvalLabel(state: VoucherBusinessSummary["approvalState"]): string {
  return {
    APPROVED: "승인 완료",
    DENIED: "승인 거절",
    NOT_REQUIRED: "승인 불필요",
    UNKNOWN: "확인 중",
  }[state];
}

function userFacingWarnings(warnings: readonly string[]): readonly string[] {
  if (warnings.length === 0) return [];
  const labels = warnings.map(warning => {
    const normalized = warning.toUpperCase();
    if (normalized.includes("APPROVAL")) return "승인 상태를 추가로 확인해 주세요.";
    if (normalized.includes("VERIFY")) return "검증 상태를 추가로 확인해 주세요.";
    if (normalized.includes("PARTIAL")) return "일부 처리 결과를 추가로 확인해 주세요.";
    return "처리 결과에 확인이 필요한 항목이 있습니다.";
  });
  return [...new Set(labels)];
}
