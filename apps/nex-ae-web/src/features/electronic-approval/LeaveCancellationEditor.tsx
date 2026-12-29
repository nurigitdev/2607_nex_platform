import { useQuery } from "@tanstack/react-query";
import { RefreshCw, RotateCcw, Save, Send } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import type { ElectronicApprovalClientPort, ElectronicApprovalDocument, ElectronicApprovalPreview } from "../../app/api/electronicApprovalClientPort";
import type { LeaveCancellationClientPort, LeaveCancellationRequest, LeaveCancellationReview, LeaveCancellationStatus } from "../../app/api/leaveCancellationClientPort";
import { Button, IconButton, Input, Select, Textarea } from "../../design-system/components";
import { formatKoreanDateOnly } from "../../shared/date/dateOnlyPolicy";
import styles from "./ElectronicApprovalPage.module.css";

export function LeaveCancellationEditor({ client, definition, document, onChanged, sessionKey = "component" }: {
  readonly sessionKey?: string;
  readonly client: ElectronicApprovalClientPort;
  readonly definition: { readonly definition_id: string; readonly display_name_ko: string };
  readonly document: ElectronicApprovalDocument | null;
  readonly onChanged: (document: ElectronicApprovalDocument) => Promise<void>;
}) {
  const port = client.leaveCancellation;
  if (!port) return <p role="alert">휴가 취소 서비스를 연결할 수 없습니다.</p>;
  return <Editor client={client} port={port} definition={definition} document={document} onChanged={onChanged} sessionKey={sessionKey} />;
}

function Editor({ client, port, definition, document, onChanged, sessionKey }: {
  readonly sessionKey: string;
  readonly client: ElectronicApprovalClientPort; readonly port: LeaveCancellationClientPort;
  readonly definition: { readonly definition_id: string; readonly display_name_ko: string };
  readonly document: ElectronicApprovalDocument | null;
  readonly onChanged: (document: ElectronicApprovalDocument) => Promise<void>;
}) {
  const saved = document?.current_revision.payload as unknown as LeaveCancellationRequest | undefined;
  const [originalId, setOriginalId] = useState(saved?.original_document_id ?? "");
  const [title, setTitle] = useState(document?.current_revision.title ?? definition.display_name_ko);
  const [reason, setReason] = useState(saved?.reason ?? "");
  const [minutes, setMinutes] = useState<Record<string, number>>(Object.fromEntries((saved?.targets ?? []).map(t => [t.original_effect_id, t.quantity_minutes])));
  const [approval, setApproval] = useState<ElectronicApprovalPreview | null>(null);
  const [selected, setSelected] = useState<Record<number, string>>({});
  const [review, setReview] = useState<LeaveCancellationReview | null>(null);
  const [dirty, setDirty] = useState(false);
  const [pending, setPending] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const identity = useRef({ document_id: document?.document_id ?? crypto.randomUUID(), revision_id: crypto.randomUUID() });
  const [cursor, setCursor] = useState<string | null>(null);
  const [previous, setPrevious] = useState<(string | null)[]>([]);
  const originals = useQuery({ queryKey: ["leave-cancellation-originals", sessionKey, cursor], queryFn: () => port.listOriginals(cursor) });
  const original = useQuery({ queryKey: ["leave-cancellation-original", sessionKey, originalId], queryFn: () => port.getOriginal(originalId), enabled: Boolean(originalId) });
  const status = useQuery({ queryKey: ["leave-cancellation-status", sessionKey, document?.document_id, document?.version], queryFn: () => port.status(document!.document_id), enabled: Boolean(document),
    refetchInterval: query => query.state.data && ["AWAITING_APPROVAL", "AWAITING_EFFECT"].includes(query.state.data.effect_state) ? 10000 : false });
  const editable = !document || document.state === "DRAFT";
  const stages = approval?.required_stages.filter(s => s.line_type !== "CONSENT") ?? [];
  const choices = stages.map(s => ({ stage_order: s.stage_order, subject_id: selected[s.stage_order] ?? "" }));
  const chosen = choices.length > 0 && choices.every(s => s.subject_id);
  const valid = Boolean(original.data) && original.data!.days.some(d => Number.isSafeInteger(minutes[d.effect_id]) && minutes[d.effect_id] > 0)
    && original.data!.days.every(d => !minutes[d.effect_id] || (d.application_state === "APPLIED" && Number.isSafeInteger(minutes[d.effect_id]) && minutes[d.effect_id] > 0 && minutes[d.effect_id] <= d.remaining_minutes));

  useEffect(() => { setReview(null); setApproval(null); setSelected({}); }, [originalId]);
  function change() { setDirty(true); setReview(null); }
  async function perform(action: () => Promise<void>) {
    setPending(true); setMessage(null);
    try { await action(); } catch (error) { setMessage(error instanceof Error ? error.message : "요청을 처리하지 못했습니다."); }
    finally { setPending(false); }
  }
  function request(): LeaveCancellationRequest {
    const value = original.data!;
    return { original_document_id: value.document_id, original_document_revision: value.document_revision,
      original_document_content_hash: value.document_content_hash, reason: reason.trim(),
      targets: value.days.filter(d => minutes[d.effect_id] > 0).map(d => ({ original_effect_id: d.effect_id, quantity_minutes: minutes[d.effect_id] })) };
  }
  return <article className={styles.editor} aria-label="휴가 취소 검토">
    <header><div><span>{document ? `revision ${document.current_revision_no}` : "새 초안"}</span><h2>{definition.display_name_ko}</h2></div></header>
    <div className={styles.formGrid}>
      <Input label="제목" value={title} disabled={!editable || pending} onChange={e => { setTitle(e.target.value); change(); }} />
      <Select label="승인된 원본 휴가" value={originalId} disabled={!editable || pending || Boolean(document)} onChange={e => { setOriginalId(e.target.value); setMinutes({}); change(); }}>
        <option value="">원본 휴가 선택</option>
        {originals.data?.items.map(item => <option key={item.document_id} value={item.document_id}>{item.title}</option>)}
        {originalId && !originals.data?.items.some(i => i.document_id === originalId) ? <option value={originalId}>{original.data?.title ?? "선택한 원본 휴가"}</option> : null}
      </Select>
    </div>
    <nav className={styles.actions} aria-label="원본 휴가 페이지">
      <Button variant="ghost" size="sm" disabled={!previous.length || pending} onClick={() => { setCursor(previous.at(-1) ?? null); setPrevious(v => v.slice(0, -1)); }}>이전</Button>
      <Button variant="ghost" size="sm" disabled={!originals.data?.next_cursor || pending} onClick={() => { setPrevious(v => [...v, cursor]); setCursor(originals.data!.next_cursor); }}>다음</Button>
    </nav>
    {original.isError || originals.isError ? <p role="alert">원본 휴가를 조회하지 못했습니다.</p> : null}
    {original.data ? <div className={styles.cancellationTable}><table><caption>취소 일자 및 분 단위 수량</caption><thead><tr><th>선택</th><th>휴가일</th><th>승인</th><th>기취소</th><th>잔여</th><th>이번 취소</th></tr></thead><tbody>{original.data.days.map(d => <tr key={d.effect_id}>
      <td><input type="checkbox" aria-label={`${formatKoreanDateOnly(d.leave_date)} 취소 선택`} checked={Boolean(minutes[d.effect_id])} disabled={!editable || pending || !d.remaining_minutes || d.application_state !== "APPLIED"} onChange={e => { setMinutes(v => ({ ...v, [d.effect_id]: e.target.checked ? d.remaining_minutes : 0 })); change(); }} /></td>
      <th scope="row">{formatKoreanDateOnly(d.leave_date)}{d.application_state === "PENDING" ? <small>원본 반영 대기</small> : null}</th>
      <td>{d.original_minutes}</td><td>{d.committed_cancelled_minutes}</td><td>{d.remaining_minutes}</td>
      <td><Input label={`${formatKoreanDateOnly(d.leave_date)} 취소 분`} type="number" min={1} max={d.remaining_minutes} step={1} value={minutes[d.effect_id] || ""} disabled={!editable || pending || !minutes[d.effect_id]} onChange={e => { setMinutes(v => ({ ...v, [d.effect_id]: Number(e.target.value) })); change(); }} /></td>
    </tr>)}</tbody></table></div> : null}
    <Textarea label="취소 사유" required maxLength={1000} value={reason} disabled={!editable || pending} onChange={e => { setReason(e.target.value); change(); }} />
    {document?.state === "REJECTED" ? <p role="alert">반려: {document.rejection_reason || "사유 확인 필요"}</p> : null}
    {editable ? <section className={styles.approvalLine} aria-label="취소 결재선">
      <div><h3>결재선</h3><Button variant="secondary" disabled={!document || dirty || pending} onClick={() => void perform(async () => {
        const value = await client.previewApproval(document!.document_id, new Date().toISOString()); setApproval(value); setReview(null);
        setSelected(Object.fromEntries(value.required_stages.filter(s => s.line_type !== "CONSENT").map(s => [s.stage_order, s.candidates[0]?.subject_id ?? ""])));
      })}>결재선 조회</Button></div>
      <div className={styles.approvers}>{stages.map(s => <Select key={s.stage_order} label={`${s.stage_order}단계 결재자`} value={selected[s.stage_order] ?? ""} disabled={pending} onChange={e => { setSelected(v => ({ ...v, [s.stage_order]: e.target.value })); setReview(null); }}>
        <option value="">선택</option>{s.candidates.map(c => <option key={c.subject_id} value={c.subject_id}>{c.display_name}</option>)}
      </Select>)}</div>
      {approval?.required_stages.filter(s => s.line_type === "CONSENT").map(s => <p key={s.stage_order}>{s.stage_order}단계 · 인사 담당 합의</p>)}
      {review ? <div role="status"><strong>{review.ready_to_submit ? "취소 내용 확인 완료" : "상신할 수 없습니다"}</strong>{review.targets.map((t, i) => <p key={i}>{formatKoreanDateOnly(t.original.effect.effective_date)} · 취소 {t.quantity_minutes}분</p>)}{review.blocking_codes.map(code => <p key={code}>{blocker(code)}</p>)}</div> : null}
    </section> : null}
    {editable ? <div className={styles.actions}>
      <Button variant="secondary" leadingIcon={<Save size={16} aria-hidden="true" />} disabled={!valid || !reason.trim() || !title.trim() || pending} onClick={() => void perform(async () => {
        const value = document ? await port.revise(document, title, request()) : await port.create({ ...identity.current, definition_id: definition.definition_id, title, payload: request() });
        setDirty(false); setReview(null); setApproval(null); await onChanged(value); setMessage("초안을 저장했습니다.");
      })}>초안 저장</Button>
      <Button variant="secondary" disabled={!document || dirty || !chosen || pending} onClick={() => void perform(async () => setReview(await port.preview(document!.document_id, choices)))}>취소 내용 확인</Button>
      <Button leadingIcon={<Send size={16} aria-hidden="true" />} disabled={!document || dirty || !review?.ready_to_submit || pending} onClick={() => void perform(async () => { const value = await port.submit(document!, review!, choices); await onChanged(value); setMessage("취소를 상신했습니다. 반영 상태를 확인하세요."); })}>취소 상신</Button>
    </div> : null}
    {document ? <section className={styles.notice} aria-label="휴가 취소 반영 상태"><div className={styles.actions}><IconButton label="반영 상태 새로고침" icon={<RefreshCw size={16} />} onClick={() => void status.refetch()} disabled={status.isFetching} /></div>
      {status.data ? <CancellationStatus status={status.data} /> : <p role={status.isError ? "alert" : "status"}>{status.isError ? "반영 상태를 확인하지 못했습니다." : "반영 상태 확인 중"}</p>}
    </section> : null}
    {message ? <p className={styles.message} role="status">{message}</p> : null}
  </article>;
}

export function LeaveCancellationRecovery({ port }: { readonly port: LeaveCancellationClientPort }) {
  const [documentId, setDocumentId] = useState("");
  const [status, setStatus] = useState<LeaveCancellationStatus | null>(null);
  const [reason, setReason] = useState("");
  const [pending, setPending] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const identity = useRef<string | null>(null);
  return <section className={styles.approvalLine} aria-label="휴가 취소 반영 복구"><h2>휴가 취소 반영 관리</h2>
    <Input label="취소 문서 참조" value={documentId} disabled={pending} onChange={e => { setDocumentId(e.target.value); setStatus(null); identity.current = null; }} />
    <Button variant="secondary" disabled={!documentId.trim() || pending} onClick={() => { setPending(true); setMessage(null); void port.status(documentId.trim(), true).then(setStatus).catch(e => setMessage(e instanceof Error ? e.message : "조회 실패")).finally(() => setPending(false)); }}>반영 상태 조회</Button>
    {status ? <CancellationStatus status={status} /> : null}
    {status?.can_retry ? <><Textarea label="복구 사유" required maxLength={1000} value={reason} disabled={pending} onChange={e => { setReason(e.target.value); identity.current = null; }} />
      <Button leadingIcon={<RotateCcw size={16} aria-hidden="true" />} disabled={!reason.trim() || pending} onClick={() => { setPending(true); setMessage(null); identity.current ??= crypto.randomUUID();
        void port.retry(documentId.trim(), status, reason, identity.current).then(async () => { const next = await port.status(documentId.trim(), true); setStatus(next); identity.current = null; setMessage("동일 요청의 반영 재시도를 접수했습니다."); }).catch(e => setMessage(e instanceof Error ? e.message : "복구 실패")).finally(() => setPending(false));
      }}>동일 요청 반영 재시도</Button></> : null}
    {message ? <p role="status">{message}</p> : null}
  </section>;
}

function CancellationStatus({ status }: { readonly status: LeaveCancellationStatus }) {
  return <div><p>결재: {({ DRAFT: "초안", SUBMITTED: "결재 중", APPROVED: "승인", REJECTED: "반려", CANCELLED: "초안 취소" } as Record<string, string>)[status.approval_state] ?? "확인 필요"}</p>
    <p>반영: {({ NOT_REQUESTED: "미요청", AWAITING_APPROVAL: "승인 대기", REJECTED: "반려 · 미반영", AWAITING_EFFECT: "승인됨 · 반영 대기", BLOCKED: "반영 보류", APPLIED: "반영 완료" } as const)[status.effect_state]}</p>
    {status.delivery_state === "BLOCKED" && status.effect_state === "APPLIED" ? <p>반영은 완료되었으며 전달 확인이 필요합니다.</p> : null}
    {status.reopen_required ? <p>담당자의 명시적인 월 재개 후 반영 복구가 필요합니다.</p> : null}
  </div>;
}
function blocker(code: string) { return ({ PERIOD_CLOSED: "마감된 월은 담당자의 재개가 필요합니다.", ORIGINAL_EFFECT_PENDING: "원본 휴가 반영을 기다리고 있습니다.", RETROACTIVE_DISABLED: "과거 휴가 정정이 허용되지 않은 정책입니다." } as Record<string, string>)[code] ?? "취소 조건을 다시 확인하세요."; }
