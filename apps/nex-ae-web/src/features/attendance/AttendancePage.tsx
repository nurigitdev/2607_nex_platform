import { useQuery } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import { useMemo, useState } from "react";

import type {
  AttendanceClientPort,
} from "../../app/api/attendanceClientPort";
import { Button, Input, Select, StatusPill } from "../../design-system/components";
import { DateOnlyInput } from "../../shared/date/DateOnlyInput";
import { AttendancePeriodPanel } from "./AttendancePeriodPanel";
import styles from "./AttendancePage.module.css";

type AttendanceView = "self" | "operations";

export function AttendancePage({
  client,
  view,
  scopes = [],
  sessionKey = "component",
}: {
  readonly client: AttendanceClientPort | null;
  readonly view: AttendanceView;
  readonly scopes?: readonly string[];
  readonly sessionKey?: string;
}) {
  const period = useMemo(currentMonth, []);
  const canCompanyReview = scopes.includes("hr:attendance:review");
  const canTeamReview = scopes.includes("hr:attendance:team:read");
  const canHistory = canCompanyReview || scopes.some(value => ["hr:attendance-period:preview", "hr:attendance-period:close", "hr:attendance-period:reopen"].includes(value));
  const [scopeKind, setScopeKind] = useState<"TEAM" | "COMPANY">(canCompanyReview || !canTeamReview ? "COMPANY" : "TEAM");
  const context = useQuery({ queryKey: ["attendance-context", sessionKey, view, scopeKind],
    queryFn: () => client!.getContext(view === "self" ? "SELF" : scopeKind), enabled: Boolean(client), retry: false });
  const companyId = context.data?.companyId ?? "";
  const [periodStart, setPeriodStart] = useState(period.start);
  const [periodEnd, setPeriodEnd] = useState(period.end);
  const [dateValidity, setDateValidity] = useState({ start: true, end: true });
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState<25 | 50 | 100>(25);
  const [historyPage, setHistoryPage] = useState(1);
  const [employeeRef, setEmployeeRef] = useState("");
  const [previewEpoch, setPreviewEpoch] = useState(0);
  const enabled = Boolean(client && companyId.trim() && !context.isError && dateValidity.start && dateValidity.end);
  const canReview = (scopeKind === "COMPANY" ? canCompanyReview : canTeamReview) && view === "operations";
  const query = { companyId, periodStart, periodEnd, page, pageSize, scopeKind, employeeRef };
  const employees = useQuery({ queryKey: ["attendance-employees", sessionKey, companyId, periodStart, periodEnd, scopeKind],
    queryFn: () => client!.getEmployees({ ...query, employeeRef: undefined }), enabled: enabled && canReview, retry: false });
  const self = useQuery({
    queryKey: ["attendance-self", sessionKey, companyId, periodStart, periodEnd, page, pageSize],
    queryFn: () => client!.getSelf({ companyId: companyId.trim(), periodStart, periodEnd, page, pageSize }),
    enabled: enabled && view === "self",
  });
  const review = useQuery({
    queryKey: ["attendance-review", sessionKey, companyId, periodStart, periodEnd, page, pageSize, scopeKind, employeeRef],
    queryFn: () => client!.getReviewQueue(query),
    enabled: enabled && canReview,
    retry: false,
  });
  const history = useQuery({
    queryKey: ["attendance-close-history", sessionKey, companyId, periodStart, periodEnd, historyPage, pageSize],
    queryFn: () => client!.getCloseHistory({ ...query, page: historyPage }),
    enabled: enabled && view === "operations" && scopeKind === "COMPANY" && canHistory,
    retry: false,
  });
  const active = view === "self" ? self : review;
  const refresh = async () => { const current = await context.refetch(); if (!enabled || current.isError || current.data?.companyId !== companyId) return; await Promise.all(view === "self" ? [self.refetch()] : [...(canReview ? [review.refetch(), employees.refetch()] : []), ...(canHistory && scopeKind === "COMPANY" ? [history.refetch()] : [])]); };

  if (!client) return <section className={styles.page}><h1>{view === "self" ? "내 근태" : "근태 운영"}</h1><p className={styles.notice}>근태 서비스를 사용할 수 없습니다.</p></section>;
  return <section className={styles.page} aria-labelledby="attendance-page-title">
    <header className={styles.header}>
      <div><p>근태</p><h1 id="attendance-page-title">{view === "self" ? "내 근태" : "근태 운영"}</h1></div>
      <Button variant="secondary" leadingIcon={<RefreshCw aria-hidden="true" size={16} />} loading={context.isFetching || active.isFetching} onClick={() => { setPreviewEpoch(value => value + 1); void refresh(); }}>새로고침</Button>
    </header>
    <div className={styles.toolbar}>
      <Input label="법인" value={context.data ? `${context.data.companyCode} · ${context.data.companyName}` : ""} readOnly />
      <DateOnlyInput label="시작일" required value={periodStart} onValidityChange={valid => setDateValidity(value => ({ ...value, start: valid }))} onValueChange={value => { setPeriodStart(value); setPage(1); setHistoryPage(1); setEmployeeRef(""); }} />
      <DateOnlyInput label="종료일" required value={periodEnd} onValidityChange={valid => setDateValidity(value => ({ ...value, end: valid }))} onValueChange={value => { setPeriodEnd(value); setPage(1); setHistoryPage(1); setEmployeeRef(""); }} />
      <Select label="페이지 크기" value={pageSize} onChange={event => { setPageSize(Number(event.target.value) as 25 | 50 | 100); setPage(1); setHistoryPage(1); }}><option value={25}>25건</option><option value={50}>50건</option><option value={100}>100건</option></Select>
      {view === "operations" ? <Select label="조회 범위" value={scopeKind} onChange={event => { setScopeKind(event.target.value as "TEAM" | "COMPANY"); setPage(1); setEmployeeRef(""); }}>
        {canHistory ? <option value="COMPANY">법인</option> : null}{canTeamReview ? <option value="TEAM">소속 조직</option> : null}
      </Select> : null}
      {enabled && canReview && !employees.isError && employees.data ? <Select label="직원" value={employeeRef} onChange={event => { setEmployeeRef(event.target.value); setPage(1); }}><option value="">전체 직원</option>{employees.data.map(item => <option key={item.employeeRef} value={item.employeeRef}>{item.employeeId} · {item.displayName}</option>)}</Select> : null}
    </div>
    {context.isPending ? <p role="status" className={styles.notice}>법인 정보를 확인하고 있습니다.</p> : null}
    {context.isError || active.isError || employees.isError || history.isError ? <p role="alert" className={styles.notice}>현재 권한 또는 근태 정보를 확인하지 못했습니다.</p> : null}
    {view === "self" && enabled && self.data && !self.isError ? <SelfAttendance data={self.data} /> : null}
    {view === "operations" && enabled ? <>
      {scopeKind === "COMPANY" ? <AttendancePeriodPanel key={`${companyId}:${periodStart}:${periodEnd}:${previewEpoch}`} client={client} query={query} scopes={scopes} onChanged={refresh} /> : null}
      <OperationsAttendance review={canReview && !review.isError ? review.data ?? null : null} history={scopeKind === "COMPANY" && canHistory && !history.isError ? history.data ?? null : null} />
      {scopeKind === "COMPANY" && canHistory && history.data ? <Pagination label="월 마감 이력 페이지" page={historyPage} pageSize={pageSize} total={history.data.totalCount} hasPrevious={history.data.hasPrevious} hasNext={history.data.hasNext} onPage={setHistoryPage} /> : null}
    </> : null}
    {active.data && enabled && !active.isError && (view === "self" || canReview) ? <Pagination page={active.data.page} pageSize={active.data.pageSize} total={active.data.totalCount} hasPrevious={active.data.hasPrevious} hasNext={active.data.hasNext} onPage={setPage} /> : null}
  </section>;
}

function SelfAttendance({ data }: { readonly data: Awaited<ReturnType<AttendanceClientPort["getSelf"]>> }) {
  return <>
    <section className={styles.summary} aria-label="휴가 잔여 현황">
      {data.leaveBalances.map(item => <div key={item.leaveClass}><span>{leaveLabel(item.leaveClass)}</span><strong>{minutes(item.usableMinutes)}</strong><small>예약 {minutes(item.reservedMinutes)}</small></div>)}
      {data.leaveBalances.length === 0 ? <p className={styles.notice}>표시할 휴가 잔여 정보가 없습니다.</p> : null}
    </section>
    <section className={styles.section} aria-labelledby="attendance-days-title"><h2 id="attendance-days-title">일별 근태</h2><div className={styles.tableFrame}><table>
      <thead><tr><th>일자</th><th>근무 위치</th><th>근무 결과</th><th>급여 구분</th><th>인정 시간</th><th>검토 상태</th></tr></thead>
      <tbody>{data.items.map(item => <tr key={item.businessDate}><td>{dateLabel(item.businessDate)}</td><td>{presenceLabel(item.presenceClass)}</td><td>{scheduleLabel(item.scheduleClass)}</td><td>{payLabel(item.payClass)}</td><td>{minutes(item.recognizedMinutes)} / {minutes(item.requiredMinutes)}</td><td><StatusPill tone={item.reviewState === "UNRESOLVED" ? "danger" : "success"}>{reviewLabel(item.reviewState)}</StatusPill></td></tr>)}</tbody>
    </table>{data.items.length === 0 ? <p className={styles.notice}>선택한 기간의 근태 정보가 없습니다.</p> : null}</div></section>
  </>;
}

function OperationsAttendance({ review, history }: {
  readonly review: Awaited<ReturnType<AttendanceClientPort["getReviewQueue"]>> | null;
  readonly history: Awaited<ReturnType<AttendanceClientPort["getCloseHistory"]>> | null;
}) {
  return <>
    {review ? <section className={styles.section} aria-labelledby="attendance-review-title"><h2 id="attendance-review-title">검토 필요</h2><div className={styles.tableFrame}><table>
      <thead><tr><th>직원</th><th>일자</th><th>근무 위치</th><th>상태</th><th>진단</th></tr></thead>
      <tbody>{review.items.map(item => <tr key={`${item.employeeRef}-${item.businessDate}`}><td>{item.employeeId} · {item.displayName}</td><td>{dateLabel(item.businessDate)}</td><td>{presenceLabel(item.presenceClass)}</td><td><StatusPill tone="danger">{reviewLabel(item.reviewState)}</StatusPill></td><td>{item.unresolvedCodes.map(codeLabel).join(", ")}</td></tr>)}</tbody>
    </table>{review.items.length === 0 ? <p className={styles.notice}>검토가 필요한 일별 근태가 없습니다.</p> : null}</div></section> : null}
    {history ? <section className={styles.section} aria-labelledby="attendance-close-title"><h2 id="attendance-close-title">월 마감 이력</h2><div className={styles.tableFrame}><table className={styles.historyTable}>
      <thead><tr><th>기간</th><th>Revision</th><th>상태</th><th>직원</th><th>Project 가능 시간</th><th>마감자</th><th>기록 시각</th></tr></thead>
      <tbody>{history.items.map(item => <tr key={item.closeId}><td>{dateLabel(item.periodStart)} - {dateLabel(item.periodEnd)}</td><td>{item.revision}</td><td><StatusPill tone={item.closeState === "CLOSED" ? "success" : "warning"}>{item.closeState === "CLOSED" ? "마감" : "재개방"}</StatusPill></td><td>{item.employeeCount}</td><td>{minutes(item.projectClaimableMinutes)}</td><td>{item.decidedBy}</td><td><time dateTime={item.recordedAt}>{dateTimeLabel(item.recordedAt)}</time></td></tr>)}</tbody>
    </table>{history.items.length === 0 ? <p className={styles.notice}>월 마감 이력이 없습니다.</p> : null}</div></section> : null}
  </>;
}

function Pagination({ page, pageSize, total, hasPrevious, hasNext, onPage, label = "근태 페이지" }: { readonly page: number; readonly pageSize: number; readonly total: number; readonly hasPrevious: boolean; readonly hasNext: boolean; readonly onPage: (page: number) => void; readonly label?: string }) {
  return <nav className={styles.pagination} aria-label={label}><Button variant="secondary" size="sm" disabled={!hasPrevious} onClick={() => onPage(page - 1)}>이전</Button><span>{page}페이지 · {Math.min(pageSize, Math.max(0, total - (page - 1) * pageSize))}건 표시 · 전체 {total}건</span><Button variant="secondary" size="sm" disabled={!hasNext} onClick={() => onPage(page + 1)}>다음</Button></nav>;
}

function currentMonth() { const now = new Date(); const start = new Date(now.getFullYear(), now.getMonth(), 1); const end = new Date(now.getFullYear(), now.getMonth() + 1, 0); return { start: isoDate(start), end: isoDate(end) }; }
function isoDate(value: Date) { return `${value.getFullYear()}-${String(value.getMonth() + 1).padStart(2, "0")}-${String(value.getDate()).padStart(2, "0")}`; }
function dateLabel(value: string) { const date = value.slice(0, 10).split("-"); return date.length === 3 ? date.join("/") : value; }
function dateTimeLabel(value: string) { const date = new Date(value); if (Number.isNaN(date.getTime())) return value; const parts = Object.fromEntries(new Intl.DateTimeFormat("ko-KR", { year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23" }).formatToParts(date).map(part => [part.type, part.value])); return `${parts.year}/${parts.month}/${parts.day} ${parts.hour}:${parts.minute}:${parts.second}`; }
function minutes(value: number) { return `${Math.floor(value / 60)}시간 ${value % 60}분`; }
function presenceLabel(value: string) { return ({ ONSITE: "출근", APPROVED_OFFSITE: "승인 외근", NO_EVIDENCE: "기록 없음", INCOMPLETE_EVIDENCE: "기록 불완전" } as Record<string, string>)[value] ?? value; }
function scheduleLabel(value: string) { return ({ ON_TIME: "정상", LATE_CANDIDATE: "지각 검토", EARLY_LEAVE_CANDIDATE: "조퇴 검토", NOT_APPLICABLE: "해당 없음" } as Record<string, string>)[value] ?? value; }
function payLabel(value: string) { return ({ PAID_WORK: "유급 근무", PAID_LEAVE: "유급 휴가", UNPAID: "무급", UNRESOLVED: "미확정" } as Record<string, string>)[value] ?? value; }
function reviewLabel(value: string) { return ({ AUTOMATIC: "자동 확정", EMPLOYEE_CONFIRMED: "본인 확인", MANAGER_REVIEWED: "관리자 검토", HR_CONFIRMED: "HR 확정", UNRESOLVED: "검토 필요" } as Record<string, string>)[value] ?? value; }
function leaveLabel(value: string) { return ({ ANNUAL_LEAVE: "연차", SUMMER_LEAVE: "여름휴가", CONGRATULATORY_LEAVE: "경조휴가", UNPAID_LEAVE: "무급휴가" } as Record<string, string>)[value] ?? value; }
function codeLabel(value: string) { return ({ ABSENCE_CANDIDATE: "출입 기록 확인 필요", INCOMPLETE_EVIDENCE: "출입 기록 불완전" } as Record<string, string>)[value] ?? value; }
