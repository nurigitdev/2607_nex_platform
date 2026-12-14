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
  ProjectBudgetIntentInput,
} from "../../app/api/projectApplicationClientPort";
import type { BusinessAccountCatalogClientPort } from "../../app/api/businessAccountCatalogClientPort";
import { useSession } from "../../app/providers/SessionProvider";
import { Button, EmptyState, Input, Select, StatusPill, Textarea } from "../../design-system/components";
import styles from "./ProjectApplicationPage.module.css";

interface MemberDraft {
  readonly rowId: string;
  readonly subjectId: string;
  readonly memberRole: ProjectApplicationMemberRole;
}

interface ReferenceDraft {
  readonly rowId: string;
  readonly subjectId: string;
}

interface BudgetLineDraft {
  readonly rowId: string;
  readonly accountCode: string;
  readonly amount: string;
  readonly rationale: string;
  readonly partitionIntent: "MOTHER_DIRECT" | "UNALLOCATED_POOL" | null;
}

interface BudgetDetailDraft {
  readonly application: ProjectApplication;
  readonly rationale: string;
  readonly lines: readonly BudgetLineDraft[];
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
  readonly references: readonly ReferenceDraft[];
  readonly sourceState: ProjectApplicationState | null;
  readonly rejectionReceipt: ProjectApplication["rejectionReceipt"];
  readonly companyId: string;
  readonly budgetMode: "ROUGH" | "ACCOUNT_DETAILED";
  readonly requestedPostingPolicy: "CHILD_ONLY" | "MOTHER_AND_CHILD" | null;
  readonly budgetRationale: string;
  readonly roughTotalAmount: string;
  readonly budgetLines: readonly BudgetLineDraft[];
}

export function ProjectApplicationPage({ client, accountCatalogClient = null }: { readonly client: ProjectApplicationClientPort | null; readonly accountCatalogClient?: BusinessAccountCatalogClientPort | null }) {
  const queryClient = useQueryClient();
  const { employeeId, sessionState } = useSession();
  const applicantAccount = employeeId || sessionState.subjectRef?.id || "";
  const canAdmitBudgetDetail = sessionState.scopes.includes("finance:budget:approve");
  const [stateFilter, setStateFilter] = useState<ProjectApplicationState | "ALL">("ALL");
  const [draft, setDraft] = useState<DraftState | null>(null);
  const [budgetDetail, setBudgetDetail] = useState<BudgetDetailDraft | null>(null);
  const applications = useQuery({
    queryKey: ["project-applications", client?.clientMode, stateFilter],
    queryFn: () => client!.list(stateFilter === "ALL" ? undefined : stateFilter),
    enabled: client !== null,
  });
  const budgetDetailReviews = useQuery({
    queryKey: ["project-applications", client?.clientMode, "budget-detail-review"],
    queryFn: () => client!.list(undefined, "BUDGET_DETAIL_REVIEW"),
    enabled: client !== null && canAdmitBudgetDetail,
  });
  const subjects = useQuery({
    queryKey: ["project-application-subjects", client?.clientMode],
    queryFn: () => client!.listSubjects(),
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
  const admitBudgetDetail = useMutation({
    mutationFn: (value: BudgetDetailDraft) => client!.admitBudgetDetail(
      value.application.projectRequestCode,
      detailedBudgetIntent(value),
    ),
    onSuccess: () => {
      setBudgetDetail(null);
      void queryClient.invalidateQueries({ queryKey: ["project-applications"] });
    },
  });
  const rows = useMemo(() => {
    const values = [...(applications.data ?? []), ...(budgetDetailReviews.data ?? [])];
    return values.filter((value, index) => values.findIndex(item => item.projectRequestCode === value.projectRequestCode) === index);
  }, [applications.data, budgetDetailReviews.data]);
  const canCreate = Boolean(client && subjects.data?.some(item => item.subjectId === applicantAccount));

  const startNew = () => setDraft(emptyDraft(applicantAccount, companies.data?.[0]?.companyId ?? ""));
  const error = save.error ?? submit.error ?? admitBudgetDetail.error;

  return (
    <section className={styles.page} aria-labelledby="project-applications-title">
      <header className={styles.header}>
        <div><p>Project</p><h1 id="project-applications-title">Project 신청</h1></div>
        <div className={styles.headerActions}>
          <Button variant="secondary" size="sm" leadingIcon={<RefreshCw aria-hidden="true" size={16} />} disabled={!client || applications.isFetching || budgetDetailReviews.isFetching} onClick={() => { void applications.refetch(); if (canAdmitBudgetDetail) void budgetDetailReviews.refetch(); }}>새로고침</Button>
          <Button size="sm" leadingIcon={<FilePlus2 aria-hidden="true" size={16} />} disabled={!canCreate} onClick={startNew}>신청서 작성</Button>
        </div>
      </header>

      {!client || applications.isError || budgetDetailReviews.isError || subjects.isError || companies.isError ? <div className={styles.notice} role="alert">Project 신청 기준정보를 불러오지 못했습니다.</div> : null}
      {client && (applications.isPending || subjects.isPending || companies.isPending) ? <div className={styles.notice} role="status">Project 신청 정보를 확인하고 있습니다.</div> : null}
      {client && !subjects.isPending && !subjects.isError && !canCreate ? <div className={styles.notice} role="alert">현재 사용자의 ACTIVE 조직 소속을 확인할 수 없습니다.</div> : null}
      {error ? <div className={styles.notice} role="alert">{error instanceof Error ? error.message : "요청을 처리하지 못했습니다."}</div> : null}

      {draft ? <DraftEditor
        accountCatalogClient={accountCatalogClient}
        applicant={applicantAccount}
        draft={draft}
        subjects={subjects.data ?? []}
        pending={save.isPending}
        onCancel={() => setDraft(null)}
        onChange={setDraft}
        onSave={() => save.mutate(draft)}
      /> : null}
      {budgetDetail ? <BudgetDetailAdmissionEditor
        accountCatalogClient={accountCatalogClient}
        value={budgetDetail}
        pending={admitBudgetDetail.isPending}
        onCancel={() => setBudgetDetail(null)}
        onChange={setBudgetDetail}
        onSubmit={() => admitBudgetDetail.mutate(budgetDetail)}
      /> : null}

      <div className={styles.filterBar}>
        <Select label="신청 상태" value={stateFilter} onChange={event => setStateFilter(event.target.value as ProjectApplicationState | "ALL")}>
          <option value="ALL">전체</option><option value="DRAFT">작성 중</option><option value="SUBMITTED">결재 진행</option><option value="APPROVED">승인</option><option value="REJECTED">반려</option>
        </Select>
        <span aria-live="polite">{rows.length}건</span>
      </div>
      {rows.length ? <div className={styles.tableFrame}><table className={styles.table}>
        <thead><tr><th>신청코드</th><th>Project</th><th>목적</th><th>PM</th><th>Project 승인</th><th>상신일</th><th>등록코드</th><th>Project 준비</th><th>예산 준비</th><th>비용 집행</th><th>작업</th></tr></thead>
        <tbody>{rows.map(item => <tr key={item.projectRequestCode}>
          <td><strong>{item.projectRequestCode}</strong></td><td>{item.name}</td><td>{purposeLabel(item.purposeType)}</td><td>{subjectDisplay(item.projectManagerSubjectId, subjects.data ?? [])}</td><td><StatusPill tone={stateTone(item.state)}>{stateLabel(item.state)}</StatusPill>{item.rejectionReceipt ? <div className={styles.rejection}><time>{formatDateTime(item.rejectionReceipt.rejectedAt)}</time><span>{item.rejectionReceipt.rejectionReason}</span></div> : null}</td><td>{formatDateTime(item.submittedAt)}</td><td>{item.approvedProjectCode ?? "-"}</td><td>{projectReadinessProjection(item)}</td><td>{budgetReadinessProjection(item)}</td><td>{spendingAuthorityProjection(item)}</td>
          <td><div className={styles.rowActions}>{item.state === "DRAFT" ? <><Button size="sm" variant="secondary" onClick={() => setDraft(toDraft(item))}>수정</Button><Button size="sm" leadingIcon={<Send aria-hidden="true" size={15} />} disabled={submit.isPending} onClick={() => submit.mutate(item)}>결재 상신</Button></> : item.state === "REJECTED" ? <Button size="sm" variant="secondary" onClick={() => setDraft(toDraft(item))}>보완</Button> : <><Button size="sm" variant="secondary" onClick={() => setDraft(toDraft(item))}>보기</Button>{item.state === "SUBMITTED" ? <Button size="sm" leadingIcon={<Send aria-hidden="true" size={15} />} disabled={submit.isPending} onClick={() => submit.mutate(item)}>결재 요청 재시도</Button> : null}{canAdmitBudgetDetail && item.state === "APPROVED" && item.handoffReadiness?.budgetReadiness === "BUDGET_DETAIL_REQUIRED" ? <Button size="sm" onClick={() => setBudgetDetail({ application: item, rationale: "", lines: [emptyBudgetLine(defaultPartitionIntent(item.budgetIntent?.requested_posting_policy ?? null))] })}>상세 예산 입력</Button> : null}</>}</div></td>
        </tr>)}</tbody>
      </table></div> : !applications.isPending ? <EmptyState title="Project 신청이 없습니다" description="신청서를 작성하면 진행 상태가 여기에 표시됩니다." /> : null}
    </section>
  );
}

function BudgetDetailAdmissionEditor({ accountCatalogClient, value, pending, onCancel, onChange, onSubmit }: {
  readonly accountCatalogClient: BusinessAccountCatalogClientPort | null;
  readonly value: BudgetDetailDraft;
  readonly pending: boolean;
  readonly onCancel: () => void;
  readonly onChange: (value: BudgetDetailDraft) => void;
  readonly onSubmit: () => void;
}) {
  const application = value.application;
  const accountCatalog = useQuery({
    queryKey: ["project-budget-detail-account-catalog", accountCatalogClient?.clientMode, application.companyId, application.startDate, application.currency],
    queryFn: () => accountCatalogClient!.get({ companyId: application.companyId, effectiveOn: application.startDate!, transactionCurrency: application.currency }),
    enabled: Boolean(accountCatalogClient && application.startDate),
  });
  const updateLine = (rowId: string, patch: Partial<BudgetLineDraft>) => onChange({ ...value, lines: value.lines.map(line => line.rowId === rowId ? { ...line, ...patch } : line) });
  const total = value.lines.reduce((sum, line) => sum + decimalValue(line.amount), 0);
  return <form className={styles.editor} onSubmit={event => { event.preventDefault(); onSubmit(); }}>
    <header className={styles.editorHeader}><div><p>{application.projectRequestCode} · {application.approvedProjectCode}</p><h2>초기 상세 예산 입력</h2></div><div className={styles.headerActions}><Button type="button" size="sm" variant="ghost" onClick={onCancel}>닫기</Button><Button type="submit" size="sm" disabled={pending || accountCatalog.isPending}>{pending ? "승격 중" : "상세 예산 확정"}</Button></div></header>
    <div className={styles.notice} role="status">승인된 개략 예산 한도 안에서 계정과목별 금액을 입력합니다. 확정 이력은 변경할 수 없습니다.</div>
    <div className={styles.formGrid}><Input label="Project Code" value={application.approvedProjectCode ?? ""} readOnly /><Input label="승인된 개략 예산" value={formatProjectedBudget(application.budgetIntent)} readOnly /></div>
    <Textarea label="상세 예산 산정 근거" rows={3} value={value.rationale} required maxLength={1000} onChange={event => onChange({ ...value, rationale: event.target.value })} />
    {accountCatalog.isError ? <div className={styles.notice} role="alert">승인된 회사·기간·통화 기준의 계정과목을 불러오지 못했습니다.</div> : null}
    <div className={styles.budgetLines}>{value.lines.map((line, index) => <div className={styles.budgetLine} key={line.rowId}>
      <Select label={`상세 계정과목 ${index + 1}`} value={line.accountCode} required disabled={accountCatalog.isPending} onChange={event => updateLine(line.rowId, { accountCode: event.target.value })}><option value="" disabled>계정과목 선택</option>{(accountCatalog.data?.accounts ?? []).map(account => <option key={account.account_code} value={account.account_code}>{account.account_code} · {account.account_name}</option>)}</Select>
      <Input label={`상세 금액 (${application.currency})`} value={line.amount} inputMode="decimal" required onChange={event => updateLine(line.rowId, { amount: event.target.value })} />
      {application.budgetIntent?.requested_posting_policy ? <Select label={`상세 예산 사용처 ${index + 1}`} value={line.partitionIntent ?? defaultPartitionIntent(application.budgetIntent.requested_posting_policy) ?? ""} required disabled={application.budgetIntent.requested_posting_policy === "CHILD_ONLY"} onChange={event => updateLine(line.rowId, { partitionIntent: event.target.value as BudgetLineDraft["partitionIntent"] })}>
        {application.budgetIntent.requested_posting_policy === "MOTHER_AND_CHILD" ? <option value="MOTHER_DIRECT">Mother Project 직접 집행</option> : null}
        <option value="UNALLOCATED_POOL">자 Project 배정 대기</option>
      </Select> : null}
      <Input label="상세 라인 근거" value={line.rationale} required onChange={event => updateLine(line.rowId, { rationale: event.target.value })} />
      <Button type="button" variant="ghost" size="sm" leadingIcon={<Trash2 aria-hidden="true" size={15} />} disabled={value.lines.length === 1} onClick={() => onChange({ ...value, lines: value.lines.filter(item => item.rowId !== line.rowId) })}>삭제</Button>
    </div>)}</div>
    <div className={styles.headerActions}><Button type="button" size="sm" variant="secondary" leadingIcon={<Plus aria-hidden="true" size={15} />} onClick={() => onChange({ ...value, lines: [...value.lines, emptyBudgetLine(defaultPartitionIntent(application.budgetIntent?.requested_posting_policy ?? null))] })}>계정과목 추가</Button><strong>합계 {formatAmount(total, application.currency)}</strong></div>
  </form>;
}

function DraftEditor({ accountCatalogClient, applicant, draft, subjects, pending, onCancel, onChange, onSave }: {
  readonly accountCatalogClient: BusinessAccountCatalogClientPort | null;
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
  const updateReference = (rowId: string, subjectId: string) => update("references", draft.references.map(reference => reference.rowId === rowId ? { ...reference, subjectId } : reference));
  const effectiveOn = wireDateForQuery(draft.startDate);
  const accountCatalog = useQuery({
    queryKey: ["project-budget-account-catalog", accountCatalogClient?.clientMode, draft.companyId, effectiveOn, draft.currency],
    queryFn: () => accountCatalogClient!.get({ companyId: draft.companyId, effectiveOn, transactionCurrency: draft.currency }),
    enabled: Boolean(accountCatalogClient && draft.budgetMode === "ACCOUNT_DETAILED" && draft.companyId && effectiveOn),
  });
  const updateBudgetLine = (rowId: string, patch: Partial<BudgetLineDraft>) => update("budgetLines", draft.budgetLines.map(line => line.rowId === rowId ? { ...line, ...patch } : line));
  const detailedTotal = draft.budgetLines.reduce((sum, line) => sum + decimalValue(line.amount), 0);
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
    <section className={styles.budget} aria-labelledby="project-budget-editor-title">
      <header><div><p>초기 예산</p><h3 id="project-budget-editor-title">Project 예산 계획</h3></div><span>{draft.budgetMode === "ROUGH" ? "개략 예산" : `${draft.budgetLines.length}개 계정 · ${formatAmount(detailedTotal, draft.currency)}`}</span></header>
      <div className={styles.formGrid}>
        <Select label="예산 작성 방식" value={draft.budgetMode} disabled={readOnly} onChange={event => update("budgetMode", event.target.value as DraftState["budgetMode"])}>
          <option value="ROUGH">개략 총액</option>
          <option value="ACCOUNT_DETAILED">계정과목별 상세</option>
        </Select>
        {draft.budgetMode === "ROUGH" ? <Input label={`예산 총액 (${draft.currency})`} value={draft.roughTotalAmount} inputMode="decimal" required readOnly={readOnly} onChange={event => update("roughTotalAmount", event.target.value)} /> : null}
      </div>
      <Textarea label="예산 산정 근거" rows={3} value={draft.budgetRationale} required disabled={readOnly} maxLength={1000} onChange={event => update("budgetRationale", event.target.value)} />
      <Select label="예산 집행 정책" value={draft.requestedPostingPolicy ?? "PROJECT_DEFAULT"} disabled={readOnly} onChange={event => {
        const policy = event.target.value === "PROJECT_DEFAULT" ? null : event.target.value as DraftState["requestedPostingPolicy"];
        onChange({
          ...draft,
          requestedPostingPolicy: policy,
          budgetLines: draft.budgetLines.map(line => ({ ...line, partitionIntent: defaultPartitionIntent(policy) })),
        });
      }}>
        <option value="PROJECT_DEFAULT">일반 Project · 현재 연간 정책 적용</option>
        <option value="CHILD_ONLY">연간 Mother · 자 Project에서만 집행</option>
        <option value="MOTHER_AND_CHILD">연간 Mother · Mother와 자 Project에서 집행</option>
      </Select>
      {draft.budgetMode === "ACCOUNT_DETAILED" ? <>
        {accountCatalog.isError ? <div className={styles.notice} role="alert">회사·시작일·통화 기준의 계정과목을 불러오지 못했습니다.</div> : null}
        <div className={styles.budgetLines}>
          {draft.budgetLines.map((line, index) => <div className={styles.budgetLine} key={line.rowId}>
            <Select label={`계정과목 ${index + 1}`} value={line.accountCode} required disabled={readOnly || accountCatalog.isPending} onChange={event => updateBudgetLine(line.rowId, { accountCode: event.target.value })}>
              <option value="" disabled>계정과목 선택</option>
              {(accountCatalog.data?.accounts ?? []).map(account => <option key={account.account_code} value={account.account_code}>{account.account_code} · {account.account_name}</option>)}
            </Select>
            <Input label={`금액 (${draft.currency})`} value={line.amount} inputMode="decimal" required readOnly={readOnly} onChange={event => updateBudgetLine(line.rowId, { amount: event.target.value })} />
            {draft.requestedPostingPolicy ? <Select label={`예산 사용처 ${index + 1}`} value={line.partitionIntent ?? defaultPartitionIntent(draft.requestedPostingPolicy) ?? ""} required disabled={readOnly || draft.requestedPostingPolicy === "CHILD_ONLY"} onChange={event => updateBudgetLine(line.rowId, { partitionIntent: event.target.value as BudgetLineDraft["partitionIntent"] })}>
              {draft.requestedPostingPolicy === "MOTHER_AND_CHILD" ? <option value="MOTHER_DIRECT">Mother Project 직접 집행</option> : null}
              <option value="UNALLOCATED_POOL">자 Project 배정 대기</option>
            </Select> : null}
            <Input label="라인 근거" value={line.rationale} required readOnly={readOnly} onChange={event => updateBudgetLine(line.rowId, { rationale: event.target.value })} />
            {!readOnly ? <Button type="button" variant="ghost" size="sm" leadingIcon={<Trash2 aria-hidden="true" size={15} />} onClick={() => update("budgetLines", draft.budgetLines.filter(item => item.rowId !== line.rowId))}>삭제</Button> : null}
          </div>)}
        </div>
        {!readOnly ? <Button type="button" size="sm" variant="secondary" leadingIcon={<Plus aria-hidden="true" size={15} />} onClick={() => update("budgetLines", [...draft.budgetLines, emptyBudgetLine(defaultPartitionIntent(draft.requestedPostingPolicy))])}>계정과목 추가</Button> : null}
      </> : null}
      <small className={styles.budgetHint}>{draft.budgetMode === "ROUGH" ? "Project 승인 후에도 계정과목별 상세 예산이 승인되기 전에는 비용을 집행할 수 없습니다." : "Project 심의위원회가 이 계정과목별 예산을 Project와 함께 승인합니다."}</small>
    </section>
    <section className={styles.members} aria-labelledby="project-member-editor-title"><header><div><p>초기 멤버</p><h3 id="project-member-editor-title">Project 멤버</h3></div>{!readOnly ? <Button type="button" size="sm" variant="secondary" leadingIcon={<Plus aria-hidden="true" size={15} />} onClick={() => update("members", [...draft.members, { rowId: crypto.randomUUID(), subjectId: "", memberRole: "MEMBER" }])}>멤버 추가</Button> : null}</header>
      {draft.members.map(member => <div className={styles.memberRow} key={member.rowId}><Select label="사용자" value={member.subjectId} required disabled={readOnly} onChange={event => updateMember(member.rowId, { subjectId: event.target.value })}><option value="" disabled>멤버 선택</option>{subjects.map(item => <option key={item.subjectId} value={item.subjectId}>{subjectLabel(item)}</option>)}</Select><Select label="역할" value={member.memberRole} disabled={readOnly} onChange={event => updateMember(member.rowId, { memberRole: event.target.value as ProjectApplicationMemberRole })}><option value="MEMBER">Member</option><option value="VIEWER">Viewer</option></Select>{!readOnly ? <Button type="button" variant="ghost" size="sm" leadingIcon={<Trash2 aria-hidden="true" size={15} />} onClick={() => update("members", draft.members.filter(item => item.rowId !== member.rowId))}>삭제</Button> : null}</div>)}
      {!draft.members.length ? <p className={styles.emptyMembers}>추가 멤버가 없습니다. Owner와 PM은 자동으로 포함됩니다.</p> : null}
    </section>
    <section className={styles.members} aria-labelledby="project-reference-editor-title"><header><div><p>비차단 알림</p><h3 id="project-reference-editor-title">참조자</h3></div>{!readOnly ? <Button type="button" size="sm" variant="secondary" leadingIcon={<Plus aria-hidden="true" size={15} />} disabled={draft.references.length >= 5} onClick={() => update("references", [...draft.references, { rowId: crypto.randomUUID(), subjectId: "" }])}>참조자 추가</Button> : null}</header>
      {draft.references.map((reference, index) => <div className={styles.memberRow} key={reference.rowId}><Select label={`참조자 ${index + 1}`} value={reference.subjectId} required disabled={readOnly} onChange={event => updateReference(reference.rowId, event.target.value)}><option value="" disabled>참조자 선택</option>{subjects.filter(item => item.subjectId !== applicant).map(item => <option key={item.subjectId} value={item.subjectId}>{subjectLabel(item)}</option>)}</Select>{!readOnly ? <Button type="button" variant="ghost" size="sm" leadingIcon={<Trash2 aria-hidden="true" size={15} />} onClick={() => update("references", draft.references.filter(item => item.rowId !== reference.rowId))}>삭제</Button> : null}</div>)}
      {!draft.references.length ? <p className={styles.emptyMembers}>참조자는 승인 순서를 차단하지 않으며 신청 revision과 함께 고정됩니다.</p> : null}
    </section>
  </form>;
}

function emptyDraft(applicant: string, companyId: string): DraftState {
  return { projectRequestCode: null, expectedVersion: null, purposeType: "D", name: "", managerSubjectId: applicant, startDate: "", endDate: "", currency: "KRW", overview: "", attachmentManifest: null, pendingFiles: [], members: [], references: [], sourceState: null, rejectionReceipt: null, companyId, budgetMode: "ROUGH", requestedPostingPolicy: null, budgetRationale: "", roughTotalAmount: "0", budgetLines: [] };
}

function toDraft(value: ProjectApplication): DraftState {
  const intent = value.budgetIntent;
  return { projectRequestCode: value.projectRequestCode, expectedVersion: ["DRAFT", "REJECTED"].includes(value.state) ? value.version : null, purposeType: value.purposeType, name: value.name, managerSubjectId: value.projectManagerSubjectId, startDate: displayDate(value.startDate), endDate: displayDate(value.endDate), currency: value.currency, overview: value.overview, attachmentManifest: value.attachmentManifest, pendingFiles: [], members: value.initialMembers.filter(item => !((item.subjectId === value.projectOwnerSubjectId && item.memberRole === "OWNER") || (item.subjectId === value.projectManagerSubjectId && item.memberRole === "MANAGER"))).map(item => ({ rowId: crypto.randomUUID(), subjectId: item.subjectId, memberRole: item.memberRole })), references: (value.referenceSubjectIds ?? []).map(subjectId => ({ rowId: crypto.randomUUID(), subjectId })), sourceState: value.state, rejectionReceipt: value.rejectionReceipt, companyId: value.companyId, budgetMode: intent?.mode ?? "ROUGH", requestedPostingPolicy: intent?.requested_posting_policy ?? null, budgetRationale: intent?.rationale ?? "", roughTotalAmount: intent?.rough?.total_amount ?? "0", budgetLines: intent?.account_lines.map(line => ({ rowId: crypto.randomUUID(), accountCode: line.account_code, amount: line.amount, rationale: line.rationale, partitionIntent: line.partition_intent })) ?? [] };
}

function draftInput(value: DraftState): ProjectApplicationDraftInput {
  const startDate = wireDate(value.startDate);
  const endDate = wireDate(value.endDate);
  if (endDate && startDate && endDate < startDate) throw new Error("종료일은 시작일보다 빠를 수 없습니다.");
  const members = value.members.map(item => ({ subject_id: item.subjectId.trim(), member_role: item.memberRole }));
  if (members.some(item => !item.subject_id)) throw new Error("멤버 계정을 입력해 주세요.");
  if (!startDate) throw new Error("Project 시작일을 입력해 주세요.");
  const referenceSubjectIds = value.references.map(item => item.subjectId.trim());
  if (referenceSubjectIds.some(item => !item)) throw new Error("참조자 계정을 선택해 주세요.");
  if (new Set(referenceSubjectIds).size !== referenceSubjectIds.length) throw new Error("동일 참조자는 한 번만 선택할 수 있습니다.");
  const budgetIntent = projectBudgetIntentInput(value, startDate, endDate);
  return { purpose_type: value.purposeType, name: value.name.trim(), project_manager_subject_id: value.managerSubjectId.trim(), initial_members: members, reference_subject_ids: referenceSubjectIds, start_date: startDate, end_date: endDate, currency: value.currency, overview: value.overview.trim(), attachment_manifest: value.attachmentManifest, budget_intent: budgetIntent };
}

function projectBudgetIntentInput(value: DraftState, startDate: string, endDate: string | null): ProjectBudgetIntentInput {
  const rationale = value.budgetRationale.trim();
  if (!rationale) throw new Error("예산 산정 근거를 입력해 주세요.");
  const effectiveUntil = fiscalPeriodEnd(startDate, endDate);
  const base = {
    schema_version: "eos_project_budget_intent.v1" as const,
    requested_posting_policy: value.requestedPostingPolicy,
    fiscal_year: Number(startDate.slice(0, 4)),
    effective_from: startDate,
    effective_until: effectiveUntil,
    rationale,
  };
  if (value.budgetMode === "ROUGH") {
    return { ...base, mode: "ROUGH", rough: { currency: value.currency, total_amount: canonicalAmount(value.roughTotalAmount, true) }, account_lines: [] };
  }
  if (!value.budgetLines.length) throw new Error("상세 예산 계정과목을 하나 이상 추가해 주세요.");
  const seen = new Set<string>();
  const accountLines = value.budgetLines.map((line, index) => {
    const accountCode = line.accountCode.trim();
    const lineRationale = line.rationale.trim();
    if (!accountCode || !lineRationale) throw new Error("모든 예산 라인의 계정과목과 근거를 입력해 주세요.");
    if (seen.has(accountCode)) throw new Error("동일 계정과목은 한 번만 입력할 수 있습니다.");
    seen.add(accountCode);
    const partitionIntent = value.requestedPostingPolicy === null ? null : line.partitionIntent ?? defaultPartitionIntent(value.requestedPostingPolicy);
    if (partitionIntent === "MOTHER_DIRECT" && value.requestedPostingPolicy !== "MOTHER_AND_CHILD") throw new Error("Mother Project 직접 집행은 해당 집행 정책에서만 선택할 수 있습니다.");
    return { line_no: index + 1, account_code: accountCode, currency: value.currency, amount: canonicalAmount(line.amount, false), partition_intent: partitionIntent, effective_from: startDate, effective_until: effectiveUntil, rationale: lineRationale };
  });
  return { ...base, mode: "ACCOUNT_DETAILED", rough: null, account_lines: accountLines };
}

function detailedBudgetIntent(value: BudgetDetailDraft): ProjectBudgetIntentInput {
  const application = value.application;
  if (!application.startDate) throw new Error("승인된 Project 시작일을 확인할 수 없습니다.");
  const effectiveFrom = application.startDate;
  const effectiveUntil = application.budgetIntent?.effective_until ?? fiscalPeriodEnd(effectiveFrom, application.endDate);
  const rationale = value.rationale.trim();
  if (!rationale) throw new Error("상세 예산 산정 근거를 입력해 주세요.");
  if (!value.lines.length) throw new Error("상세 예산 계정과목을 하나 이상 추가해 주세요.");
  const seen = new Set<string>();
  const accountLines = value.lines.map((line, index) => {
    const accountCode = line.accountCode.trim();
    const lineRationale = line.rationale.trim();
    if (!accountCode || !lineRationale) throw new Error("모든 상세 예산 라인의 계정과목과 근거를 입력해 주세요.");
    if (seen.has(accountCode)) throw new Error("동일 계정과목은 한 번만 입력할 수 있습니다.");
    seen.add(accountCode);
    return {
      line_no: index + 1,
      account_code: accountCode,
      currency: application.currency,
      amount: canonicalAmount(line.amount, false),
      partition_intent: line.partitionIntent,
      effective_from: effectiveFrom,
      effective_until: effectiveUntil,
      rationale: lineRationale,
    };
  });
  return {
    schema_version: "eos_project_budget_intent.v1",
    mode: "ACCOUNT_DETAILED",
    requested_posting_policy: application.budgetIntent?.requested_posting_policy ?? null,
    fiscal_year: application.budgetIntent?.fiscal_year ?? Number(effectiveFrom.slice(0, 4)),
    effective_from: effectiveFrom,
    effective_until: effectiveUntil,
    rationale,
    rough: null,
    account_lines: accountLines,
  };
}

function emptyBudgetLine(partitionIntent: BudgetLineDraft["partitionIntent"] = null): BudgetLineDraft { return { rowId: crypto.randomUUID(), accountCode: "", amount: "", rationale: "", partitionIntent }; }
function defaultPartitionIntent(policy: DraftState["requestedPostingPolicy"]): BudgetLineDraft["partitionIntent"] { return policy === "MOTHER_AND_CHILD" ? "MOTHER_DIRECT" : policy === "CHILD_ONLY" ? "UNALLOCATED_POOL" : null; }
function fiscalPeriodEnd(startDate: string, projectEndDate: string | null) { if (!projectEndDate) return null; const fiscalEnd = `${startDate.slice(0, 4)}-12-31`; return projectEndDate < fiscalEnd ? projectEndDate : fiscalEnd; }
function canonicalAmount(value: string, allowZero: boolean) { const normalized = value.trim().replaceAll(",", ""); if (!/^\d{1,16}(?:\.\d{1,4})?$/.test(normalized)) throw new Error("예산 금액은 소수점 4자리 이내의 숫자로 입력해 주세요."); const amount = Number(normalized); if (!Number.isFinite(amount) || (allowZero ? amount < 0 : amount <= 0)) throw new Error(allowZero ? "예산 총액은 0 이상이어야 합니다." : "상세 예산 금액은 0보다 커야 합니다."); return amount.toFixed(4); }
function decimalValue(value: string) { const amount = Number(value.replaceAll(",", "")); return Number.isFinite(amount) ? amount : 0; }
function formatAmount(value: number, currency: string) { return new Intl.NumberFormat("ko-KR", { style: "currency", currency, maximumFractionDigits: ["KRW", "JPY", "VND"].includes(currency) ? 0 : 2 }).format(value); }
function formatProjectedBudget(value: ProjectApplication["budgetIntent"]) { return value?.rough ? formatAmount(Number(value.rough.total_amount), value.rough.currency) : "-"; }
function wireDateForQuery(value: string) { return /^\d{4}\/\d{2}\/\d{2}$/.test(value.trim()) ? value.trim().replaceAll("/", "-") : ""; }

function subjectLabel(value: ProjectApplicationSubjectReference) { return `${value.accountId} · ${value.displayName} · ${value.departmentName}`; }
function subjectDisplay(subjectId: string, subjects: readonly ProjectApplicationSubjectReference[]) { const found = subjects.find(item => item.subjectId === subjectId); return found ? subjectLabel(found) : subjectId; }
function displayDate(value: string | null) { return value ? value.replaceAll("-", "/") : ""; }
function wireDate(value: string) { const normalized = value.trim(); if (!normalized) return null; if (!/^\d{4}\/\d{2}\/\d{2}$/.test(normalized)) throw new Error("날짜는 YYYY/MM/DD 형식으로 입력해 주세요."); return normalized.replaceAll("/", "-"); }
function formatBytes(value: number) { return value < 1024 ? `${value} B` : value < 1024 * 1024 ? `${(value / 1024).toFixed(1)} KB` : `${(value / (1024 * 1024)).toFixed(1)} MB`; }

function stateLabel(value: ProjectApplicationState) { return ({ DRAFT: "작성 중", SUBMITTED: "결재 진행", APPROVED: "승인", REJECTED: "반려" } as const)[value]; }
function stateTone(value: ProjectApplicationState): "neutral" | "info" | "success" | "danger" { return value === "APPROVED" ? "success" : value === "REJECTED" ? "danger" : value === "SUBMITTED" ? "info" : "neutral"; }
function purposeLabel(value: ProjectApplicationPurpose) { return ({ D: "개발", M: "제조", S: "영업", O: "운영", I: "투자", G: "경영" } as const)[value]; }
function formatDateTime(value: string | null) { if (!value) return "-"; const date = new Date(value); if (Number.isNaN(date.getTime())) return "-"; const parts = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Seoul", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false }).formatToParts(date); const part = (type: Intl.DateTimeFormatPartTypes) => parts.find(item => item.type === type)?.value ?? ""; return `${part("year")}/${part("month")}/${part("day")} ${part("hour")}:${part("minute")}:${part("second")}`; }
function projectReadinessProjection(value: ProjectApplication) {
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
function budgetReadinessProjection(value: ProjectApplication) {
  const readiness = value.handoffReadiness;
  if (!readiness) return "-";
  const labels = { LEGACY_NOT_DECLARED: "기존 Project", BUDGET_DETAIL_REQUIRED: "상세 필요", INITIAL_FINALIZATION_PENDING: "승격 중", BUDGET_APPROVED: "승인", BUDGET_AMENDMENT_PENDING: "변경 결재 중", BUDGET_BLOCKED: "차단" } as const;
  const tone = readiness.budgetReadiness === "BUDGET_APPROVED" ? "success" : readiness.budgetReadiness === "BUDGET_BLOCKED" ? "danger" : "info";
  return <span title={readiness.budgetBlockReason ?? undefined}><StatusPill tone={tone}>{labels[readiness.budgetReadiness]}</StatusPill></span>;
}
function spendingAuthorityProjection(value: ProjectApplication) {
  const authority = value.handoffReadiness?.spendingAuthority;
  if (!authority) return "-";
  return <StatusPill tone={authority === "AVAILABLE" ? "success" : "neutral"}>{authority === "AVAILABLE" ? "가능" : "차단"}</StatusPill>;
}
