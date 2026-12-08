import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FilePlus2, Paperclip, Plus, RefreshCw, Send, Trash2 } from "lucide-react";
import { useMemo, useState } from "react";

import type {
  ProjectApplication,
  ProjectApplicationClientPort,
  ProjectApplicationAttachmentManifest,
  ProjectApplicationDraftInput,
  ProjectApplicationMemberRole,
  ProjectApplicationPurpose,
  ProjectApplicationSubjectReference,
  ProjectApplicationState,
} from "../../app/api/projectApplicationClientPort";
import { useSession } from "../../app/providers/SessionProvider";
import { Button, EmptyState, Input, Select, StatusPill, Textarea } from "../../design-system/components";
import styles from "./ProjectApplicationPage.module.css";

interface MemberDraft {
  readonly rowId: string;
  readonly subjectId: string;
  readonly memberRole: ProjectApplicationMemberRole;
}

interface DraftState {
  readonly projectRequestCode: string | null;
  readonly expectedVersion: number | null;
  readonly purposeType: ProjectApplicationPurpose;
  readonly name: string;
  readonly managerSubjectId: string;
  readonly startDate: string;
  readonly endDate: string;
  readonly currency: string;
  readonly overview: string;
  readonly attachmentManifest: ProjectApplicationAttachmentManifest | null;
  readonly pendingFiles: readonly File[];
  readonly members: readonly MemberDraft[];
  readonly sourceState: ProjectApplicationState | null;
  readonly rejectionReceipt: ProjectApplication["rejectionReceipt"];
}

export function ProjectApplicationPage({ client }: { readonly client: ProjectApplicationClientPort | null }) {
  const queryClient = useQueryClient();
  const { employeeId, sessionState } = useSession();
  const applicantAccount = employeeId || sessionState.subjectRef?.id || "";
  const [stateFilter, setStateFilter] = useState<ProjectApplicationState | "ALL">("ALL");
  const [draft, setDraft] = useState<DraftState | null>(null);
  const applications = useQuery({
    queryKey: ["project-applications", client?.clientMode, stateFilter],
    queryFn: () => client!.list(stateFilter === "ALL" ? undefined : stateFilter),
    enabled: client !== null,
  });
  const subjects = useQuery({
    queryKey: ["project-application-subjects", client?.clientMode],
    queryFn: () => client!.listSubjects(),
    enabled: client !== null,
  });
  const save = useMutation({
    mutationFn: async (value: DraftState) => {
      const input = draftInput(value);
      if (value.pendingFiles.length && value.projectRequestCode && value.expectedVersion) {
        const manifest = await client!.uploadAttachments(value.projectRequestCode, value.pendingFiles);
        return client!.revise(value.projectRequestCode, value.expectedVersion, {
          ...input,
          attachment_manifest: manifest,
        });
      }
      return value.projectRequestCode && value.expectedVersion
        ? client!.revise(value.projectRequestCode, value.expectedVersion, input)
        : client!.create(input);
    },
    onSuccess: value => {
      setDraft(toDraft(value));
      void queryClient.invalidateQueries({ queryKey: ["project-applications"] });
    },
  });
  const submit = useMutation({
    mutationFn: async (value: ProjectApplication) => {
      const submitted = value.state === "DRAFT"
        ? await client!.submit(value.projectRequestCode, value.version)
        : value;
      return client!.requestApproval(submitted.projectRequestCode, submitted.version);
    },
    onSuccess: () => {
      setDraft(null);
      void queryClient.invalidateQueries({ queryKey: ["project-applications"] });
    },
  });
  const rows = useMemo(() => applications.data ?? [], [applications.data]);
  const canCreate = Boolean(client && subjects.data?.some(item => item.subjectId === applicantAccount));

  const startNew = () => setDraft(emptyDraft(applicantAccount));
  const error = save.error ?? submit.error;

  return (
    <section className={styles.page} aria-labelledby="project-applications-title">
      <header className={styles.header}>
        <div><p>Project</p><h1 id="project-applications-title">Project 신청</h1></div>
        <div className={styles.headerActions}>
          <Button variant="secondary" size="sm" leadingIcon={<RefreshCw aria-hidden="true" size={16} />} disabled={!client || applications.isFetching} onClick={() => void applications.refetch()}>새로고침</Button>
          <Button size="sm" leadingIcon={<FilePlus2 aria-hidden="true" size={16} />} disabled={!canCreate} onClick={startNew}>신청서 작성</Button>
        </div>
      </header>

      {!client || applications.isError || subjects.isError ? <div className={styles.notice} role="alert">Project 신청 기준정보를 불러오지 못했습니다.</div> : null}
      {client && (applications.isPending || subjects.isPending) ? <div className={styles.notice} role="status">Project 신청 정보를 확인하고 있습니다.</div> : null}
      {client && !subjects.isPending && !subjects.isError && !canCreate ? <div className={styles.notice} role="alert">현재 사용자의 ACTIVE 조직 소속을 확인할 수 없습니다.</div> : null}
      {error ? <div className={styles.notice} role="alert">{error instanceof Error ? error.message : "요청을 처리하지 못했습니다."}</div> : null}

      {draft ? <DraftEditor
        applicant={applicantAccount}
        draft={draft}
        subjects={subjects.data ?? []}
        pending={save.isPending}
        onCancel={() => setDraft(null)}
        onChange={setDraft}
        onSave={() => save.mutate(draft)}
      /> : null}

      <div className={styles.filterBar}>
        <Select label="신청 상태" value={stateFilter} onChange={event => setStateFilter(event.target.value as ProjectApplicationState | "ALL")}>
          <option value="ALL">전체</option><option value="DRAFT">작성 중</option><option value="SUBMITTED">결재 진행</option><option value="APPROVED">승인</option><option value="REJECTED">반려</option>
        </Select>
        <span aria-live="polite">{rows.length}건</span>
      </div>
      {rows.length ? <div className={styles.tableFrame}><table className={styles.table}>
        <thead><tr><th>신청코드</th><th>Project</th><th>목적</th><th>PM</th><th>상태</th><th>상신일</th><th>등록코드</th><th>활성화 준비</th><th>작업</th></tr></thead>
        <tbody>{rows.map(item => <tr key={item.projectRequestCode}>
          <td><strong>{item.projectRequestCode}</strong></td><td>{item.name}</td><td>{purposeLabel(item.purposeType)}</td><td>{subjectDisplay(item.projectManagerSubjectId, subjects.data ?? [])}</td><td><StatusPill tone={stateTone(item.state)}>{stateLabel(item.state)}</StatusPill>{item.rejectionReceipt ? <div className={styles.rejection}><time>{formatDateTime(item.rejectionReceipt.rejectedAt)}</time><span>{item.rejectionReceipt.rejectionReason}</span></div> : null}</td><td>{formatDateTime(item.submittedAt)}</td><td>{item.approvedProjectCode ?? "-"}</td><td>{readinessProjection(item)}</td>
          <td><div className={styles.rowActions}>{item.state === "DRAFT" ? <><Button size="sm" variant="secondary" onClick={() => setDraft(toDraft(item))}>수정</Button><Button size="sm" leadingIcon={<Send aria-hidden="true" size={15} />} disabled={submit.isPending} onClick={() => submit.mutate(item)}>결재 상신</Button></> : item.state === "REJECTED" ? <Button size="sm" variant="secondary" onClick={() => setDraft(toDraft(item))}>보완</Button> : <><Button size="sm" variant="secondary" onClick={() => setDraft(toDraft(item))}>보기</Button>{item.state === "SUBMITTED" ? <Button size="sm" leadingIcon={<Send aria-hidden="true" size={15} />} disabled={submit.isPending} onClick={() => submit.mutate(item)}>결재 요청 재시도</Button> : null}</>}</div></td>
        </tr>)}</tbody>
      </table></div> : !applications.isPending ? <EmptyState title="Project 신청이 없습니다" description="신청서를 작성하면 진행 상태가 여기에 표시됩니다." /> : null}
    </section>
  );
}

function DraftEditor({ applicant, draft, subjects, pending, onCancel, onChange, onSave }: {
  readonly applicant: string;
  readonly draft: DraftState;
  readonly subjects: readonly ProjectApplicationSubjectReference[];
  readonly pending: boolean;
  readonly onCancel: () => void;
  readonly onChange: (value: DraftState) => void;
  readonly onSave: () => void;
}) {
  const readOnly = draft.projectRequestCode !== null && draft.expectedVersion === null;
  const update = <K extends keyof DraftState>(key: K, value: DraftState[K]) => onChange({ ...draft, [key]: value });
  const updateMember = (rowId: string, patch: Partial<MemberDraft>) => update("members", draft.members.map(member => member.rowId === rowId ? { ...member, ...patch } : member));
  return <form className={styles.editor} onSubmit={event => { event.preventDefault(); onSave(); }}>
    <header className={styles.editorHeader}><div><p>{draft.projectRequestCode ?? "신규 신청"}</p><h2>Project 신청서</h2></div><div className={styles.headerActions}><Button type="button" size="sm" variant="ghost" onClick={onCancel}>닫기</Button>{!readOnly ? <Button type="submit" size="sm" disabled={pending}>{pending ? "저장 중" : "DRAFT 저장"}</Button> : null}</div></header>
    {draft.sourceState === "REJECTED" && draft.rejectionReceipt ? <div className={styles.notice} role="status"><strong>반려 보완</strong><span>{formatDateTime(draft.rejectionReceipt.rejectedAt)} · {draft.rejectionReceipt.rejectionReason}</span><small>내용을 변경해 새 revision으로 저장한 뒤 다시 상신할 수 있습니다.</small></div> : null}
    <div className={styles.formGrid}>
      <Input label="Project 이름" value={draft.name} required readOnly={readOnly} onChange={event => update("name", event.target.value)} />
      <Select label="목적 유형" value={draft.purposeType} disabled={readOnly} onChange={event => update("purposeType", event.target.value as ProjectApplicationPurpose)}><option value="D">개발</option><option value="M">제조</option><option value="S">영업</option><option value="O">운영</option><option value="I">투자</option><option value="G">경영</option></Select>
      <Input label="Project Owner 계정" value={applicant} readOnly />
      <Select label="Project Manager" value={draft.managerSubjectId} required disabled={readOnly} onChange={event => update("managerSubjectId", event.target.value)}><option value="" disabled>Project Manager 선택</option>{subjects.map(item => <option key={item.subjectId} value={item.subjectId}>{subjectLabel(item)}</option>)}</Select>
      <Input label="시작일" value={draft.startDate} placeholder="YYYY/MM/DD" inputMode="numeric" readOnly={readOnly} onChange={event => update("startDate", event.target.value)} />
      <Input label="종료일" value={draft.endDate} placeholder="YYYY/MM/DD" inputMode="numeric" readOnly={readOnly} onChange={event => update("endDate", event.target.value)} />
      <Select label="통화" value={draft.currency} disabled={readOnly} onChange={event => update("currency", event.target.value)}><option value="KRW">KRW</option><option value="USD">USD</option><option value="JPY">JPY</option><option value="CNY">CNY</option><option value="VND">VND</option><option value="EUR">EUR</option></Select>
    </div>
    <div className={styles.overview}><Textarea label="Project 개요" rows={5} value={draft.overview} disabled={readOnly} maxLength={4000} onChange={event => update("overview", event.target.value)} /></div>
    <section className={styles.attachments} aria-labelledby="project-application-attachments-title">
      <header><div><p>Project 자료</p><h3 id="project-application-attachments-title">첨부파일</h3></div><span><Paperclip aria-hidden="true" size={15} /> {(draft.attachmentManifest?.attachment_count ?? 0) + draft.pendingFiles.length}개</span></header>
      {draft.attachmentManifest?.items.length ? <ul>{draft.attachmentManifest.items.map(item => <li key={item.attachment_id}><span>{item.display_name}</span><small>{formatBytes(item.size_bytes)}</small></li>)}</ul> : null}
      {draft.pendingFiles.length ? <ul>{draft.pendingFiles.map(file => <li key={`${file.name}-${file.size}`}><span>{file.name}</span><small>저장 시 업로드 · {formatBytes(file.size)}</small></li>)}</ul> : null}
      {!readOnly ? <Input label="첨부파일 선택" type="file" multiple accept=".pdf,.jpg,.jpeg,.png,.webp,.zip,.docx,.xlsx,.pptx,.hwp" disabled={!draft.projectRequestCode} hint={draft.projectRequestCode ? "저장하면 선택한 파일을 불변 manifest로 잠급니다." : "DRAFT를 먼저 저장한 후 첨부할 수 있습니다."} onChange={event => update("pendingFiles", Array.from(event.currentTarget.files ?? []))} /> : null}
    </section>
    <section className={styles.members} aria-labelledby="project-member-editor-title"><header><div><p>초기 멤버</p><h3 id="project-member-editor-title">Project 멤버</h3></div>{!readOnly ? <Button type="button" size="sm" variant="secondary" leadingIcon={<Plus aria-hidden="true" size={15} />} onClick={() => update("members", [...draft.members, { rowId: crypto.randomUUID(), subjectId: "", memberRole: "MEMBER" }])}>멤버 추가</Button> : null}</header>
      {draft.members.map(member => <div className={styles.memberRow} key={member.rowId}><Select label="사용자" value={member.subjectId} required disabled={readOnly} onChange={event => updateMember(member.rowId, { subjectId: event.target.value })}><option value="" disabled>멤버 선택</option>{subjects.map(item => <option key={item.subjectId} value={item.subjectId}>{subjectLabel(item)}</option>)}</Select><Select label="역할" value={member.memberRole} disabled={readOnly} onChange={event => updateMember(member.rowId, { memberRole: event.target.value as ProjectApplicationMemberRole })}><option value="MEMBER">Member</option><option value="VIEWER">Viewer</option></Select>{!readOnly ? <Button type="button" variant="ghost" size="sm" leadingIcon={<Trash2 aria-hidden="true" size={15} />} onClick={() => update("members", draft.members.filter(item => item.rowId !== member.rowId))}>삭제</Button> : null}</div>)}
      {!draft.members.length ? <p className={styles.emptyMembers}>추가 멤버가 없습니다. Owner와 PM은 자동으로 포함됩니다.</p> : null}
    </section>
  </form>;
}

function emptyDraft(applicant: string): DraftState {
  return { projectRequestCode: null, expectedVersion: null, purposeType: "D", name: "", managerSubjectId: applicant, startDate: "", endDate: "", currency: "KRW", overview: "", attachmentManifest: null, pendingFiles: [], members: [], sourceState: null, rejectionReceipt: null };
}

function toDraft(value: ProjectApplication): DraftState {
  return { projectRequestCode: value.projectRequestCode, expectedVersion: ["DRAFT", "REJECTED"].includes(value.state) ? value.version : null, purposeType: value.purposeType, name: value.name, managerSubjectId: value.projectManagerSubjectId, startDate: displayDate(value.startDate), endDate: displayDate(value.endDate), currency: value.currency, overview: value.overview, attachmentManifest: value.attachmentManifest, pendingFiles: [], members: value.initialMembers.filter(item => !((item.subjectId === value.projectOwnerSubjectId && item.memberRole === "OWNER") || (item.subjectId === value.projectManagerSubjectId && item.memberRole === "MANAGER"))).map(item => ({ rowId: crypto.randomUUID(), subjectId: item.subjectId, memberRole: item.memberRole })), sourceState: value.state, rejectionReceipt: value.rejectionReceipt };
}

function draftInput(value: DraftState): ProjectApplicationDraftInput {
  const startDate = wireDate(value.startDate);
  const endDate = wireDate(value.endDate);
  if (endDate && startDate && endDate < startDate) throw new Error("종료일은 시작일보다 빠를 수 없습니다.");
  const members = value.members.map(item => ({ subject_id: item.subjectId.trim(), member_role: item.memberRole }));
  if (members.some(item => !item.subject_id)) throw new Error("멤버 계정을 입력해 주세요.");
  return { purpose_type: value.purposeType, name: value.name.trim(), project_manager_subject_id: value.managerSubjectId.trim(), initial_members: members, start_date: startDate, end_date: endDate, currency: value.currency, overview: value.overview.trim(), attachment_manifest: value.attachmentManifest };
}

function subjectLabel(value: ProjectApplicationSubjectReference) { return `${value.accountId} · ${value.displayName} · ${value.departmentName}`; }
function subjectDisplay(subjectId: string, subjects: readonly ProjectApplicationSubjectReference[]) { const found = subjects.find(item => item.subjectId === subjectId); return found ? subjectLabel(found) : subjectId; }
function displayDate(value: string | null) { return value ? value.replaceAll("-", "/") : ""; }
function wireDate(value: string) { const normalized = value.trim(); if (!normalized) return null; if (!/^\d{4}\/\d{2}\/\d{2}$/.test(normalized)) throw new Error("날짜는 YYYY/MM/DD 형식으로 입력해 주세요."); return normalized.replaceAll("/", "-"); }
function formatBytes(value: number) { return value < 1024 ? `${value} B` : value < 1024 * 1024 ? `${(value / 1024).toFixed(1)} KB` : `${(value / (1024 * 1024)).toFixed(1)} MB`; }

function stateLabel(value: ProjectApplicationState) { return ({ DRAFT: "작성 중", SUBMITTED: "결재 진행", APPROVED: "승인", REJECTED: "반려" } as const)[value]; }
function stateTone(value: ProjectApplicationState): "neutral" | "info" | "success" | "danger" { return value === "APPROVED" ? "success" : value === "REJECTED" ? "danger" : value === "SUBMITTED" ? "info" : "neutral"; }
function purposeLabel(value: ProjectApplicationPurpose) { return ({ D: "개발", M: "제조", S: "영업", O: "운영", I: "투자", G: "경영" } as const)[value]; }
function formatDateTime(value: string | null) { if (!value) return "-"; const date = new Date(value); if (Number.isNaN(date.getTime())) return "-"; const parts = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Seoul", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false }).formatToParts(date); const part = (type: Intl.DateTimeFormatPartTypes) => parts.find(item => item.type === type)?.value ?? ""; return `${part("year")}/${part("month")}/${part("day")} ${part("hour")}:${part("minute")}:${part("second")}`; }
function readinessProjection(value: ProjectApplication) {
  const readiness = value.handoffReadiness;
  if (!readiness) return "-";
  if (readiness.downstreamReady) return <StatusPill tone="success">사용 가능</StatusPill>;
  const detail = readiness.projectStatus !== "ACTIVE"
    ? "Project 비활성"
    : readiness.authorizationSyncState !== "IN_SYNC"
      ? "권한 동기화 중"
      : "Project Agent 동기화 중";
  return <StatusPill tone={readiness.authorizationSyncState === "FAILED" || readiness.agentSyncState === "FAILED" ? "danger" : "info"}>{detail}</StatusPill>;
}
