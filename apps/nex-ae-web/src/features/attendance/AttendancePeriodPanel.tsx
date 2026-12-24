import { CheckCheck, Eye, RotateCcw } from "lucide-react";
import { useState } from "react";

import { AttendanceClientError, type AttendanceClientPort, type AttendancePreview, type AttendanceQuery, type AttendanceCloseProjection } from "../../app/api/attendanceClientPort";
import { Button, Input, Modal, StatusPill } from "../../design-system/components";
import { formatKoreanDateOnly } from "../../shared/date/dateOnlyPolicy";
import styles from "./AttendancePage.module.css";

export function AttendancePeriodPanel({ client, query, scopes, onChanged }: {
  readonly client: AttendanceClientPort;
  readonly query: AttendanceQuery;
  readonly scopes: readonly string[];
  readonly onChanged: () => Promise<void>;
}) {
  const [preview, setPreview] = useState<AttendancePreview | null>(null);
  const [operationId, setOperationId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [dialog, setDialog] = useState<"close" | "reopen" | null>(null);
  const [reviewed, setReviewed] = useState(false);
  const [latest, setLatest] = useState<AttendanceCloseProjection | null>(null);
  const [reason, setReason] = useState("");
  const permitted = (action: string) => scopes.includes(`hr:attendance-period:${action}`);
  const period = `${formatKoreanDateOnly(query.periodStart)} - ${formatKoreanDateOnly(query.periodEnd)}`;
  const invalidate = () => { setPreview(null); setLatest(null); setReviewed(false); setDialog(null); };

  async function run(action: () => Promise<void>) {
    if (busy) return;
    setBusy(true); setError(""); setMessage("");
    try { await action(); }
    catch (failure) {
      const status = failure instanceof AttendanceClientError ? failure.statusCode : null;
      setError(status === 409 ? "근태 또는 마감 상태가 변경되었습니다. 새로 미리보기를 확인해 주세요." : status === 403 ? "현재 권한으로 요청을 처리할 수 없습니다." : "요청 결과를 확인하지 못했습니다. 다시 시도해 주세요.");
      if (status === 409 || status === 403 || status === 401) invalidate();
      if (status === 403 || status === 401) await onChanged();
    } finally { setBusy(false); }
  }

  return <section className={styles.section} aria-labelledby="period-actions-title">
    <div className={styles.header}><h2 id="period-actions-title">월마감</h2><div className={styles.actions}>
      {permitted("preview") ? <Button variant="secondary" disabled={busy} leadingIcon={<Eye size={16} aria-hidden="true" />} onClick={() => void run(async () => { invalidate(); const value = await client.previewClose(query); setPreview(value); setOperationId(crypto.randomUUID()); })}>마감 미리보기</Button> : null}
      {permitted("reopen") ? <Button variant="secondary" disabled={busy} leadingIcon={<RotateCcw size={16} aria-hidden="true" />} onClick={() => void run(async () => {
        invalidate(); const value = await client.getCloseHistory({ ...query, page: 1, pageSize: 25 }); const item = value.items[0];
        if (!item || item.closeState !== "CLOSED") { setMessage("재개방할 마감이 없습니다."); return; }
        setLatest(item); setReason(""); setOperationId(crypto.randomUUID()); setDialog("reopen");
      })}>마감 재개방</Button> : null}
    </div></div>
    {error ? <p role="alert" className={styles.notice}>{error}</p> : null}
    {message ? <p role="status" className={styles.notice}>{message}</p> : null}
    {preview ? <>
      <div className={styles.summary}><div><span>대상 직원</span><strong>{preview.employeeCount}명</strong></div><div><span>미확정</span><strong>{preview.unresolvedCount}명</strong></div><div><span>Project 가능 시간</span><strong>{Math.floor(preview.claimableMinutes / 60)}시간 {preview.claimableMinutes % 60}분</strong></div></div>
      <div className={styles.tableFrame}><table><thead><tr><th>사번</th><th>이름</th><th>Project 가능 시간(분)</th><th>확정 상태</th></tr></thead><tbody>{preview.employees.map(item => <tr key={item.employeeRef}><td>{item.employeeId}</td><td>{item.displayName}</td><td>{item.claimableMinutes}</td><td><StatusPill tone={item.completenessState === "COMPLETE" ? "success" : "danger"}>{item.completenessState === "COMPLETE" ? "확정" : "검토 필요"}</StatusPill></td></tr>)}</tbody></table></div>
      {permitted("close") ? <div className={styles.actions}><Button disabled={busy || !preview.readyToClose} leadingIcon={<CheckCheck size={16} aria-hidden="true" />} onClick={() => { setReviewed(false); setDialog("close"); }}>월마감 확인</Button></div> : null}
    </> : null}
    <Modal open={dialog !== null} onOpenChange={open => { if (!open && !busy) setDialog(null); }} title={dialog === "reopen" ? "월마감 재개방" : "월마감 확인"} description={period}
      footer={<><Button variant="secondary" disabled={busy} onClick={() => setDialog(null)}>취소</Button><Button disabled={busy || (dialog === "close" ? !reviewed || !preview?.readyToClose : !reason.trim() || !latest)} loading={busy} onClick={() => void run(async () => {
        if (dialog === "close" && preview) {
          await client.closePeriod({ ...query, operationId, expectedPreviewHash: preview.previewHash });
          invalidate(); setMessage("월마감이 완료되었습니다.");
        } else if (dialog === "reopen" && latest && reason.trim()) {
          await client.reopenPeriod({ ...query, operationId, expectedCloseId: latest.closeId, reason: reason.trim() });
          invalidate(); setMessage("월마감이 재개방되었습니다.");
        }
        await onChanged();
      })}>{dialog === "reopen" ? "재개방 확정" : "마감 확정"}</Button></>}>
      {dialog === "close" ? <label className={styles.confirm}><input type="checkbox" checked={reviewed} disabled={busy} onChange={event => setReviewed(event.target.checked)} />직원별 근태와 월마감 대상 시간을 확인했습니다.</label> : <><p>현재 마감 Revision {latest?.revision}</p><Input label="재개방 사유" value={reason} required maxLength={1000} disabled={busy} onChange={event => setReason(event.target.value)} /></>}
    </Modal>
  </section>;
}
