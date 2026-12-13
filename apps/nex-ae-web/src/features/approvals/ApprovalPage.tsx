import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Paperclip, RefreshCw, UserCheck } from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import type {
  ApprovalClientPort,
  ApprovalGate,
  ApprovalGateDetail,
  ProjectApplicationReviewProjection,
  UserApprovalProjection,
} from "../../app/api/approvalClientPort";
import {
  Button,
  EmptyState,
  StatusPill,
  Stepper,
  Tabs,
} from "../../design-system/components";
import { isApprovalGateExpired } from "../../approvalClient.js";
import { mapApprovalState } from "../../ux/workState";
import { CanonicalVoucherDocument } from "../../shared/accounting/CanonicalVoucherDocument";
import { formatKoreanDateOnly } from "../../shared/date/dateOnlyPolicy";
import { formatMoney } from "../../shared/money/moneyPolicy";
import { ApprovalDecisionPanel } from "./ApprovalDecisionPanel";
import { AccountingAccountCorrectionPanel } from "./AccountingAccountCorrectionPanel";
import { ApprovalEvidence, approvalRiskLabel } from "./ApprovalEvidence";
import styles from "./ApprovalPage.module.css";

const DOMAIN_LABELS = Object.freeze({
  NSL_WRITE: "보호된 업무 실행",
  AGENT_FORMAL: "Agent 공식 작업",
  BUSINESS_FORMAL: "업무 결재",
});

export function ApprovalPage({
  client,
  now = () => new Date(),
}: {
  readonly client: ApprovalClientPort | null;
  readonly now?: () => Date;
}) {
  const queryClient = useQueryClient();
  const [selectedGateId, setSelectedGateId] = useState<string | null>(null);
  const inbox = useQuery({
    queryKey: ["approval-inbox", client?.clientMode],
    queryFn: () => client!.listApprovalGates({ limit: 50 }),
    enabled: client !== null,
  });
  const gates = inbox.data?.gates ?? [];

  useEffect(() => {
    if (gates.length === 0) {
      setSelectedGateId(null);
      return;
    }
    if (!selectedGateId || !gates.some(gate => gate.gate_id === selectedGateId)) {
      setSelectedGateId(gates[0].gate_id);
    }
  }, [gates, selectedGateId]);

  const selectGate = (gateId: string) => {
    setSelectedGateId(gateId);
    void Promise.all([
      queryClient.invalidateQueries({
        queryKey: ["approval-detail", client?.clientMode, gateId],
        exact: true,
      }),
      queryClient.invalidateQueries({
        queryKey: ["approval-projection", client?.clientMode, gateId],
        exact: true,
      }),
    ]);
  };

  return (
    <section className={styles.page} aria-labelledby="approval-page-title">
      <header className={styles.pageHeader}>
        <div>
          <p className={styles.eyebrow}>검토 업무</p>
          <h1 id="approval-page-title">승인함</h1>
        </div>
        <Button
          variant="secondary"
          size="sm"
          leadingIcon={<RefreshCw aria-hidden="true" size={16} />}
          onClick={() => void inbox.refetch()}
          disabled={client === null || inbox.isFetching}
        >
          새로고침
        </Button>
      </header>

      {client === null ? (
        <div role="alert" className={styles.alert}>승인 서비스를 연결할 수 없습니다.</div>
      ) : inbox.isPending ? (
        <div role="status" className={styles.statePanel}>승인 요청을 불러오는 중입니다.</div>
      ) : inbox.isError ? (
        <div role="alert" className={styles.statePanel}>
          <strong>승인 요청을 불러오지 못했습니다.</strong>
          <Button variant="secondary" size="sm" onClick={() => void inbox.refetch()}>
            다시 시도
          </Button>
        </div>
      ) : (
        <Tabs
          label="승인함 구분"
          defaultValue="pending"
          items={[
            {
              id: "pending",
              label: "대기",
              count: gates.length,
              content: gates.length > 0 ? (
                <ApprovalWorkspace
                  client={client}
                  gates={gates}
                  selectedGateId={selectedGateId}
                  onSelect={selectGate}
                  onDecisionComplete={() => inbox.refetch().then(() => undefined)}
                  now={now}
                />
              ) : (
                <EmptyState
                  title="대기 중인 승인 요청이 없습니다"
                  description="새 승인 요청이 접수되면 이곳에 표시됩니다."
                />
              ),
            },
            {
              id: "completed",
              label: "완료",
              disabled: true,
              content: null,
            },
            {
              id: "rejected",
              label: "반려",
              disabled: true,
              content: null,
            },
          ]}
        />
      )}
      <p className={styles.availabilityNote}>완료·반려 이력은 현재 조회 계약에서 제공되지 않습니다.</p>
    </section>
  );
}

function ApprovalWorkspace({
  client,
  gates,
  selectedGateId,
  onSelect,
  onDecisionComplete,
  now,
}: {
  readonly client: ApprovalClientPort;
  readonly gates: readonly ApprovalGate[];
  readonly selectedGateId: string | null;
  readonly onSelect: (gateId: string) => void;
  readonly onDecisionComplete: () => Promise<void>;
  readonly now: () => Date;
}) {
  return (
    <div className={styles.workspace}>
      <ApprovalList
        gates={gates}
        selectedGateId={selectedGateId}
        onSelect={onSelect}
        now={now}
      />
      {selectedGateId ? (
        <ApprovalDetail
          client={client}
          gateId={selectedGateId}
          now={now}
          onDecisionComplete={onDecisionComplete}
        />
      ) : null}
    </div>
  );
}

function ApprovalList({
  gates,
  selectedGateId,
  onSelect,
  now,
}: {
  readonly gates: readonly ApprovalGate[];
  readonly selectedGateId: string | null;
  readonly onSelect: (gateId: string) => void;
  readonly now: () => Date;
}) {
  return (
    <div className={styles.listPane} aria-label="대기 중인 승인 요청">
      <div className={styles.listHeading}>
        <h2>검토 대기</h2>
        <span>{gates.length}건</span>
      </div>
      <ul className={styles.approvalList}>
        {gates.map(gate => {
          const state = approvalStateForGate(gate, now());
          return (
            <li key={gate.gate_id}>
              <button
                type="button"
                className={styles.listItem}
                aria-pressed={gate.gate_id === selectedGateId}
                onClick={() => onSelect(gate.gate_id)}
              >
                <span className={styles.listItemTopline}>
                  <span>{DOMAIN_LABELS[gate.approval_domain]}</span>
                  <StatusPill tone={state.tone}>{state.label}</StatusPill>
                </span>
                <strong>{userFacingGateTitle(gate)}</strong>
                <span className={styles.requestedAt}>
                  상신 {gate.created_at ? formatDateTime(gate.created_at) : "시간 정보 없음"}
                </span>
                <span className={styles.summary}>{userFacingSummary(gate.summary, gate.approval_domain)}</span>
                {gate.attachment_manifest ? <span className={styles.itemMeta}>
                  <Paperclip aria-hidden="true" size={14} /> 첨부 {gate.attachment_manifest.attachment_count}개
                </span> : null}
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function ApprovalDetail({
  client,
  gateId,
  now,
  onDecisionComplete,
}: {
  readonly client: ApprovalClientPort;
  readonly gateId: string;
  readonly now: () => Date;
  readonly onDecisionComplete: () => Promise<void>;
}) {
  const detail = useQuery({
    queryKey: ["approval-detail", client.clientMode, gateId],
    queryFn: () => client.getApprovalGate(gateId),
  });
  const projection = useQuery({
    queryKey: ["approval-projection", client.clientMode, gateId],
    queryFn: () => client.getApprovalProjection(gateId),
    refetchInterval: query => {
      const document = query.state.data?.accounting_document;
      return document && document.status !== "AVAILABLE" ? 1_000 : false;
    },
  });

  if (detail.isPending || projection.isPending) {
    return <div className={styles.detailPane} role="status">승인 상세를 불러오는 중입니다.</div>;
  }
  if (detail.isError || projection.isError) {
    return (
      <div className={styles.detailPane} role="alert">
        <strong>승인 상세를 불러오지 못했습니다.</strong>
        <Button
          variant="secondary"
          size="sm"
          onClick={() => void Promise.all([detail.refetch(), projection.refetch()])}
        >
          다시 시도
        </Button>
      </div>
    );
  }

  return (
    <ApprovalDetailContent
      client={client}
      detail={detail.data}
      projection={projection.data}
      now={now}
      onDecisionComplete={onDecisionComplete}
    />
  );
}

function userFacingGateTitle(gate: ApprovalGate): string {
  const title = gate.title.trim();
  if (!/Approve|DOCUMENT_SIGNOFF|ACCOUNTING_POSTING|POST_JOURNAL|^\s*\{/.test(title)) {
    return title;
  }
  if (gate.approval_domain === "NSL_WRITE") return "보호된 업무 실행 승인";
  if (gate.approval_domain === "BUSINESS_FORMAL") return "업무 결재";
  return "Agent 공식 작업 승인";
}

function ApprovalDetailContent({
  client,
  detail,
  projection,
  now,
  onDecisionComplete,
}: {
  readonly client: ApprovalClientPort;
  readonly detail: ApprovalGateDetail;
  readonly projection: UserApprovalProjection;
  readonly now: () => Date;
  readonly onDecisionComplete: () => Promise<void>;
}) {
  const queryClient = useQueryClient();
  const [accountCorrectionCompleted, setAccountCorrectionCompleted] = useState(false);
  const gate = detail.gate;
  const state = approvalStateForGate(gate, now());
  const project =
    projection.project.display_name ?? projection.project.project_id ?? "정보 미제공";
  const requester = projection.requester.display_name ?? "정보 미제공";
  const amount = projection.amount.value
    ? formatMoney(projection.amount.value, projection.amount.currency ?? "")
    : "정보 미제공";
  const accountingReview = projection.approval_domain === "NSL_WRITE"
    || projection.title === "전표 회계 승인"
    || projection.accounting_document?.status === "AVAILABLE";
  const rolePool = gate.assignment.routing_mode === "AUTHORITY_ROLE_POOL";
  const referenceOnly = gate.participation_type === "REFERENCE";
  const claimed = gate.assignment.claim_state === "CLAIMED";
  const decisionActionable = !referenceOnly && state.outcome === "pending" && (!rolePool || claimed);
  const claimMutation = useMutation({
    mutationFn: () => client.claimApprovalGate(gate.gate_id, crypto.randomUUID()),
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({
          queryKey: ["approval-detail", client.clientMode, gate.gate_id],
          exact: true,
        }),
        queryClient.invalidateQueries({
          queryKey: ["approval-inbox", client.clientMode],
          exact: true,
        }),
      ]);
    },
  });

  return (
    <article className={styles.detailPane} aria-labelledby="approval-detail-title">
      <header className={styles.detailHeader}>
        <div>
          <p>{DOMAIN_LABELS[projection.approval_domain]}</p>
          <h2 id="approval-detail-title">{projection.title}</h2>
        </div>
        <StatusPill tone={state.tone}>{state.label}</StatusPill>
      </header>
      {!accountingReview ? (
        <p className={styles.businessSummary}>
          {userFacingSummary(projection.summary, projection.approval_domain)}
        </p>
      ) : null}

      <dl className={styles.facts}>
        <div><dt>요청자</dt><dd>{requester}</dd></div>
        <div><dt>Project</dt><dd>{project}</dd></div>
        <div><dt>금액</dt><dd>{amount}</dd></div>
        <div><dt>요청 시각</dt><dd>{formatDateTime(projection.requested_at.value)}</dd></div>
        <div><dt>업무일</dt><dd>{formatBusinessDate(projection.business_date.value)}</dd></div>
        <div><dt>위험도</dt><dd>{approvalRiskLabel(projection.risk)}</dd></div>
      </dl>

      {accountingReview && projection.accounting_document ? (
        <CanonicalVoucherDocument document={projection.accounting_document} />
      ) : null}
      {projection.project_application ? (
        <ProjectApplicationReview document={projection.project_application} />
      ) : null}
      {gate.formal_approval ? <FormalProgress progress={gate.formal_approval} /> : null}
      <ApprovalEvidence
        risk={projection.risk}
        manifest={gate.attachment_manifest}
        resolveResourceRoute={client.resolveResourceRoute}
      />
      {referenceOnly ? (
        <section className={styles.referencePanel} aria-label="참조 알림 상태">
          <div><h3>참조 알림</h3><p>이 요청은 검토 참고용입니다. 승인·반려 또는 진행 차단 권한이 없습니다.</p></div>
          <StatusPill tone="neutral">전달됨</StatusPill>
        </section>
      ) : null}
      {rolePool && !referenceOnly ? (
        <section className={styles.decisionPanel} aria-label="회계 승인 담당 배정">
          <div>
            <h3>회계 승인 담당</h3>
            <p>
              {claimed
                ? "이 요청은 현재 계정에 배정되었습니다. 승인 또는 반려를 결정해 주세요."
                : "먼저 담당하기를 선택한 회계 승인자에게 요청이 원자적으로 배정됩니다."}
            </p>
          </div>
          {!claimed ? (
            <Button
              leadingIcon={<UserCheck aria-hidden="true" size={17} />}
              loading={claimMutation.isPending}
              disabled={claimMutation.isPending}
              onClick={() => claimMutation.mutate()}
            >
              담당하기
            </Button>
          ) : null}
          {claimMutation.isError ? (
            <div role="alert" className={styles.decisionError}>
              다른 회계 승인자가 먼저 담당했거나 현재 권한을 확인할 수 없습니다.
            </div>
          ) : null}
        </section>
      ) : null}
      {!referenceOnly && accountingReview && projection.accounting_document ? (
        <AccountingAccountCorrectionPanel
          client={client}
          gateId={gate.gate_id}
          document={projection.accounting_document}
          actionable={decisionActionable}
          onCorrected={() => setAccountCorrectionCompleted(true)}
          onNext={onDecisionComplete}
        />
      ) : null}
      {!referenceOnly && !accountCorrectionCompleted ? (
        <ApprovalDecisionPanel
          client={client}
          gateId={gate.gate_id}
          actionable={decisionActionable}
          onNext={onDecisionComplete}
        />
      ) : null}

      <details className={styles.technicalDetails}>
        <summary>기술 상세</summary>
        <dl>
          <div><dt>제공자</dt><dd>{projection.approval_provider_type ?? "없음"}</dd></div>
          <div><dt>대상 참조</dt><dd>{projection.approval_target_ref ?? "없음"}</dd></div>
          <div><dt>업무 작업 ID</dt><dd>{projection.business_operation_id ?? "없음"}</dd></div>
          <div><dt>기술 ID</dt><dd>{projection.gate_id}</dd></div>
        </dl>
      </details>
    </article>
  );
}

function ProjectApplicationReview({
  document,
}: {
  readonly document: NonNullable<UserApprovalProjection["project_application"]>;
}) {
  return (
    <section className={styles.section} aria-labelledby="project-application-review-title">
      <div className={styles.sectionHeading}>
        <h3 id="project-application-review-title">Project 신청 내용</h3>
        <span>Revision {document.application_revision}</span>
      </div>
      <dl className={styles.projectApplicationFacts}>
        <div><dt>Project</dt><dd>{document.name}</dd></div>
        <div><dt>신청코드</dt><dd>{document.project_request_code}</dd></div>
        <div><dt>Project Owner</dt><dd>{document.project_owner_subject_id}</dd></div>
        <div><dt>Project Manager</dt><dd>{document.project_manager_subject_id}</dd></div>
        <div><dt>기간</dt><dd>{formatProjectDateRange(document.start_date, document.end_date)}</dd></div>
        <div><dt>통화</dt><dd>{document.currency}</dd></div>
      </dl>
      <div className={styles.projectApplicationOverview}>
        <h4>Project 개요</h4>
        <p>{document.overview || "개요가 입력되지 않았습니다."}</p>
      </div>
      {document.budget_intent ? <ProjectBudgetReview budget={document.budget_intent} /> : null}
      <div className={styles.projectApplicationMembers}>
        <h4>초기 멤버</h4>
        <ul>
          {document.initial_members.map(member => (
            <li key={`${member.subject_id}:${member.member_role}`}>
              <span>{member.subject_id}</span><small>{member.member_role}</small>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}

function ProjectBudgetReview({
  budget,
}: {
  readonly budget: NonNullable<ProjectApplicationReviewProjection["budget_intent"]>;
}) {
  return (
    <div className={styles.projectApplicationBudget}>
      <div className={styles.sectionHeading}>
        <h4>초기 예산 계획</h4>
        <span>{budget.mode === "ROUGH" ? "개략 총액" : "계정과목별 상세"}</span>
      </div>
      <p>{budget.rationale}</p>
      {budget.rough ? (
        <strong>{formatMoney(budget.rough.total_amount, budget.rough.currency)}</strong>
      ) : (
        <div className={styles.projectBudgetTableFrame}>
          <table className={styles.projectBudgetTable}>
            <thead><tr><th>계정과목</th><th>산정 근거</th><th>금액</th></tr></thead>
            <tbody>{budget.account_lines.map(line => (
              <tr key={`${line.line_no}:${line.account_code}`}>
                <td>{line.account_code}</td>
                <td>{line.rationale}</td>
                <td>{formatMoney(line.amount, line.currency)}</td>
              </tr>
            ))}</tbody>
            <tfoot><tr><th colSpan={2}>합계</th><td>{formatMoney(budget.account_lines.reduce((sum, line) => sum + Number(line.amount), 0).toFixed(4), budget.account_lines[0].currency)}</td></tr></tfoot>
          </table>
        </div>
      )}
      <small>{formatProjectDateRange(budget.effective_from, budget.effective_until)}</small>
    </div>
  );
}

function formatProjectDateRange(startDate: string | null, endDate: string | null) {
  const display = (value: string | null) => value ? value.replaceAll("-", "/") : "미정";
  return `${display(startDate)} - ${display(endDate)}`;
}

function FormalProgress({ progress }: { readonly progress: NonNullable<ApprovalGate["formal_approval"]> }) {
  const items = Array.from({ length: progress.stage_count }, (_, index) => {
    const stage = index + 1;
    const state =
      stage < progress.current_stage
        ? "complete"
        : stage === progress.current_stage
          ? "current"
          : "pending";
    const stateLabel =
      state === "complete" ? "완료" : state === "current" ? "현재 결재" : "대기";
    return {
      id: `stage-${stage}`,
      label: `${stage}단계 ${stateLabel}`,
      state,
    } as const;
  });
  return (
    <section className={styles.section} aria-labelledby="formal-progress-title">
      <div className={styles.sectionHeading}>
        <h3 id="formal-progress-title">결재 진행</h3>
        <span>요청 역할: {progress.requested_role}</span>
      </div>
      <Stepper items={items} label="업무 결재 진행 단계" />
    </section>
  );
}

function approvalStateForGate(gate: ApprovalGate, now: Date) {
  return mapApprovalState(isApprovalGateExpired(gate, now) ? "EXPIRED" : gate.state);
}

function formatDateTime(value: string) {
  const date = new Date(value);
  if (Number.isNaN(date.valueOf())) return "정보 미제공";
  const parts = Object.fromEntries(new Intl.DateTimeFormat("en-GB", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
    timeZone: "Asia/Seoul",
  }).formatToParts(date).map(part => [part.type, part.value]));
  return `${parts.year}/${parts.month}/${parts.day} ${parts.hour}:${parts.minute}`;
}

function formatBusinessDate(value: string | null | undefined) {
  return formatKoreanDateOnly(value) || "정보 미제공";
}

function userFacingSummary(value: string, domain: ApprovalGate["approval_domain"]) {
  const normalized = value.trim();
  if (normalized.startsWith("{") || normalized.startsWith("[")) {
    const projectApplication = projectApplicationInboxSummary(normalized);
    if (projectApplication) return projectApplication;
    return {
      NSL_WRITE: "보호된 업무 실행 요청입니다.",
      AGENT_FORMAL: "Agent 공식 작업 요청입니다.",
      BUSINESS_FORMAL: "업무 결재 요청입니다.",
    }[domain];
  }
  const maximum = domain === "BUSINESS_FORMAL" ? 16_002 : 500;
  return normalized.length <= maximum ? normalized : "승인 요청의 상세 내용을 확인해 주세요.";
}

function projectApplicationInboxSummary(value: string): string | null {
  try {
    const item = JSON.parse(value) as unknown;
    if (!item || typeof item !== "object" || Array.isArray(item)) return null;
    const fields = item as Record<string, unknown>;
    if (fields.purpose !== "PROJECT_APPLICATION") return null;
    const name = boundedDisplayText(fields.name, 200);
    const requestCode = boundedDisplayText(fields.project_request_code, 32);
    if (!name || !requestCode || !/^[A-Z0-9]{4}R[0-9]{6}$/.test(requestCode)) return null;
    return `${name} · 신청코드 ${requestCode}`;
  } catch {
    return null;
  }
}

function boundedDisplayText(value: unknown, maximum: number): string | null {
  if (typeof value !== "string") return null;
  const normalized = value.trim();
  return normalized && normalized.length <= maximum && !/[\u0000-\u001f\u007f]/.test(normalized)
    ? normalized
    : null;
}
