import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, Download, ExternalLink, Paperclip, Plus, RefreshCw, Save, Send } from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import type {
  BusinessAccountCatalogClientPort,
  BusinessAccountOption,
} from "../../app/api/businessAccountCatalogClientPort";
import type { BusinessProposalClientPort } from "../../app/api/businessProposalClientPort";
import type {
  BusinessVoucherClientPort,
  BusinessVoucherDraft,
  BusinessVoucherLine,
} from "../../app/api/businessVoucherClientPort";
import { Button, EmptyState, Input, Select } from "../../design-system/components";
import { DateOnlyInput } from "../../shared/date/DateOnlyInput";
import { MoneyInput } from "../../shared/money/MoneyInput";
import { formatMoney, formatMoneyNumber, sumMoneyValues } from "../../shared/money/moneyPolicy";
import { BusinessJourney } from "../business/BusinessJourney";
import styles from "./VoucherDraftPage.module.css";

export function VoucherDraftPage({
  accountCatalogClient,
  client,
  proposalClient,
}: {
  readonly accountCatalogClient: BusinessAccountCatalogClientPort | null;
  readonly client: BusinessVoucherClientPort | null;
  readonly proposalClient: BusinessProposalClientPort | null;
}) {
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const drafts = useQuery({
    queryKey: ["business-voucher-drafts", client?.clientMode],
    queryFn: () => client!.list(),
    enabled: client !== null,
  });
  const approved = useQuery({
    queryKey: ["approved-business-proposals", proposalClient?.clientMode],
    queryFn: () => proposalClient!.list(["APPROVED"]),
    enabled: proposalClient !== null,
  });
  const items = drafts.data ?? [];

  useEffect(() => {
    if (!items.length) setSelectedId(null);
    else if (!selectedId || !items.some(item => item.candidate_id === selectedId)) {
      setSelectedId(items[0].candidate_id);
    }
  }, [items, selectedId]);

  return <section className={styles.page} aria-labelledby="voucher-draft-title">
    <header className={styles.header}>
      <div><p>회계 업무</p><h1 id="voucher-draft-title">전표 검토</h1></div>
      <div className={styles.headerActions}>
        <Button variant="secondary" size="sm" leadingIcon={<RefreshCw aria-hidden="true" size={16} />} onClick={() => void drafts.refetch()}>새로고침</Button>
        <Button size="sm" leadingIcon={<Plus aria-hidden="true" size={16} />} onClick={() => setCreating(true)}>전표 초안</Button>
      </div>
    </header>
    {!client ? <p className={styles.notice} role="alert">전표 서비스를 연결할 수 없습니다.</p>
      : creating ? <CreateDraft
        accountCatalogClient={accountCatalogClient}
        client={client}
        proposals={approved.data ?? []}
        onCancel={() => setCreating(false)}
        onCreated={async draft => {
          setCreating(false); setSelectedId(draft.candidate_id); await drafts.refetch();
        }}
      />
      : drafts.isPending ? <p className={styles.notice}>전표를 불러오는 중입니다.</p>
      : items.length === 0 ? <EmptyState title="전표 초안이 없습니다" description="승인된 품의서를 선택해 실제 지출 증빙 기반 전표를 작성할 수 있습니다." />
      : <div className={styles.workspace}>
        <aside className={styles.list} aria-label="전표 초안 목록"><h2>내 전표 <span>{items.length}건</span></h2><ul>
          {items.map(item => <li key={item.candidate_id}><button type="button" data-candidate-id={item.candidate_id} aria-pressed={item.candidate_id === selectedId} onClick={() => setSelectedId(item.candidate_id)}>
            <strong>{item.project_code}</strong><span>{stateLabel(item.state)} · revision {item.current_revision_no}</span><small className={styles.money}>{formatMoney(item.balance.debit, item.transaction_currency)}</small>
          </button></li>)}
        </ul></aside>
        {selectedId ? <DraftEditor key={selectedId} accountCatalogClient={accountCatalogClient} client={client} draft={items.find(item => item.candidate_id === selectedId)!} onChanged={async () => { await drafts.refetch(); }} /> : null}
      </div>}
  </section>;
}

function DraftEditor({ accountCatalogClient, client, draft, onChanged }: {
  readonly accountCatalogClient: BusinessAccountCatalogClientPort | null;
  readonly client: BusinessVoucherClientPort;
  readonly draft: BusinessVoucherDraft;
  readonly onChanged: () => Promise<void>;
}) {
  const [recognitionDate, setRecognitionDate] = useState(draft.recognition_date);
  const [lines, setLines] = useState(() => draft.lines.map(line => ({ ...line })));
  const [pending, setPending] = useState<"save" | "validate" | "submit" | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const [correctionEvidenceFile, setCorrectionEvidenceFile] = useState<File | null>(null);
  const editable = draft.state === "DRAFT" || draft.state === "RETURNED_FOR_CORRECTION";
  const catalog = useQuery({
    queryKey: ["business-account-catalog", draft.company_id, recognitionDate, draft.transaction_currency],
    queryFn: () => accountCatalogClient!.get({
      companyId: draft.company_id,
      effectiveOn: recognitionDate,
      transactionCurrency: draft.transaction_currency,
    }),
    enabled: accountCatalogClient !== null && Boolean(recognitionDate),
  });
  const accountOptions = catalog.data?.accounts ?? [];
  const balance = useMemo(() => ({
    debit: sumMoneyValues(lines.map(line => line.debit_original), draft.transaction_currency),
    credit: sumMoneyValues(lines.map(line => line.credit_original), draft.transaction_currency),
  }), [draft.transaction_currency, lines]);
  const zero = sumMoneyValues([], draft.transaction_currency);
  const balanced = balance.debit !== null && balance.credit !== null && balance.debit !== zero && balance.debit === balance.credit;

  function updateLine(index: number, field: keyof BusinessVoucherLine, value: string) {
    setLines(current => current.map((line, lineIndex) => lineIndex === index ? { ...line, [field]: value } : line));
  }
  async function run(kind: "save" | "validate" | "submit") {
    setPending(kind); setMessage(null);
    try {
      if (kind === "save") {
        await client.revise(draft, { recognitionDate, lines, correctionEvidenceFile });
        setCorrectionEvidenceFile(null);
      }
      else if (kind === "validate") await client.validate(draft);
      else await client.submit(draft);
      setMessage(kind === "save" ? "새 revision으로 저장했습니다." : kind === "validate" ? "현재 revision 검증을 통과했습니다." : "회계 검토를 요청했습니다.");
      setConfirmed(false); await onChanged();
    } catch (error) { setMessage(error instanceof Error ? error.message : "요청을 처리하지 못했습니다."); }
    finally { setPending(null); }
  }

  return <article className={styles.editor}>
    <div className={styles.editorHeader}><div><span>{stateLabel(draft.state)} · revision {draft.current_revision_no}</span><h2>{draft.project_code}</h2></div><strong className={styles.money}>{draft.approved_document ? `${formatMoney(draft.approved_document.remaining_amount, draft.transaction_currency)} 잔여` : "-"}</strong></div>
    <BusinessJourney value={draft.journey} />
    <div className={styles.documentMeta}>
      <DateOnlyInput label="회계 인식일" value={recognitionDate} disabled={!editable} onValueChange={setRecognitionDate} />
      <dl><div><dt>통화</dt><dd>{draft.transaction_currency}</dd></div></dl>
    </div>
    <section className={styles.evidence} aria-labelledby="voucher-evidence-title">
      <div className={styles.evidenceHeader}>
        <h3 id="voucher-evidence-title">지출 증빙</h3>
        <span>{draft.evidence_attachments.attachment_count}개 · {formatBytes(draft.evidence_attachments.total_size_bytes)}</span>
      </div>
      {draft.evidence_attachments.items.length > 0 ? <ul>
        {draft.evidence_attachments.items.map(item => <li key={item.evidence_id}>
          <span className={styles.evidenceIdentity}>
            <Paperclip aria-hidden="true" size={16} />
            <span><strong>{item.display_name}</strong><small>{item.media_type} · {formatBytes(item.size_bytes)}</small></span>
          </span>
          <span className={styles.evidenceActions}>
            <a href={item.content_route} target="_blank" rel="noreferrer" aria-label={`${item.display_name} 열기`}><ExternalLink aria-hidden="true" size={15} /> 열기</a>
            <a href={item.download_route} download aria-label={`${item.display_name} 다운로드`}><Download aria-hidden="true" size={15} /> 다운로드</a>
          </span>
        </li>)}
      </ul> : <p>등록된 지출 증빙이 없습니다.</p>}
      {draft.state === "RETURNED_FOR_CORRECTION" ? <label className={styles.evidenceUpload}>
        <span>보완 증빙 추가</span>
        <input aria-label="보완 증빙 파일" type="file" accept=".pdf,.jpg,.jpeg,.png,.webp,.zip" onChange={event => setCorrectionEvidenceFile(event.currentTarget.files?.[0] ?? null)} />
        <small>{correctionEvidenceFile ? `${correctionEvidenceFile.name} · revision 저장 시 함께 반영` : "반려 사유를 보완할 영수증 또는 세금계산서를 선택합니다."}</small>
      </label> : null}
    </section>
    <div className={styles.lineTable} role="table" aria-label="전표 라인">
      <div className={styles.lineHeader} role="row"><span>계정과목</span><span>적요</span><span>차변</span><span>대변</span></div>
      {lines.map((line, index) => <div className={styles.line} role="row" key={line.line_no}>
        <AccountSelector label={`${line.line_no}번 계정과목`} value={line.account_code} currentName={line.account_name} accounts={accountOptions} disabled={!editable || catalog.isPending} onChange={value => updateLine(index, "account_code", value)} />
        <Input label={`${line.line_no}번 적요`} value={line.description ?? ""} disabled={!editable} onChange={event => updateLine(index, "description", event.target.value)} />
        <MoneyInput label={`${line.line_no}번 차변`} value={line.debit_original} currencyCode={draft.transaction_currency} disabled={!editable} showHint={false} showCurrencyInLabel={false} onValueChange={value => updateLine(index, "debit_original", value)} />
        <MoneyInput label={`${line.line_no}번 대변`} value={line.credit_original} currencyCode={draft.transaction_currency} disabled={!editable} showHint={false} showCurrencyInLabel={false} onValueChange={value => updateLine(index, "credit_original", value)} />
      </div>)}
    </div>
    {editable && !accountCatalogClient ? <p className={styles.notice} role="alert">계정과목 서비스를 연결할 수 없습니다.</p> : null}
    {editable && catalog.isError ? <p className={styles.notice} role="alert">유효한 계정과목을 불러오지 못했습니다.</p> : null}
    <div className={`${styles.balance} ${balanced ? styles.pass : styles.fail}`}><span>차변 합계 {balance.debit === null ? "입력 오류" : formatMoneyNumber(balance.debit, draft.transaction_currency)}</span><span>대변 합계 {balance.credit === null ? "입력 오류" : formatMoneyNumber(balance.credit, draft.transaction_currency)}</span><strong>{balanced ? "대차 일치" : "대차 불일치"}</strong></div>
    {editable ? <div className={styles.actions}>
      <Button variant="secondary" leadingIcon={<Save aria-hidden="true" size={16} />} loading={pending === "save"} onClick={() => void run("save")}>revision 저장</Button>
      <Button variant="secondary" leadingIcon={<CheckCircle2 aria-hidden="true" size={16} />} loading={pending === "validate"} disabled={!balanced} onClick={() => void run("validate")}>검증</Button>
      {!confirmed ? <Button leadingIcon={<Send aria-hidden="true" size={16} />} disabled={!balanced} onClick={() => setConfirmed(true)}>회계 상신</Button>
        : <div className={styles.confirm} role="alert"><span>현재 revision을 잠그고 회계 결재를 요청합니다.</span><Button variant="ghost" onClick={() => setConfirmed(false)}>취소</Button><Button loading={pending === "submit"} onClick={() => void run("submit")}>상신 확인</Button></div>}
    </div> : null}
    {message ? <p className={styles.message} role="status">{message}</p> : null}
  </article>;
}

function CreateDraft({ accountCatalogClient, client, proposals, onCancel, onCreated }: {
  readonly accountCatalogClient: BusinessAccountCatalogClientPort | null;
  readonly client: BusinessVoucherClientPort;
  readonly proposals: Awaited<ReturnType<BusinessProposalClientPort["list"]>>;
  readonly onCancel: () => void;
  readonly onCreated: (draft: BusinessVoucherDraft) => Promise<void>;
}) {
  const eligible = useMemo(
    () => proposals.filter(item => item.approved_envelope_id),
    [proposals],
  );
  const [proposalId, setProposalId] = useState(eligible[0]?.proposal_id ?? "");
  const [projectCode, setProjectCode] = useState("");
  const [expenseAccount, setExpenseAccount] = useState("");
  const [offsetAccount, setOffsetAccount] = useState("");
  const [amount, setAmount] = useState("");
  const [recognitionDate, setRecognitionDate] = useState(new Date().toISOString().slice(0, 10));
  const [sourceRef, setSourceRef] = useState("");
  const [pending, setPending] = useState(false);
  const proposal = eligible.find(item => item.proposal_id === proposalId);
  const projectCodes = useMemo(
    () => Array.from(new Set(proposal?.current_revision.project_codes.filter(Boolean) ?? [])),
    [proposal],
  );

  useEffect(() => {
    if (!eligible.length) {
      setProposalId("");
    } else if (!eligible.some(item => item.proposal_id === proposalId)) {
      setProposalId(eligible[0].proposal_id);
    }
  }, [eligible, proposalId]);

  useEffect(() => {
    setProjectCode(projectCodes.length === 1 ? projectCodes[0] : "");
  }, [projectCodes]);

  const attachmentHash = proposal?.current_revision.attachment_manifest.find(
    item => typeof item.content_hash === "string",
  )?.content_hash;
  const catalog = useQuery({
    queryKey: [
      "business-account-catalog",
      proposal?.company_id,
      recognitionDate,
      proposal?.current_revision.original_currency,
    ],
    queryFn: () => accountCatalogClient!.get({
      companyId: proposal!.company_id,
      effectiveOn: recognitionDate,
      transactionCurrency: proposal!.current_revision.original_currency,
    }),
    enabled: accountCatalogClient !== null && Boolean(proposal && recognitionDate),
  });
  const accountOptions = catalog.data?.accounts ?? [];
  async function create() {
    if (!proposal?.approved_envelope_id || !projectCode || typeof attachmentHash !== "string") return;
    setPending(true);
    try {
      await onCreated(await client.create({
        envelopeId: proposal.approved_envelope_id,
        projectCode,
        recognitionDate,
        sourceKind: "EXPENSE_CLAIM",
        sourceRecordRef: sourceRef,
        lines: [
          { account_code: expenseAccount, debit_original: amount, credit_original: "0.0000", source_record_line_ref: `${sourceRef}:1`, description: proposal.current_revision.title, evidence_hash: attachmentHash },
          { account_code: offsetAccount, debit_original: "0.0000", credit_original: amount, source_record_line_ref: `${sourceRef}:2`, description: "지급 상계", evidence_hash: attachmentHash },
        ],
      }));
    } finally { setPending(false); }
  }
  return <article className={styles.create}>
    <h2>승인된 품의서에서 전표 생성</h2>
    <Select label="승인 품의서" value={proposalId} onChange={event => setProposalId(event.target.value)}><option value="">선택</option>{eligible.map(item => <option key={item.proposal_id} value={item.proposal_id}>{item.current_revision.title}</option>)}</Select>
    {projectCodes.length === 1 ? <Input
      label="Project Code"
      value={projectCode}
      readOnly
      hint="승인된 품의서의 Project가 자동으로 연결됩니다."
    /> : projectCodes.length > 1 ? <Select
      label="Project Code"
      value={projectCode}
      required
      hint="승인된 품의서 범위에서 전표를 귀속할 Project를 선택합니다."
      onChange={event => setProjectCode(event.target.value)}
    >
      <option value="">Project 선택</option>
      {projectCodes.map(code => <option key={code} value={code}>{code}</option>)}
    </Select> : proposal ? <p className={styles.notice} role="alert">승인된 Project Code가 없는 품의서는 전표로 전환할 수 없습니다.</p> : null}
    <div className={styles.createGrid}><AccountSelector label="비용 계정과목" value={expenseAccount} accounts={accountOptions} disabled={catalog.isPending} onChange={setExpenseAccount} /><AccountSelector label="지급 계정과목" value={offsetAccount} accounts={accountOptions} disabled={catalog.isPending} onChange={setOffsetAccount} /><MoneyInput label="금액" value={amount} currencyCode={proposal?.current_revision.original_currency ?? "KRW"} showHint={false} onValueChange={setAmount} /><DateOnlyInput label="회계 인식일" value={recognitionDate} onValueChange={setRecognitionDate} /><Input label="증빙 참조" value={sourceRef} onChange={event => setSourceRef(event.target.value)} /></div>
    {!accountCatalogClient ? <p className={styles.notice} role="alert">계정과목 서비스를 연결할 수 없습니다.</p> : null}
    {catalog.isError ? <p className={styles.notice} role="alert">유효한 계정과목을 불러오지 못했습니다.</p> : null}
    {proposal && typeof attachmentHash !== "string" ? <p className={styles.notice}>실제 지출 증빙이 있는 승인 품의서만 전표로 전환할 수 있습니다.</p> : null}
    <div className={styles.actions}><Button variant="ghost" onClick={onCancel}>취소</Button><Button loading={pending} disabled={!proposal || !projectCode || typeof attachmentHash !== "string" || !expenseAccount || !offsetAccount || !amount || !sourceRef} onClick={() => void create()}>초안 생성</Button></div>
  </article>;
}

function AccountSelector({ label, value, currentName, accounts, disabled, onChange }: {
  readonly label: string;
  readonly value: string;
  readonly currentName?: string;
  readonly accounts: readonly BusinessAccountOption[];
  readonly disabled: boolean;
  readonly onChange: (value: string) => void;
}) {
  const current = accounts.find(account => account.account_code === value);
  return <Select label={label} value={value} disabled={disabled} onChange={event => onChange(event.target.value)}>
    <option value="">계정과목 선택</option>
    {value && !current ? <option value={value} disabled>{currentName ? `${currentName} (${value})` : `${value} · 현재 유효하지 않음`}</option> : null}
    {accounts.map(account => <option key={account.account_code} value={account.account_code}>{account.account_name} ({account.account_code})</option>)}
  </Select>;
}

function stateLabel(state: BusinessVoucherDraft["state"]) { return ({ DRAFT: "초안", READY_FOR_REVIEW: "회계 결재 중", RETURNED_FOR_CORRECTION: "수정 요청", APPROVED: "승인", POSTED: "전기 완료", INVALIDATED: "무효" } as const)[state]; }

function formatBytes(value: number) {
  if (value < 1024) return `${value} B`;
  return `${(value / 1024).toFixed(value < 10240 ? 1 : 0)} KB`;
}
