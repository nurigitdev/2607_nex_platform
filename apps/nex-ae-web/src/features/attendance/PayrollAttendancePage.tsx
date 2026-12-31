import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Search } from "lucide-react";
import { useState } from "react";
import type { AttendanceClientPort } from "../../app/api/attendanceClientPort";
import type { PayrollAttendanceQuery, PayrollAttendanceSummary } from "../../app/api/payrollAttendanceClient";
import { Button, Input, StatusPill } from "../../design-system/components";
import styles from "./AttendancePage.module.css";

const labels: Record<string, string> = { scheduled_regular_minutes: "소정 근로", recognized_regular_work_minutes: "인정 근로", paid_non_project_minutes: "유급 비Project", paid_leave_minutes: "유급 휴가", unpaid_classified_minutes: "무급 구분", approved_overtime_minutes: "승인 연장 근로" };

export function PayrollAttendancePage({ client, sessionKey, read }: {
  readonly client: AttendanceClientPort | null;
  readonly sessionKey: string;
  readonly read?: (query: PayrollAttendanceQuery) => Promise<PayrollAttendanceSummary>;
}) {
  const queryClient = useQueryClient();
  const [employee, setEmployee] = useState("");
  const [month, setMonth] = useState(() => { const now = new Date(); return `${now.getFullYear()}/${String(now.getMonth() + 1).padStart(2, "0")}`; });
  const [selected, setSelected] = useState<PayrollAttendanceQuery | null>(null);
  const context = useQuery({ queryKey: ["payroll-company", sessionKey], queryFn: () => client!.getContext("COMPANY"), enabled: Boolean(client), retry: false });
  const summary = useQuery({ queryKey: ["payroll-summary", sessionKey, selected], queryFn: () => read!(selected!), enabled: Boolean(read && selected && context.data && !context.isError), retry: false, gcTime: 0, staleTime: 0 });
  const validMonth = /^(?:19|20|21)\d{2}\/(?:0[1-9]|1[0-2])$/.test(month);
  function clear() { setSelected(null); queryClient.removeQueries({ queryKey: ["payroll-summary", sessionKey] }); }
  async function submit(event: React.FormEvent) {
    event.preventDefault();
    clear();
    const current = await context.refetch();
    if (!client || current.isError || !current.data || !validMonth || !employee.trim()) return;
    const [year, value] = month.split("/").map(Number);
    const end = new Date(year, value, 0).getDate();
    setSelected({ companyId: current.data.companyId, employeeRef: employee.trim(), periodStart: `${year}-${String(value).padStart(2, "0")}-01`, periodEnd: `${year}-${String(value).padStart(2, "0")}-${end}` });
  }
  return <section className={styles.page} aria-labelledby="payroll-title">
    <header className={styles.header}><h1 id="payroll-title">급여 근태 요약</h1></header>
    <form className={styles.toolbar} onSubmit={event => { void submit(event); }}>
      <Input label="법인" readOnly value={context.data && !context.isError ? `${context.data.companyCode} · ${context.data.companyName}` : ""} />
      <Input label="직원 계정" aria-label="직원 계정" required maxLength={128} value={employee} onChange={event => { clear(); setEmployee(event.target.value); }} />
      <Input label="귀속 월" aria-label="귀속 월" required pattern="[0-9]{4}/[0-9]{2}" placeholder="YYYY/MM" value={month} onChange={event => { clear(); setMonth(event.target.value); }} />
      <Button type="submit" leadingIcon={<Search size={16} aria-hidden="true" />} disabled={!client || !read || !validMonth || !employee.trim() || !context.data || context.isError} loading={summary.isFetching}>조회</Button>
    </form>
    {!client || context.isError || summary.isError ? <p role="alert" className={styles.notice}>현재 권한 또는 확정된 월 근태 요약을 확인하지 못했습니다.</p> : null}
    {summary.isFetching ? <p role="status" className={styles.notice}>확정 근태를 확인하고 있습니다.</p> : null}
    {selected && context.data && !context.isError && summary.data && !summary.isError && !summary.isFetching ? <section className={styles.section} aria-label="확정 급여 근태">
      <h2>{summary.data.employeeRef} · {summary.data.periodStart.slice(0, 7).replace("-", "/")}</h2>
      <StatusPill tone="success">확정 · {summary.data.closeRevision}차 마감</StatusPill>
      <div className={styles.tableFrame}><table className={styles.payrollTable}><thead><tr><th>항목</th><th>시간</th><th>분</th></tr></thead><tbody>{summary.data.minutes.map(item => <tr key={item.key}><td>{labels[item.key]}</td><td>{Math.floor(item.value / 60)}시간 {item.value % 60}분</td><td>{item.value.toLocaleString("ko-KR")}</td></tr>)}</tbody></table></div>
    </section> : null}
  </section>;
}
