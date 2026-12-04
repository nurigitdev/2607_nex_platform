import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FilePlus2, Plus, RefreshCw, Send, Trash2 } from "lucide-react";
import { useMemo, useState } from "react";

import type {
  ProjectApplication,
  ProjectApplicationClientPort,
  ProjectApplicationDraftInput,
  ProjectApplicationMemberRole,
  ProjectApplicationPurpose,
  ProjectApplicationState,
} from "../../app/api/projectApplicationClientPort";
import { useSession } from "../../app/providers/SessionProvider";
import { Button, EmptyState, Input, Select, StatusPill } from "../../design-system/components";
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
  readonly ownerSubjectId: string;
  readonly managerSubjectId: string;
  readonly nvtProjectId: string;
  readonly companyId: string;
  readonly startDate: string;
  readonly endDate: string;
  readonly currency: string;
  readonly members: readonly MemberDraft[];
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
  const nvtProjects = useQuery({
    queryKey: ["project-application-nvt-projects", client?.clientMode],
    queryFn: () => client!.listNvtProjects(),
    enabled: client !== null,
  });
  const companies = useQuery({
    queryKey: ["project-application-companies", client?.clientMode],
    queryFn: () => client!.listCompanies(),
    enabled: client !== null,
  });
  const save = useMutation({
    mutationFn: async (value: DraftState) => {
      const input = draftInput(value);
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
  const canCreate = Boolean(client && nvtProjects.data?.length && companies.data?.length);

  const startNew = () => setDraft(emptyDraft(
    applicantAccount,
    nvtProjects.data?.[0]?.nvtProjectId ?? "",
    companies.data?.[0]?.companyId ?? "",
  ));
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

      {!client || applications.isError || nvtProjects.isError || companies.isError ? <div className={styles.notice} role="alert">Project 신청 기준정보를 불러오지 못했습니다.</div> : null}
      {client && (applications.isPending || nvtProjects.isPending || companies.isPending) ? <div className={styles.notice} role="status">Project 신청 정보를 확인하고 있습니다.</div> : null}
      {client && !nvtProjects.isPending && !nvtProjects.isError && !nvtProjects.data?.length ? <div className={styles.notice} role="alert">신청 가능한 ACTIVE NVT Project가 없습니다.</div> : null}
      {client && !companies.isPending && !companies.isError && !companies.data?.length ? <div className={styles.notice} role="alert">신청 가능한 회사가 없습니다.</div> : null}
      {error ? <div className={styles.notice} role="alert">{error instanceof Error ? error.message : "요청을 처리하지 못했습니다."}</div> : null}

      {draft ? <DraftEditor
        applicant={applicantAccount}
        draft={draft}
        nvtProjects={nvtProjects.data ?? []}
        companies={companies.data ?? []}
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
          <td><strong>{item.projectRequestCode}</strong></td><td>{item.name}</td><td>{purposeLabel(item.purposeType)}</td><td>{item.projectManagerSubjectId}</td><td><StatusPill tone={stateTone(item.state)}>{stateLabel(item.state)}</StatusPill></td><td>{formatDateTime(item.submittedAt)}</td><td>{item.approvedProjectCode ?? "-"}</td><td>{readinessProjection(item)}</td>
          <td><div className={styles.rowActions}>{item.state === "DRAFT" ? <><Button size="sm" variant="secondary" onClick={() => setDraft(toDraft(item))}>수정</Button><Button size="sm" leadingIcon={<Send aria-hidden="true" size={15} />} disabled={submit.isPending} onClick={() => submit.mutate(item)}>결재 상신</Button></> : <><Button size="sm" variant="secondary" onClick={() => setDraft(toDraft(item))}>보기</Button>{item.state === "SUBMITTED" ? <Button size="sm" leadingIcon={<Send aria-hidden="true" size={15} />} disabled={submit.isPending} onClick={() => submit.mutate(item)}>결재 요청 재시도</Button> : null}</>}</div></td>
        </tr>)}</tbody>
      </table></div> : !applications.isPending ? <EmptyState title="Project 신청이 없습니다" description="신청서를 작성하면 진행 상태가 여기에 표시됩니다." /> : null}
    </section>
  );
}

function DraftEditor({ applicant, draft, nvtProjects, companies, pending, onCancel, onChange, onSave }: {
  readonly applicant: string;
  readonly draft: DraftState;
  readonly nvtProjects: readonly { readonly nvtProjectId: string; readonly nvtProjectCode: string; readonly name: string }[];
  readonly companies: readonly { readonly companyId: string; readonly companyCode: string; readonly name: string }[];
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
    <div className={styles.formGrid}>
      <Input label="신청자" value={applicant} readOnly />
      <Input label="Project 이름" value={draft.name} required readOnly={readOnly} onChange={event => update("name", event.target.value)} />
      <Select label="목적 유형" value={draft.purposeType} disabled={readOnly} onChange={event => update("purposeType", event.target.value as ProjectApplicationPurpose)}><option value="D">개발</option><option value="M">제조</option><option value="S">영업</option><option value="O">운영</option><option value="I">투자</option><option value="G">경영</option></Select>
      <Select label="NVT Project" value={draft.nvtProjectId} required disabled={readOnly} onChange={event => update("nvtProjectId", event.target.value)}><option value="" disabled>기준 Project 선택</option>{nvtProjects.map(item => <option key={item.nvtProjectId} value={item.nvtProjectId}>{item.nvtProjectCode} · {item.name}</option>)}</Select>
      <Select label="회사" value={draft.companyId} required disabled={readOnly} onChange={event => update("companyId", event.target.value)}><option value="" disabled>회사 선택</option>{companies.map(item => <option key={item.companyId} value={item.companyId}>{item.companyCode} · {item.name}</option>)}</Select>
      <Input label="Project Owner 계정" value={draft.ownerSubjectId} required readOnly={readOnly} onChange={event => update("ownerSubjectId", event.target.value)} />
      <Input label="Project Manager 계정" value={draft.managerSubjectId} required readOnly={readOnly} onChange={event => update("managerSubjectId", event.target.value)} />
      <Input label="시작일" type="date" value={draft.startDate} readOnly={readOnly} onChange={event => update("startDate", event.target.value)} />
      <Input label="종료일" type="date" value={draft.endDate} readOnly={readOnly} onChange={event => update("endDate", event.target.value)} />
      <Select label="통화" value={draft.currency} disabled={readOnly} onChange={event => update("currency", event.target.value)}><option value="KRW">KRW</option><option value="USD">USD</option><option value="JPY">JPY</option><option value="CNY">CNY</option><option value="VND">VND</option></Select>
    </div>
    <section className={styles.members} aria-labelledby="project-member-editor-title"><header><div><p>초기 멤버</p><h3 id="project-member-editor-title">Project 멤버</h3></div>{!readOnly ? <Button type="button" size="sm" variant="secondary" leadingIcon={<Plus aria-hidden="true" size={15} />} onClick={() => update("members", [...draft.members, { rowId: crypto.randomUUID(), subjectId: "", memberRole: "MEMBER" }])}>멤버 추가</Button> : null}</header>
      {draft.members.map(member => <div className={styles.memberRow} key={member.rowId}><Input label="사용자 계정" value={member.subjectId} required readOnly={readOnly} onChange={event => updateMember(member.rowId, { subjectId: event.target.value })} /><Select label="역할" value={member.memberRole} disabled={readOnly} onChange={event => updateMember(member.rowId, { memberRole: event.target.value as ProjectApplicationMemberRole })}><option value="MEMBER">Member</option><option value="VIEWER">Viewer</option><option value="OWNER">Owner</option><option value="MANAGER">PM</option></Select>{!readOnly ? <Button type="button" variant="ghost" size="sm" leadingIcon={<Trash2 aria-hidden="true" size={15} />} onClick={() => update("members", draft.members.filter(item => item.rowId !== member.rowId))}>삭제</Button> : null}</div>)}
      {!draft.members.length ? <p className={styles.emptyMembers}>추가 멤버가 없습니다. Owner와 PM은 자동으로 포함됩니다.</p> : null}
    </section>
  </form>;
}

function emptyDraft(applicant: string, nvtProjectId: string, companyId: string): DraftState {
  return { projectRequestCode: null, expectedVersion: null, purposeType: "D", name: "", ownerSubjectId: applicant, managerSubjectId: applicant, nvtProjectId, companyId, startDate: "", endDate: "", currency: "KRW", members: [] };
}

function toDraft(value: ProjectApplication): DraftState {
  return { projectRequestCode: value.projectRequestCode, expectedVersion: value.state === "DRAFT" ? value.version : null, purposeType: value.purposeType, name: value.name, ownerSubjectId: value.projectOwnerSubjectId, managerSubjectId: value.projectManagerSubjectId, nvtProjectId: value.nvtProjectId ?? "", companyId: value.companyId, startDate: value.startDate ?? "", endDate: value.endDate ?? "", currency: value.currency, members: value.initialMembers.filter(item => !((item.subjectId === value.projectOwnerSubjectId && item.memberRole === "OWNER") || (item.subjectId === value.projectManagerSubjectId && item.memberRole === "MANAGER"))).map(item => ({ rowId: crypto.randomUUID(), subjectId: item.subjectId, memberRole: item.memberRole })) };
}

function draftInput(value: DraftState): ProjectApplicationDraftInput {
  if (!value.nvtProjectId) throw new Error("NVT Project를 선택해 주세요.");
  if (value.endDate && value.startDate && value.endDate < value.startDate) throw new Error("종료일은 시작일보다 빠를 수 없습니다.");
  const members = value.members.map(item => ({ subject_id: item.subjectId.trim(), member_role: item.memberRole }));
  if (members.some(item => !item.subject_id)) throw new Error("멤버 계정을 입력해 주세요.");
  if (!value.companyId) throw new Error("회사를 선택해 주세요.");
  return { purpose_type: value.purposeType, name: value.name.trim(), project_owner_subject_id: value.ownerSubjectId.trim(), project_manager_subject_id: value.managerSubjectId.trim(), initial_members: members, parent_project_id: null, nvt_project_id: value.nvtProjectId, company_id: value.companyId, start_date: value.startDate || null, end_date: value.endDate || null, currency: value.currency };
}

function stateLabel(value: ProjectApplicationState) { return ({ DRAFT: "작성 중", SUBMITTED: "결재 진행", APPROVED: "승인", REJECTED: "반려" } as const)[value]; }
function stateTone(value: ProjectApplicationState): "neutral" | "info" | "success" | "danger" { return value === "APPROVED" ? "success" : value === "REJECTED" ? "danger" : value === "SUBMITTED" ? "info" : "neutral"; }
function purposeLabel(value: ProjectApplicationPurpose) { return ({ D: "개발", M: "제조", S: "영업", O: "운영", I: "투자", G: "경영" } as const)[value]; }
function formatDateTime(value: string | null) { if (!value) return "-"; const date = new Date(value); return Number.isNaN(date.getTime()) ? "-" : new Intl.DateTimeFormat("ko-KR", { year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false }).format(date); }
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
