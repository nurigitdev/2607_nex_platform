import { ChartNoAxesCombined, CheckCircle2, ReceiptText, TriangleAlert } from "lucide-react";

import { Card, StatusPill } from "../../design-system/components";
import {
  presentBusinessResult,
  type ProjectAllocationResultPresentation,
  type ProjectPnlResultPresentation,
  type TemporalReadResultPresentation,
  type VoucherResultPresentation,
} from "./businessResultPresentation";
import styles from "./BusinessResultCard.module.css";

export interface VoucherBusinessSummary {
  readonly resultType: "FINANCE.VOUCHER_DRAFT";
  readonly schemaVersion: "ae_business_result_summary.v1";
  readonly outcome: "COMMITTED" | "NOT_COMMITTED" | "UNKNOWN_COMMIT_STATE";
  readonly verificationStatus: string | null;
  readonly approvalState: "APPROVED" | "DENIED" | "NOT_REQUIRED" | "UNKNOWN";
  readonly businessOperationId: string;
  readonly voucherNumber: string | null;
  readonly amount: string;
  readonly currency: string;
  readonly accountCodes: readonly string[];
  readonly projectCode: string;
  readonly businessObjectLink: null;
}

export interface ProjectAllocationProjection {
  readonly projectCode: string;
  readonly projectionId: string;
  readonly projectionVersion: number;
  readonly projectionHash: string;
  readonly reconciliationStatus: string;
  readonly freshnessStatus: string;
  readonly dataClassification: string;
}

export interface ProjectAllocationBusinessSummary {
  readonly resultType: "FINANCE.PROJECT_ALLOCATION";
  readonly schemaVersion: "ae_business_result_summary.v1";
  readonly outcome: "ALLOCATED_AND_VERIFIED";
  readonly journalRef: string;
  readonly sourcePoolRef: string;
  readonly sourcePoolHash: string;
  readonly allocationBatchRef: string;
  readonly allocationReconciliationHash: string;
  readonly pnlRefreshHash: string;
  readonly projectProjections: readonly ProjectAllocationProjection[];
}

export interface ProjectPnlBusinessSummary {
  readonly resultType: "FINANCE.PROJECT_PNL";
  readonly schemaVersion: "ae_business_result_summary.v1";
  readonly outcome: "RECONCILED_AND_VERIFIED";
  readonly projectCode: string;
  readonly fiscalYear: number;
  readonly periodNo: number;
  readonly functionalCurrency: string;
  readonly postedRevenue: string;
  readonly postedDirectCost: string;
  readonly postedAllocatedCost: string;
  readonly postedOperatingResult: string;
  readonly reconciliationStatus: string;
  readonly freshnessStatus: string;
  readonly projectionVersion: number;
  readonly projectionHash: string;
  readonly directSourcePoolCount: number;
}

export interface TemporalReadBusinessSummary {
  readonly resultType: "MYBEE.TEMPORAL_READ";
  readonly schemaVersion: "ae_business_result_summary.v1";
  readonly operationId:
    | "PROJECT.PROJECT.LIST"
    | "PROJECT.PROJECT.GET"
    | "BUSINESS.PROPOSAL.LIST"
    | "BUSINESS.PROPOSAL.GET"
    | "FINANCE.VOUCHER.LIST"
    | "FINANCE.VOUCHER.GET"
    | "FINANCE.PROJECT_PNL.LIST"
    | "FINANCE.PROJECT_PNL.GET";
  readonly outcome: "QUERY_COMPLETED";
  readonly filter: {
    readonly mode: string;
    readonly rangeStart: string | null;
    readonly rangeEnd: string | null;
    readonly statusFilter: readonly string[];
  };
  readonly items: readonly (ProjectTemporalReadItem | ResourceTemporalReadItem)[];
  readonly nextPageAvailable: boolean;
  readonly omissionReasonCodes: readonly string[];
  readonly fresh: boolean;
  readonly decidedAt: string | null;
  readonly sourceResultHash: string;
}

export interface ProjectTemporalReadItem {
    readonly projectCode: string;
    readonly projectName: string;
    readonly status: string | null;
    readonly startDate: string | null;
    readonly endDate: string | null;
    readonly currency: string;
    readonly membershipRole: string | null;
    readonly authorizedAsOf: string | null;
    readonly periodLabel: string | null;
    readonly freshness: string | null;
    readonly reconciliationStatus: string | null;
    readonly postedRevenue: string | null;
    readonly postedDirectCost: string | null;
    readonly postedAllocatedCost: string | null;
    readonly postedOperatingResult: string | null;
}

export interface ResourceTemporalReadItem {
  readonly resourceKind: "BUSINESS_PROPOSAL" | "VOUCHER";
  readonly referenceNo: string;
  readonly revisionNo: number;
  readonly state: string;
  readonly currency: string;
  readonly submittedAt: string;
  readonly decidedAt: string | null;
  readonly title?: string;
  readonly projectCodes?: readonly string[];
  readonly amount?: string;
  readonly content?: string | null;
  readonly attachmentCount?: number | null;
  readonly projectCode?: string;
  readonly recognitionDate?: string;
  readonly totalDebit?: string;
  readonly totalCredit?: string;
  readonly journalNo?: string | null;
  readonly lineCount?: number;
}

export type BusinessSummary =
  | VoucherBusinessSummary
  | ProjectAllocationBusinessSummary
  | ProjectPnlBusinessSummary
  | TemporalReadBusinessSummary;

export interface WorkspaceResultProjection {
  readonly status: string;
  readonly businessSummary?: BusinessSummary | null;
  readonly artifactCount?: number;
  readonly warnings?: readonly string[];
}

export function BusinessResultCard({ result }: { readonly result: WorkspaceResultProjection }) {
  const presentation = presentBusinessResult(result);
  return (
    <Card className={styles.card} aria-labelledby="business-result-title" data-ux-region="primary-result">
      <header className={styles.header}>
        <div className={styles.titleGroup}>
          {presentation.successful ? <CheckCircle2 aria-hidden="true" /> : <TriangleAlert aria-hidden="true" />}
          <div>
            <p className={styles.eyebrow}>업무 처리 결과</p>
            <h2 id="business-result-title">
              {presentation.title}
            </h2>
          </div>
        </div>
        <StatusPill tone={presentation.successful ? "success" : "warning"}>
          {presentation.statusLabel}
        </StatusPill>
      </header>

      <p className={styles.description}>{presentation.description}</p>

      {presentation.kind === "voucher" ? (
        <VoucherSummary presentation={presentation} />
      ) : presentation.kind === "project-allocation" ? (
        <ProjectAllocationSummary presentation={presentation} />
      ) : presentation.kind === "project-pnl" ? (
        <ProjectPnlSummary presentation={presentation} />
      ) : presentation.kind === "temporal-read" ? (
        <TemporalReadSummary presentation={presentation} />
      ) : (
        <p className={styles.genericMessage}>업무 결과 요약이 준비되지 않았습니다.</p>
      )}

      {presentation.artifactLabel ? (
        <p className={styles.supporting}>{presentation.artifactLabel}</p>
      ) : null}
      {presentation.warnings.length > 0 ? (
        <ul className={styles.warnings} aria-label="결과 주의사항">
          {presentation.warnings.map(warning => <li key={warning}>{warning}</li>)}
        </ul>
      ) : null}
    </Card>
  );
}

function TemporalReadSummary({
  presentation,
}: {
  readonly presentation: TemporalReadResultPresentation;
}) {
  return (
    <div className={styles.summary}>
      <div className={styles.allocationIdentity}>
        <ChartNoAxesCombined aria-hidden="true" size={20} />
        <span>조회 조건</span>
        <strong>{presentation.filterLabel}</strong>
      </div>
      {presentation.items.length > 0 ? (
        <ul className={styles.projectList} aria-label="업무 조회 결과">
          {presentation.items.map(item => (
            <li className={styles.projectItem} key={`${item.identity}:${item.periodLabel ?? "resource"}`}>
              <strong>{item.identity} · {item.title}</strong>
              <span>{item.detailLabel}</span>
              {item.amountLabel ? <span>{item.amountLabel}</span> : null}
            </li>
          ))}
        </ul>
      ) : (
        <p className={styles.genericMessage}>조건에 맞는 Project가 없습니다.</p>
      )}
      {presentation.notice ? <p className={styles.supporting}>{presentation.notice}</p> : null}
    </div>
  );
}

function ProjectPnlSummary({
  presentation,
}: {
  readonly presentation: ProjectPnlResultPresentation;
}) {
  return (
    <div className={styles.summary}>
      <div className={styles.allocationIdentity}>
        <ChartNoAxesCombined aria-hidden="true" size={20} />
        <span>Project</span>
        <strong>{presentation.projectCode}</strong>
      </div>
      <dl className={styles.fields}>
        <div><dt>회계기간</dt><dd>{presentation.periodLabel}</dd></div>
        <div><dt>상태</dt><dd>{presentation.stateLabel}</dd></div>
        <div><dt>매출</dt><dd className={styles.money}>{presentation.revenue}</dd></div>
        <div><dt>직접비</dt><dd className={styles.money}>{presentation.directCost}</dd></div>
        <div><dt>배부비</dt><dd className={styles.money}>{presentation.allocatedCost}</dd></div>
        <div><dt>영업손익</dt><dd className={styles.money}>{presentation.operatingResult}</dd></div>
      </dl>
    </div>
  );
}

function ProjectAllocationSummary({
  presentation,
}: {
  readonly presentation: ProjectAllocationResultPresentation;
}) {
  return (
    <div className={styles.summary}>
      <div className={styles.allocationIdentity}>
        <ChartNoAxesCombined aria-hidden="true" size={20} />
        <span>배부 결과</span>
        <strong>{presentation.headline}</strong>
      </div>
      <ul className={styles.projectList} aria-label="프로젝트 배부 반영 상태">
        {presentation.projects.map(project => (
          <li className={styles.projectItem} key={project.projectCode}>
            <strong>{project.projectCode}</strong>
            <span>{project.stateLabel}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function VoucherSummary({
  presentation,
}: {
  readonly presentation: VoucherResultPresentation;
}) {
  return (
    <div className={styles.summary}>
      <div className={styles.voucherIdentity}>
        <ReceiptText aria-hidden="true" size={20} />
        <span>전표번호</span>
        <strong>{presentation.voucherNumber}</strong>
      </div>
      <dl className={styles.fields}>
        <div><dt>Project</dt><dd>{presentation.projectCode}</dd></div>
        <div><dt>통화</dt><dd>{presentation.currency}</dd></div>
        <div><dt>승인</dt><dd>{presentation.approvalLabel}</dd></div>
      </dl>
      <div className={styles.voucherTableWrap}>
        <table className={styles.voucherTable} aria-label="등록된 전표">
          <thead><tr><th scope="col">번호</th><th scope="col">구분</th><th scope="col">계정과목</th><th scope="col">차변</th><th scope="col">대변</th></tr></thead>
          <tbody>{presentation.lines.map(line => <tr key={`${line.lineNo}:${line.accountCode}`}>
            <td>{line.lineNo}</td><td>{line.side}</td><td><strong>{line.accountCode}</strong></td><td>{line.debit}</td><td>{line.credit}</td>
          </tr>)}</tbody>
          <tfoot><tr><th colSpan={3} scope="row">합계</th><td>{presentation.debitTotal}</td><td>{presentation.creditTotal}</td></tr></tfoot>
        </table>
      </div>
    </div>
  );
}
