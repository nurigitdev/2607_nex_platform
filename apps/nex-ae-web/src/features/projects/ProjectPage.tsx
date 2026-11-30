import { useQuery } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import { useMemo, useState } from "react";

import type {
  OwnerProject,
  ProjectClientPort,
  ProjectStatus,
} from "../../app/api/projectClientPort";
import { Button, EmptyState, Input, StatusPill } from "../../design-system/components";
import styles from "./ProjectPage.module.css";

export function ProjectPage({ client }: { readonly client: ProjectClientPort | null }) {
  const [search, setSearch] = useState("");
  const [selectedCode, setSelectedCode] = useState<string | null>(null);
  const [businessNumber, setBusinessNumber] = useState("");
  const projects = useQuery({
    queryKey: ["owner-projects", client?.clientMode],
    queryFn: () => client!.listMine(),
    enabled: client !== null,
  });
  const filtered = useMemo(() => {
    const term = search.trim().toLocaleLowerCase("ko-KR");
    return (projects.data ?? []).filter(project => !term
      || `${project.projectCode} ${project.name}`.toLocaleLowerCase("ko-KR").includes(term));
  }, [projects.data, search]);
  const expense = useQuery({
    queryKey: ["project-expense-lineage", selectedCode, businessNumber.trim().toUpperCase()],
    queryFn: () => client!.getExpenseLineage(selectedCode!, businessNumber),
    enabled: client !== null && selectedCode !== null,
  });

  return (
    <section className={styles.page} aria-labelledby="projects-title">
      <header className={styles.header}>
        <div><p>Project</p><h1 id="projects-title">내 Project</h1></div>
        <Button
          variant="secondary"
          size="sm"
          leadingIcon={<RefreshCw aria-hidden="true" size={16} />}
          disabled={!client || projects.isFetching}
          onClick={() => void projects.refetch()}
        >새로고침</Button>
      </header>
      {!client || projects.isError ? (
        <div className={styles.notice} role="alert">Project 목록을 불러오지 못했습니다.</div>
      ) : null}
      {client && projects.isPending ? <div className={styles.notice} role="status">Project 목록을 확인하고 있습니다.</div> : null}
      {client && !projects.isPending && !projects.isError ? (
        <>
          <div className={styles.toolbar}>
            <Input
              label="Project 검색"
              placeholder="Project Code 또는 이름"
              value={search}
              onChange={event => setSearch(event.target.value)}
            />
            <span aria-live="polite">{filtered.length}건</span>
          </div>
          {filtered.length ? <ProjectTable projects={filtered} onSelect={code => {
            setBusinessNumber("");
            setSelectedCode(code);
          }} /> : (
            <EmptyState
              title={search ? "검색 결과가 없습니다" : "참여 중인 Project가 없습니다"}
              description={search ? "Project Code나 이름을 다시 확인해 주세요." : "ACTIVE 멤버십이 부여된 Project가 여기에 표시됩니다."}
            />
          )}
          {selectedCode ? <ExpenseProjection
            businessNumber={businessNumber}
            onBusinessNumberChange={setBusinessNumber}
            onRefresh={() => void expense.refetch()}
            pending={expense.isPending || expense.isFetching}
            error={expense.isError}
            value={expense.data}
          /> : null}
        </>
      ) : null}
    </section>
  );
}

function ProjectTable({ projects, onSelect }: {
  readonly projects: readonly OwnerProject[];
  readonly onSelect: (projectCode: string) => void;
}) {
  return <div className={styles.tableFrame}><table className={styles.table}>
    <thead><tr><th>Project Code</th><th>Project</th><th>상태</th><th>목적</th><th>역할</th><th>기간</th><th>통화</th><th>비용</th></tr></thead>
    <tbody>{projects.map(project => <tr key={project.projectId}>
      <td><strong>{project.projectCode}</strong></td>
      <td>{project.name}</td>
      <td><StatusPill tone={statusTone(project.status)}>{statusLabel(project.status)}</StatusPill></td>
      <td>{purposeLabel(project.purposeType)}</td>
      <td>{roleLabel(project.membershipRole)}</td>
      <td>{dateRange(project)}</td>
      <td>{project.currency}</td>
      <td><Button size="sm" variant="secondary" onClick={() => onSelect(project.projectCode)}>현황</Button></td>
    </tr>)}</tbody>
  </table></div>;
}

function ExpenseProjection({ businessNumber, onBusinessNumberChange, onRefresh, pending, error, value }: {
  readonly businessNumber: string;
  readonly onBusinessNumberChange: (value: string) => void;
  readonly onRefresh: () => void;
  readonly pending: boolean;
  readonly error: boolean;
  readonly value: Awaited<ReturnType<ProjectClientPort["getExpenseLineage"]>> | undefined;
}) {
  return <section className={styles.expense} aria-labelledby="project-expense-title">
    <header className={styles.expenseHeader}>
      <div><p>Project 비용 Lineage</p><h2 id="project-expense-title">{value?.projectCode ?? "조회 중"} {value?.projectName ?? ""}</h2></div>
      <Button size="sm" variant="secondary" disabled={pending} onClick={onRefresh}>조회</Button>
    </header>
    <div className={styles.expenseSearch}>
      <Input label="업무번호 검색" placeholder="품의·집행·전표·회계전표 번호" value={businessNumber} onChange={event => onBusinessNumberChange(event.target.value)} />
      <span>{periodLabel(value?.period)}</span>
    </div>
    {pending ? <div className={styles.notice} role="status">Project 비용 현황을 확인하고 있습니다.</div> : null}
    {error ? <div className={styles.notice} role="alert">Project 비용 현황을 불러오지 못했습니다.</div> : null}
    {value && !pending ? <>
      <div className={styles.amountGrid}>{value.operationalAmounts.map(item => <div key={text(item.currency)} className={styles.amountGroup}>
        <strong>{text(item.currency)}</strong>
        <span>승인 {money(item.approved_amount, item.currency)}</span>
        <span>사용 가능 {money(item.available_approval_amount, item.currency)}</span>
        <span>집행·미전기 {money(item.executed_unposted_amount, item.currency)}</span>
      </div>)}
      {value.accountingActuals ? <div className={styles.amountGroup}>
        <strong>{text(value.accountingActuals.currency)} 회계실적</strong>
        <span>직접 전기 {money(value.accountingActuals.posted_direct_amount, value.accountingActuals.currency)}</span>
        <span>배부 {money(value.accountingActuals.allocated_amount, value.accountingActuals.currency)}</span>
        <span>미배부 {money(value.accountingActuals.unallocated_amount, value.accountingActuals.currency)}</span>
      </div> : null}</div>
      <div className={styles.tableFrame}><table className={styles.lineageTable}>
        <thead><tr><th>품의번호</th><th>집행번호</th><th>전표번호</th><th>회계전표번호</th><th>상태</th><th>금액</th></tr></thead>
        <tbody>{value.lineage.map((item, index) => <tr key={`${text(item.spend_execution_no)}-${index}`}>
          <td>{text(item.proposal_no)}</td><td>{text(item.spend_execution_no)}</td><td>{text(item.voucher_no)}</td><td>{text(item.journal_no)}</td><td>{text(item.state)}</td><td>{money(item.amount, item.currency)}</td>
        </tr>)}</tbody>
      </table>{value.lineage.length === 0 ? <p className={styles.emptyLineage}>조회된 업무번호 Lineage가 없습니다.</p> : null}</div>
    </> : null}
  </section>;
}

function text(value: unknown) {
  return typeof value === "string" && value ? value : "-";
}

function money(value: unknown, currency: unknown) {
  const amount = typeof value === "string" ? Number(value) : Number.NaN;
  const code = typeof currency === "string" ? currency : "KRW";
  if (!Number.isFinite(amount)) return "-";
  return new Intl.NumberFormat("ko-KR", {
    style: "currency",
    currency: code,
    minimumFractionDigits: code === "KRW" || code === "JPY" || code === "VND" ? 0 : 2,
  }).format(amount);
}

function periodLabel(value: Readonly<Record<string, unknown>> | null | undefined) {
  if (!value) return "회계기간 projection 없음";
  return `${text(value.fiscal_year)}년 ${text(value.period_no)}기`;
}

function statusLabel(value: ProjectStatus) {
  return ({ ACTIVE: "진행", INACTIVE: "비활성", CLOSING: "종료 중", CLOSED: "종료" } as const)[value];
}

function statusTone(value: ProjectStatus): "success" | "warning" | "neutral" {
  if (value === "ACTIVE") return "success";
  if (value === "CLOSING") return "warning";
  return "neutral";
}

function purposeLabel(value: OwnerProject["purposeType"]) {
  return value ? ({ D: "개발", M: "제조", S: "영업", O: "운영", I: "투자", G: "경영" } as const)[value] : "-";
}

function roleLabel(value: OwnerProject["membershipRole"]) {
  return ({ OWNER: "Owner", MANAGER: "PM", MEMBER: "Member", VIEWER: "Viewer" } as const)[value];
}

function dateRange(project: OwnerProject) {
  if (!project.startDate && !project.endDate) return "-";
  return `${project.startDate ?? "-"} – ${project.endDate ?? "진행 중"}`;
}
