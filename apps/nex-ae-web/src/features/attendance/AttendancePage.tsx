import { useQuery } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import { useMemo, useState } from "react";

import type {
  AttendanceClientPort,
} from "../../app/api/attendanceClientPort";
import { Button, Input, Select, StatusPill } from "../../design-system/components";
import styles from "./AttendancePage.module.css";

type AttendanceView = "self" | "operations";

export function AttendancePage({
  client,
  view,
}: {
  readonly client: AttendanceClientPort | null;
  readonly view: AttendanceView;
}) {
  const period = useMemo(currentMonth, []);
  const [companyId, setCompanyId] = useState("");
  const [periodStart, setPeriodStart] = useState(period.start);
  const [periodEnd, setPeriodEnd] = useState(period.end);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState<25 | 50 | 100>(25);
  const enabled = Boolean(client && companyId.trim());
  const self = useQuery({
    queryKey: ["attendance-self", companyId, periodStart, periodEnd, page, pageSize],
    queryFn: () => client!.getSelf({ companyId: companyId.trim(), periodStart, periodEnd, page, pageSize }),
    enabled: enabled && view === "self",
  });
  const review = useQuery({
    queryKey: ["attendance-review", companyId, periodStart, periodEnd, page, pageSize],
    queryFn: () => client!.getReviewQueue({ companyId: companyId.trim(), periodStart, periodEnd, page, pageSize }),
    enabled: enabled && view === "operations",
  });
  const history = useQuery({
    queryKey: ["attendance-close-history", companyId, page, pageSize],
    queryFn: () => client!.getCloseHistory(companyId.trim(), page, pageSize),
    enabled: enabled && view === "operations",
  });
  const active = view === "self" ? self : review;

  if (!client) return <section className={styles.page}><h1>{view === "self" ? "내 근태" : "근태 운영"}</h1><p className={styles.notice}>근태 서비스를 사용할 수 없습니다.</p></section>;
  return <section className={styles.page} aria-labelledby="attendance-page-title">
    <header className={styles.header}>
      <div><p>근태</p><h1 id="attendance-page-title">{view === "self" ? "내 근태" : "근태 운영"}</h1></div>
      <Button variant="secondary" leadingIcon={<RefreshCw aria-hidden="true" size={16} />} loading={active.isFetching} onClick={() => void Promise.all([active.refetch(), ...(view === "operations" ? [history.refetch()] : [])])}>새로고침</Button>
    </header>
    <div className={styles.toolbar}>
      <Input label="법인 Code" value={companyId} onChange={event => { setCompanyId(event.target.value); setPage(1); }} />
      <Input label="시작일" type="date" value={periodStart} onChange={event => { setPeriodStart(event.target.value); setPage(1); }} />
      <Input label="종료일" type="date" value={periodEnd} onChange={event => { setPeriodEnd(event.target.value); setPage(1); }} />
      <Select label="페이지 크기" value={pageSize} onChange={event => { setPageSize(Number(event.target.value) as 25 | 50 | 100); setPage(1); }}><option value={25}>25건</option><option value={50}>50건</option><option value={100}>100건</option></Select>
    </div>
    {!companyId.trim() ? <p className={styles.notice}>조회할 법인 Code를 선택해 주세요.</p> : null}
    {active.isError ? <p role="alert" className={styles.notice}>근태 정보를 불러오지 못했습니다.</p> : null}
    {view === "self" && self.data ? <SelfAttendance data={self.data} /> : null}
    {view === "operations" && review.data ? <OperationsAttendance review={review.data} history={history.data ?? null} /> : null}
    {active.data ? <Pagination page={active.data.page} pageSize={active.data.pageSize} total={active.data.totalCount} hasPrevious={active.data.hasPrevious} hasNext={active.data.hasNext} onPage={setPage} /> : null}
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
  readonly review: Awaited<ReturnType<AttendanceClientPort["getReviewQueue"]>>;
  readonly history: Awaited<ReturnType<AttendanceClientPort["getCloseHistory"]>> | null;
}) {
  return <>
    <section className={styles.section} aria-labelledby="attendance-review-title"><h2 id="attendance-review-title">검토 필요</h2><div className={styles.tableFrame}><table>
      <thead><tr><th>직원</th><th>일자</th><th>근무 위치</th><th>상태</th><th>진단</th></tr></thead>
      <tbody>{review.items.map(item => <tr key={`${item.employeeRef}-${item.businessDate}`}><td>{item.employeeRef}</td><td>{dateLabel(item.businessDate)}</td><td>{presenceLabel(item.presenceClass)}</td><td><StatusPill tone="danger">{reviewLabel(item.reviewState)}</StatusPill></td><td>{item.unresolvedCodes.map(codeLabel).join(", ")}</td></tr>)}</tbody>
    </table>{review.items.length === 0 ? <p className={styles.notice}>검토가 필요한 일별 근태가 없습니다.</p> : null}</div></section>
    <section className={styles.section} aria-labelledby="attendance-close-title"><h2 id="attendance-close-title">월 마감 이력</h2><div className={styles.tableFrame}><table>
      <thead><tr><th>기간</th><th>Revision</th><th>상태</th><th>직원</th><th>Project 가능 시간</th><th>마감자</th><th>기록 시각</th></tr></thead>
      <tbody>{(history?.items ?? []).map(item => <tr key={item.closeId}><td>{dateLabel(item.periodStart)} - {dateLabel(item.periodEnd)}</td><td>{item.revision}</td><td><StatusPill tone={item.closeState === "CLOSED" ? "success" : "warning"}>{item.closeState}</StatusPill></td><td>{item.employeeCount}</td><td>{minutes(item.projectClaimableMinutes)}</td><td>{item.decidedBy}</td><td>{dateTimeLabel(item.recordedAt)}</td></tr>)}</tbody>
    </table>{(history?.items.length ?? 0) === 0 ? <p className={styles.notice}>월 마감 이력이 없습니다.</p> : null}</div></section>
  </>;
}

function Pagination({ page, pageSize, total, hasPrevious, hasNext, onPage }: { readonly page: number; readonly pageSize: number; readonly total: number; readonly hasPrevious: boolean; readonly hasNext: boolean; readonly onPage: (page: number) => void }) {
  return <nav className={styles.pagination} aria-label="근태 페이지"><Button variant="secondary" size="sm" disabled={!hasPrevious} onClick={() => onPage(page - 1)}>이전</Button><span>{page}페이지 · {Math.min(pageSize, Math.max(0, total - (page - 1) * pageSize))}건 표시 · 전체 {total}건</span><Button variant="secondary" size="sm" disabled={!hasNext} onClick={() => onPage(page + 1)}>다음</Button></nav>;
}

function currentMonth() { const now = new Date(); const start = new Date(now.getFullYear(), now.getMonth(), 1); const end = new Date(now.getFullYear(), now.getMonth() + 1, 0); return { start: isoDate(start), end: isoDate(end) }; }
function isoDate(value: Date) { return `${value.getFullYear()}-${String(value.getMonth() + 1).padStart(2, "0")}-${String(value.getDate()).padStart(2, "0")}`; }
function dateLabel(value: string) { const date = value.slice(0, 10).split("-"); return date.length === 3 ? date.join("/") : value; }
function dateTimeLabel(value: string) { const date = new Date(value); if (Number.isNaN(date.getTime())) return value; return new Intl.DateTimeFormat("ko-KR", { year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false }).format(date).replaceAll(". ", "/").replace(".", ""); }
function minutes(value: number) { return `${Math.floor(value / 60)}시간 ${value % 60}분`; }
function presenceLabel(value: string) { return ({ ONSITE: "출근", APPROVED_OFFSITE: "승인 외근", NO_EVIDENCE: "기록 없음", INCOMPLETE_EVIDENCE: "기록 불완전" } as Record<string, string>)[value] ?? value; }
function scheduleLabel(value: string) { return ({ ON_TIME: "정상", LATE_CANDIDATE: "지각 검토", EARLY_LEAVE_CANDIDATE: "조퇴 검토", NOT_APPLICABLE: "해당 없음" } as Record<string, string>)[value] ?? value; }
function payLabel(value: string) { return ({ PAID_WORK: "유급 근무", PAID_LEAVE: "유급 휴가", UNPAID: "무급", UNRESOLVED: "미확정" } as Record<string, string>)[value] ?? value; }
function reviewLabel(value: string) { return ({ AUTOMATIC: "자동 확정", EMPLOYEE_CONFIRMED: "본인 확인", MANAGER_REVIEWED: "관리자 검토", HR_CONFIRMED: "HR 확정", UNRESOLVED: "검토 필요" } as Record<string, string>)[value] ?? value; }
function leaveLabel(value: string) { return ({ ANNUAL_LEAVE: "연차", SUMMER_LEAVE: "여름휴가", CONGRATULATORY_LEAVE: "경조휴가", UNPAID_LEAVE: "무급휴가" } as Record<string, string>)[value] ?? value; }
function codeLabel(value: string) { return ({ ABSENCE_CANDIDATE: "출입 기록 확인 필요", INCOMPLETE_EVIDENCE: "출입 기록 불완전" } as Record<string, string>)[value] ?? value; }
