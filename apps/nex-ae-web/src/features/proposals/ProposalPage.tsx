import { useQuery } from "@tanstack/react-query";
import { FileCheck2, Paperclip, ReceiptText, RefreshCw, Save } from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import type {
  BusinessProposal,
  BusinessProposalApprovalPreview,
  BusinessProposalApprovalSelection,
  BusinessProposalClientPort,
  BusinessProposalState,
  ProposalRevisionCommand,
} from "../../app/api/businessProposalClientPort";
import type { SpendExecutionClientPort } from "../../app/api/spendExecutionClientPort";
import type { ProposalAttachmentClientPort } from "../../app/api/proposalAttachmentClientPort";
import { Button, EmptyState, Input, Select, Textarea } from "../../design-system/components";
import { DateOnlyInput } from "../../shared/date/DateOnlyInput";
import { MoneyInput } from "../../shared/money/MoneyInput";
import {
  canonicalizeStoredMoney,
  formatMoney,
  sumMoneyValues,
} from "../../shared/money/moneyPolicy";
import { BusinessJourney } from "../business/BusinessJourney";
import styles from "./ProposalPage.module.css";

const FILTERS: readonly { value: BusinessProposalState | "ALL"; label: string }[] = [
  { value: "ALL", label: "전체" },
  { value: "DRAFT", label: "초안" },
  { value: "SUBMITTED", label: "결재 중" },
  { value: "APPROVED", label: "승인" },
  { value: "REJECTED", label: "반려" },
  { value: "WITHDRAWN", label: "회수" },
];

export function ProposalPage({ client, spendExecutionClient = null, attachmentClient = null }: {
  readonly client: BusinessProposalClientPort | null;
  readonly spendExecutionClient?: SpendExecutionClientPort | null;
  readonly attachmentClient?: ProposalAttachmentClientPort | null;
}) {
  const [filter, setFilter] = useState<BusinessProposalState | "ALL">("ALL");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const proposals = useQuery({
    queryKey: ["business-proposals", client?.clientMode, filter],
    queryFn: () => client!.list(filter === "ALL" ? [] : [filter]),
    enabled: client !== null,
  });
  const items = proposals.data ?? [];

  useEffect(() => {
    if (!items.length) setSelectedId(null);
    else if (!selectedId || !items.some(item => item.proposal_id === selectedId)) {
      setSelectedId(items[0].proposal_id);
    }
  }, [items, selectedId]);

  return (
    <section className={styles.page} aria-labelledby="proposal-page-title">
      <header className={styles.header}>
        <div><p>업무 문서</p><h1 id="proposal-page-title">품의서</h1></div>
        <Button
          variant="secondary"
          size="sm"
          leadingIcon={<RefreshCw aria-hidden="true" size={16} />}
          onClick={() => void proposals.refetch()}
          disabled={!client || proposals.isFetching}
        >새로고침</Button>
      </header>
      <div className={styles.filters} role="group" aria-label="품의서 상태 필터">
        {FILTERS.map(item => (
          <button
            key={item.value}
            type="button"
            aria-pressed={filter === item.value}
            onClick={() => setFilter(item.value)}
          >{item.label}</button>
        ))}
      </div>
      {!client ? <div className={styles.notice} role="alert">품의서 서비스를 연결할 수 없습니다.</div>
        : proposals.isPending ? <div className={styles.notice} role="status">품의서를 불러오는 중입니다.</div>
        : proposals.isError ? <div className={styles.notice} role="alert">품의서를 불러오지 못했습니다.</div>
        : items.length === 0 ? (
          <EmptyState title="품의서가 없습니다" description="워크스페이스에서 품의서 초안을 작성하면 이곳에서 검토할 수 있습니다." />
        ) : (
          <div className={styles.workspace}>
            <ProposalList items={items} selectedId={selectedId} onSelect={setSelectedId} />
            {selectedId ? (
              <ProposalEditor
                key={selectedId}
                client={client}
                spendExecutionClient={spendExecutionClient}
                attachmentClient={attachmentClient}
                proposal={items.find(item => item.proposal_id === selectedId)!}
                onChanged={() => proposals.refetch().then(() => undefined)}
              />
            ) : null}
          </div>
        )}
    </section>
  );
}

function ProposalList({ items, selectedId, onSelect }: {
  readonly items: readonly BusinessProposal[];
  readonly selectedId: string | null;
  readonly onSelect: (id: string) => void;
}) {
  return <aside className={styles.list} aria-label="품의서 목록">
    <h2>내 품의서 <span>{items.length}건</span></h2>
    <ul>{items.map(item => <li key={item.proposal_id}>
      <button type="button" aria-pressed={item.proposal_id === selectedId} onClick={() => onSelect(item.proposal_id)}>
        <strong>{item.current_revision.title}</strong>
        <span>{item.current_revision.project_codes.join(", ") || "회사 공통"}</span>
        <small className={styles.money}>{stateLabel(item.state)} · {proposalMoney(item)}</small>
      </button>
    </li>)}</ul>
  </aside>;
}

function ProposalEditor({ client, spendExecutionClient, attachmentClient, proposal, onChanged }: {
  readonly client: BusinessProposalClientPort;
  readonly spendExecutionClient: SpendExecutionClientPort | null;
  readonly attachmentClient: ProposalAttachmentClientPort | null;
  readonly proposal: BusinessProposal;
  readonly onChanged: () => Promise<void>;
}) {
  const revision = proposal.current_revision;
  const [form, setForm] = useState(() => ({
    title: revision.title,
    content: proposalContent(revision.purpose, revision.business_justification),
    requestedAmount: revision.requested_amount,
    originalCurrency: revision.original_currency,
    validUntil: revision.valid_until?.slice(0, 10) ?? "",
  }));
  const [preview, setPreview] = useState<BusinessProposalApprovalPreview | null>(null);
  const [approvers, setApprovers] = useState<Record<number, string>>({});
  const [consenters, setConsenters] = useState<Record<number, string>>({});
  const [consentReasons, setConsentReasons] = useState<Record<number, string>>({});
  const [referenceSubjects, setReferenceSubjects] = useState("");
  const [pending, setPending] = useState<"save" | "preview" | "submit" | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [proposalFiles, setProposalFiles] = useState<readonly File[]>([]);
  const [spendPending, setSpendPending] = useState(false);
  const [spendMessage, setSpendMessage] = useState<string | null>(null);
  const [spendFile, setSpendFile] = useState<File | null>(null);
  const [spendForm, setSpendForm] = useState(() => ({
    executionDate: new Date().toISOString().slice(0, 10),
    sourceType: "CORPORATE_CARD",
    sourceRef: "",
    evidenceType: "CARD_RECEIPT",
    externalDocumentNo: "",
    allocations: Object.fromEntries(revision.project_ids.map((id, index) => [
      id,
      revision.project_ids.length === 1 && index === 0 ? revision.requested_amount : "",
    ])),
  }));
  const editable = proposal.state === "DRAFT" || proposal.state === "REJECTED";
  const selections = useMemo(() => preview?.required_stages.map(stage => ({
    stage_order: stage.stage_order,
    subject_id: approvers[stage.stage_order] ?? "",
  })) ?? [], [preview, approvers]);
  const approvalSelection = useMemo<BusinessProposalApprovalSelection>(() => ({
    selectedApprovers: selections,
    selectedConsents: preview?.lines.consent.flatMap(line => {
      const subjectId = consenters[line.line_order]?.trim();
      if (!subjectId) return [];
      return [{
        line_order: line.line_order,
        subject_id: subjectId,
        manual_change_reason: consentReasons[line.line_order]?.trim() ?? "",
      }];
    }) ?? [],
    selectedReferences: referenceSubjectIds(referenceSubjects).map(subjectId => ({
      subject_id: subjectId,
    })),
  }), [consentReasons, consenters, preview, referenceSubjects, selections]);
  const allSelected = selections.length > 0
    && selections.every(item => item.subject_id)
    && (approvalSelection.selectedConsents ?? []).every(item => item.manual_change_reason)
    && (approvalSelection.selectedReferences?.length ?? 0) <= 5;
  const allocationValues = revision.project_ids.map(id => spendForm.allocations[id] ?? "");
  const allocationTotal = sumMoneyValues(allocationValues, revision.original_currency);
  const approvedAmount = canonicalizeStoredMoney(
    revision.requested_amount,
    revision.original_currency,
  );
  const spendReady = proposal.state === "APPROVED"
    && proposal.approved_envelope_id !== null
    && spendExecutionClient !== null
    && spendFile !== null
    && allocationValues.every(value => {
      const normalized = canonicalizeStoredMoney(value, revision.original_currency);
      return normalized !== null && Number(normalized) > 0;
    })
    && allocationTotal === approvedAmount;

  function updateForm(next: typeof form) {
    setForm(next);
    setPreview(null);
    setApprovers({});
    setConsenters({});
    setConsentReasons({});
    setReferenceSubjects("");
    setConfirming(false);
  }

  async function save() {
    setPending("save"); setMessage(null); setPreview(null); setApprovers({});
    setConsenters({}); setConsentReasons({}); setReferenceSubjects("");
    try {
      const revisionId = crypto.randomUUID();
      const uploaded = proposalFiles.length > 0
        ? await uploadProposalFiles(
            attachmentClient,
            proposal.proposal_id,
            revisionId,
            proposalFiles,
          )
        : [];
      await client.revise(
        proposal.proposal_id,
        revisionCommand(proposal, form, revisionId, [
          ...revision.attachment_manifest,
          ...uploaded,
        ]),
      );
      setProposalFiles([]);
      setMessage("새 revision으로 저장했습니다.");
      await onChanged();
    } catch (error) { setMessage(errorMessage(error)); }
    finally { setPending(null); }
  }

  async function loadPreview() {
    setPending("preview"); setMessage(null);
    try {
      const loaded = await client.previewApproval(proposal.proposal_id, new Date().toISOString());
      setPreview(loaded);
      setApprovers(Object.fromEntries(loaded.required_stages.map(stage => [stage.stage_order, stage.candidates[0]?.subject_id ?? ""])));
      setConsenters({});
      setConsentReasons({});
      setReferenceSubjects("");
    } catch (error) { setMessage(errorMessage(error)); }
    finally { setPending(null); }
  }

  async function submit() {
    if (!preview || !allSelected) return;
    setPending("submit"); setMessage(null);
    try {
      await client.selectApprovalLine(proposal.proposal_id, { preview, selection: approvalSelection });
      await client.submit(proposal, preview, approvalSelection);
      setConfirming(false);
      setMessage("품의서를 상신했습니다.");
      await onChanged();
    } catch (error) { setMessage(errorMessage(error)); }
    finally { setPending(null); }
  }

  async function recordSpendEvidence() {
    if (!spendReady || !proposal.approved_envelope_id || !spendFile || !spendExecutionClient) return;
    setSpendPending(true); setSpendMessage(null);
    try {
      const receipt = await spendExecutionClient.recordEvidence({
        proposalId: proposal.proposal_id,
        envelopeId: proposal.approved_envelope_id,
        executionId: crypto.randomUUID(),
        executionDate: spendForm.executionDate,
        sourceType: spendForm.sourceType,
        sourceRef: spendForm.sourceRef.trim() || null,
        allocations: revision.project_ids.map((projectId, index) => ({
          projectId,
          projectCode: revision.project_codes[index],
          allocatedAmount: spendForm.allocations[projectId],
        })),
        evidenceId: crypto.randomUUID(),
        evidenceType: spendForm.evidenceType,
        sourceIdentity: null,
        externalDocumentNo: spendForm.externalDocumentNo.trim() || null,
        issueDate: spendForm.executionDate,
        file: spendFile,
      });
      setSpendMessage(
        `비용 집행과 증빙 검토를 완료했습니다${receipt.spendExecutionNo ? ` · ${receipt.spendExecutionNo}` : ""}. 전표 초안을 준비합니다.`,
      );
      await onChanged();
    } catch (error) { setSpendMessage(errorMessage(error)); }
    finally { setSpendPending(false); }
  }

  return <article className={styles.editor}>
    <div className={styles.editorHeader}>
      <div><span>{stateLabel(proposal.state)} · revision {proposal.current_revision_no}</span><h2>{revision.title}</h2></div>
      <span>{revision.project_codes.join(", ") || "회사 공통"}</span>
    </div>
    <BusinessJourney value={proposal.journey} />
    <section className={styles.approvalLine} aria-labelledby="approval-line-title">
      <div>
        <div>
          <h3 id="approval-line-title">결재선</h3>
          <span>작성자 제외 {preview?.lines.approval.length ?? 0}/{preview?.lines.limits.approval ?? 4}명</span>
        </div>
        {editable ? <Button variant="secondary" loading={pending === "preview"} onClick={() => void loadPreview()}>세 줄 미리보기</Button> : null}
      </div>
      {preview ? <>
        <p className={styles.approvalAmount}>{formatMoney(preview.normalized_amount_evidence.normalized_amount, preview.normalized_amount_evidence.functional_currency)} 기준</p>
        <div className={styles.lineEntries}>
          {preview.lines.approval.map(stage => <Select
            key={stage.line_order}
            label={`${stage.line_order}단계 · ${stage.position_type ?? "조직 결재"}`}
            value={approvers[stage.line_order] ?? ""}
            onChange={event => setApprovers({ ...approvers, [stage.line_order]: event.target.value })}
          >
            <option value="">결재자 선택</option>
            {stage.candidates.map(candidate => <option key={candidate.subject_id} value={candidate.subject_id}>{candidate.display_name}</option>)}
          </Select>)}
        </div>
      </> : <p className={styles.approvalHint}>미리보기를 실행하면 조직 계층과 금액 정책에 맞는 결재 단계가 표시됩니다.</p>}
    </section>
    <section className={styles.approvalLine} aria-labelledby="consent-line-title">
      <div><div><h3 id="consent-line-title">합의선</h3><span>{preview?.lines.consent.length ?? 0}/{preview?.lines.limits.consent ?? 5}명</span></div></div>
      {preview && preview.lines.consent.length > 0 ? <div className={styles.lineEntries}>{preview.lines.consent.map(item => <div key={item.line_order}>
        <Select
          label={`${item.line_order}단계 · ${item.authority_role ?? "지정 합의자"}`}
          value={consenters[item.line_order] ?? ""}
          onChange={event => setConsenters({ ...consenters, [item.line_order]: event.target.value })}
        >
          <option value="">역할 담당자 Pool에서 담당</option>
          {item.candidates.map(candidate => <option key={candidate.subject_id} value={candidate.subject_id}>{candidate.display_name} 직접 지정</option>)}
        </Select>
        {consenters[item.line_order] ? <Input
          label="직접 지정 사유"
          required
          value={consentReasons[item.line_order] ?? ""}
          onChange={event => setConsentReasons({ ...consentReasons, [item.line_order]: event.target.value })}
        /> : null}
        <small>{item.mandatory ? "필수" : "선택"} · {lineReasonLabel(item.reason_code)}</small>
      </div>)}</div> : <p className={styles.approvalHint}>{preview ? "이 문서에 필요한 합의자가 없습니다." : "미리보기 후 문서 정책에 따른 합의자가 표시됩니다."}</p>}
    </section>
    <section className={styles.approvalLine} aria-labelledby="reference-line-title">
      <div><div><h3 id="reference-line-title">참조선</h3><span>{referenceSubjectIds(referenceSubjects).length}/{preview?.lines.limits.reference ?? 5}명</span></div></div>
      {preview ? <>
        <Input
          label="참조자 계정 (쉼표로 구분, 최대 5명)"
          value={referenceSubjects}
          onChange={event => setReferenceSubjects(event.target.value)}
        />
        <p className={styles.approvalHint}>참조자는 비차단 알림만 받으며 승인 또는 반려 권한이 없습니다.</p>
      </> : <p className={styles.approvalHint}>참조자는 진행을 차단하지 않으며 결정 버튼이 제공되지 않습니다.</p>}
      {preview ? <>
        {!confirming ? <Button leadingIcon={<FileCheck2 aria-hidden="true" size={16} />} disabled={!allSelected} onClick={() => setConfirming(true)}>상신</Button> : (
          <div className={styles.confirm} role="alert"><p>현재 revision과 결재·합의·참조선을 잠그고 상신합니다.</p><div><Button variant="ghost" onClick={() => setConfirming(false)}>취소</Button><Button loading={pending === "submit"} onClick={() => void submit()}>상신 확인</Button></div></div>
        )}
      </> : null}
    </section>
    {proposal.state === "REJECTED" ? <section className={styles.rejection} aria-labelledby="proposal-rejection-title">
      <h3 id="proposal-rejection-title">반려 사유</h3>
      <p>{proposal.rejection_reason ?? "반려 사유를 확인할 수 없습니다."}</p>
    </section> : null}
    <div className={styles.formGrid}>
      <section className={styles.projectContext} aria-labelledby="proposal-project-title">
        <div><span>연결 Project</span><h3 id="proposal-project-title">{revision.project_codes.join(", ")}</h3></div>
        <p>이 품의와 이후 비용·전표는 표시된 Project에 귀속됩니다.</p>
      </section>
      <div className={styles.full}><Input label="제목" required value={form.title} disabled={!editable} onChange={event => updateForm({ ...form, title: event.target.value })} /></div>
      <div className={styles.termsRow}>
        <MoneyInput label="금액" required value={form.requestedAmount} currencyCode={form.originalCurrency} disabled={!editable} showHint={false} onValueChange={requestedAmount => updateForm({ ...form, requestedAmount })} onCurrencyChange={originalCurrency => updateForm({ ...form, originalCurrency })} />
        <DateOnlyInput label="유효 종료일" value={form.validUntil} disabled={!editable} onValueChange={validUntil => updateForm({ ...form, validUntil })} />
      </div>
      <div className={styles.full}><Textarea label="내용" required rows={8} value={form.content} disabled={!editable} onChange={event => updateForm({ ...form, content: event.target.value })} /></div>
      <section className={styles.attachments} aria-labelledby="proposal-attachments-title">
        <div><h3 id="proposal-attachments-title">첨부파일</h3><span>{revision.attachment_manifest.length + proposalFiles.length}개</span></div>
        {revision.attachment_manifest.length > 0 ? <ul>{revision.attachment_manifest.map((item, index) => {
          const identity = proposalAttachmentIdentity(item);
          return <li key={identity?.attachmentId ?? `${index}`}><Paperclip aria-hidden="true" size={15} />
            {identity && attachmentClient ? <a href={attachmentClient.contentRoute(identity.batchId, identity.attachmentId, { download: false })} target="_blank" rel="noreferrer">{identity.displayName}</a> : <span>{identity?.displayName ?? `첨부 ${index + 1}`}</span>}
          </li>;
        })}</ul> : null}
        {proposalFiles.length > 0 ? <ul>{proposalFiles.map(file => <li key={`${file.name}-${file.size}`}><Paperclip aria-hidden="true" size={15} /><span>{file.name}</span><small>저장 대기</small></li>)}</ul> : null}
        {editable ? <label className={styles.fileInput}>파일 추가<input aria-label="품의서 첨부파일" type="file" multiple onChange={event => setProposalFiles(Array.from(event.target.files ?? []))} /></label> : null}
      </section>
    </div>
    {proposal.state === "APPROVED" ? <section className={styles.spendReview} aria-labelledby="spend-review-title">
      <div className={styles.spendReviewHeader}>
        <div><h3 id="spend-review-title">비용 집행 및 증빙 검토</h3><p>승인된 품의 범위에서 실제 집행금액과 증빙을 확인합니다.</p></div>
        <strong>{formatMoney(revision.requested_amount, revision.original_currency)}</strong>
      </div>
      {!spendExecutionClient ? <p className={styles.spendWarning} role="alert">비용 집행 서비스를 연결할 수 없습니다.</p> : <>
        <div className={styles.spendGrid}>
          <DateOnlyInput label="집행일" required value={spendForm.executionDate} onValueChange={executionDate => setSpendForm({ ...spendForm, executionDate })} />
          <Select label="집행 수단" value={spendForm.sourceType} onChange={event => setSpendForm({ ...spendForm, sourceType: event.target.value })}>
            <option value="CORPORATE_CARD">법인카드</option><option value="BANK_TRANSFER">계좌이체</option><option value="CASH">현금</option><option value="OTHER">기타</option>
          </Select>
          <Select label="증빙 유형" value={spendForm.evidenceType} onChange={event => setSpendForm({ ...spendForm, evidenceType: event.target.value })}>
            <option value="CARD_RECEIPT">카드 영수증</option><option value="RECEIPT">영수증</option><option value="TAX_INVOICE">세금계산서</option><option value="CONTRACT">계약서</option><option value="OTHER">기타</option>
          </Select>
          <Input label="집행 참조" value={spendForm.sourceRef} onChange={event => setSpendForm({ ...spendForm, sourceRef: event.target.value })} />
          <Input label="증빙 문서번호" value={spendForm.externalDocumentNo} onChange={event => setSpendForm({ ...spendForm, externalDocumentNo: event.target.value })} />
        </div>
        <fieldset className={styles.allocations}>
          <legend>Project별 집행금액</legend>
          {revision.project_ids.map((projectId, index) => <MoneyInput
            key={projectId}
            label={revision.project_codes[index]}
            required
            value={spendForm.allocations[projectId] ?? ""}
            currencyCode={revision.original_currency}
            showHint={false}
            onValueChange={value => setSpendForm({ ...spendForm, allocations: { ...spendForm.allocations, [projectId]: value } })}
          />)}
          <p className={allocationTotal === approvedAmount ? styles.allocationValid : styles.spendWarning}>배분 합계 {allocationTotal === null ? "확인 필요" : formatMoney(allocationTotal, revision.original_currency)}</p>
        </fieldset>
        <label className={styles.fileInput}>증빙 파일<input aria-label="증빙 파일" type="file" required onChange={event => setSpendFile(event.target.files?.[0] ?? null)} /></label>
        <div className={styles.spendActions}><Button leadingIcon={<ReceiptText aria-hidden="true" size={16} />} loading={spendPending} disabled={!spendReady} onClick={() => void recordSpendEvidence()}>비용 집행 및 증빙 제출</Button></div>
      </>}
      {spendMessage ? <p className={styles.message} role="status">{spendMessage}</p> : null}
    </section> : null}
    {editable ? <div className={styles.actions}>
      <Button variant="secondary" leadingIcon={<Save aria-hidden="true" size={16} />} loading={pending === "save"} onClick={() => void save()}>revision 저장</Button>
    </div> : null}
    {message ? <p className={styles.message} role="status">{message}</p> : null}
  </article>;
}

function revisionCommand(proposal: BusinessProposal, form: {
  readonly title: string; readonly content: string;
  readonly requestedAmount: string; readonly originalCurrency: string; readonly validUntil: string;
}, revisionId: string, attachmentManifest: readonly Record<string, unknown>[]): ProposalRevisionCommand {
  const revision = proposal.current_revision;
  return {
    proposal_id: proposal.proposal_id,
    revision_id: revisionId,
    company_id: proposal.company_id,
    document_type: revision.document_type,
    work_code: revision.work_code,
    title: form.title,
    purpose: form.content,
    business_justification: form.content,
    transaction_type: revision.transaction_type,
    requested_amount: form.requestedAmount,
    original_currency: form.originalCurrency,
    valid_from: revision.valid_from,
    valid_until: form.validUntil ? new Date(`${form.validUntil}T23:59:59Z`).toISOString() : null,
    scope_type: revision.scope_type,
    project_ids: revision.project_ids,
    project_codes: revision.project_codes,
    attachment_manifest: attachmentManifest,
    expected_version: proposal.version,
    expected_revision: proposal.current_revision_no,
  };
}

function referenceSubjectIds(value: string): readonly string[] {
  return [...new Set(value.split(",").map(item => item.trim()).filter(Boolean))];
}

async function uploadProposalFiles(
  client: ProposalAttachmentClientPort | null,
  proposalId: string,
  revisionId: string,
  files: readonly File[],
): Promise<readonly Record<string, unknown>[]> {
  if (!client) throw new Error("품의서 첨부 서비스를 연결할 수 없습니다.");
  const batch = await client.createBatch({ conversationId: proposalId, interactionId: revisionId });
  for (const file of files) {
    await client.uploadItem(batch.attachment_batch_id, {
      attachmentId: crypto.randomUUID(),
      file,
    });
  }
  await client.finalizeBatch(batch.attachment_batch_id);
  const manifest = await client.lockBatch(batch.attachment_batch_id);
  return manifest.items.map(item => ({
    attachment_batch_id: manifest.attachment_batch_id,
    attachment_id: item.attachment_id,
    display_name: item.display_name,
    object_ref: item.object_ref,
    size: item.size_bytes,
    media_type: item.media_type,
    content_hash: `sha256:${item.content_sha256}`,
  }));
}

function proposalContent(purpose: string, justification: string) {
  const values = [purpose.trim(), justification.trim()].filter(Boolean);
  return values[0] === values[1] ? values[0] : values.join("\n\n");
}

function proposalAttachmentIdentity(value: Record<string, unknown>) {
  const batchId = typeof value.attachment_batch_id === "string" ? value.attachment_batch_id : null;
  const attachmentId = typeof value.attachment_id === "string" ? value.attachment_id : null;
  if (!batchId || !attachmentId) return null;
  return {
    batchId,
    attachmentId,
    displayName: typeof value.display_name === "string" ? value.display_name : "첨부 파일",
  };
}

function lineReasonLabel(reasonCode: string) {
  const labels: Record<string, string> = {
    ORGANIZATION_HIERARCHY: "조직 결재 정책",
    AMOUNT_THRESHOLD: "금액 기준",
    DOCUMENT_POLICY: "문서 정책",
    HR_CONSENT: "인사 합의",
    FINANCE_CONSENT: "재무 합의",
    MANUAL_REFERENCE: "수동 참조",
  };
  return labels[reasonCode] ?? "업무 정책";
}

function stateLabel(state: BusinessProposalState) { return ({ DRAFT: "초안", SUBMITTED: "결재 중", APPROVED: "승인", REJECTED: "반려", WITHDRAWN: "회수" } as const)[state]; }
function proposalMoney(proposal: BusinessProposal) { return formatMoney(proposal.current_revision.requested_amount, proposal.current_revision.original_currency); }
function errorMessage(error: unknown) { return error instanceof Error ? error.message : "요청을 처리하지 못했습니다."; }
