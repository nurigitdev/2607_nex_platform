import { useQuery } from "@tanstack/react-query";
import { FilePlus2, RefreshCw, Save, Send } from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import type {
  ElectronicApprovalClientPort,
  ElectronicApprovalDefinition,
  ElectronicApprovalDocument,
  ElectronicApprovalField,
  ElectronicApprovalPreview,
} from "../../app/api/electronicApprovalClientPort";
import { Button, EmptyState, Input, Select, Textarea } from "../../design-system/components";
import { MoneyInput } from "../../shared/money/MoneyInput";
import styles from "./ElectronicApprovalPage.module.css";
import { LeaveCancellationEditor, LeaveCancellationRecovery } from "./LeaveCancellationEditor";

export function ElectronicApprovalPage({ client, scopes = [], sessionKey = "component" }: { readonly client: ElectronicApprovalClientPort | null; readonly scopes?: readonly string[]; readonly sessionKey?: string }) {
  const catalog = useQuery({ queryKey: ["electronic-approval-catalog", sessionKey, client?.clientMode], queryFn: () => client!.listCatalog(), enabled: client !== null });
  const documents = useQuery({ queryKey: ["electronic-approval-documents", sessionKey, client?.clientMode], queryFn: () => client!.listDocuments(), enabled: client !== null });
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("ALL");
  const [selectedDefinitionId, setSelectedDefinitionId] = useState<string | null>(null);
  const [selectedDocumentId, setSelectedDocumentId] = useState<string | null>(null);
  const definitions = catalog.data ?? [];
  const items = documents.data ?? [];
  const categories = useMemo(() => [...new Set(definitions.map(item => domain(item.document_type_code)))].sort(), [definitions]);
  const filtered = definitions.filter(item => (category === "ALL" || domain(item.document_type_code) === category)
    && `${item.display_name_ko} ${item.document_type_code}`.toLowerCase().includes(search.trim().toLowerCase()));
  const selectedDefinition = definitions.find(item => item.definition_id === selectedDefinitionId) ?? null;
  const selectedDocument = items.find(item => item.document_id === selectedDocumentId) ?? null;

  useEffect(() => {
    if (selectedDocumentId && !items.some(item => item.document_id === selectedDocumentId)) setSelectedDocumentId(null);
  }, [items, selectedDocumentId]);

  function begin(definition: ElectronicApprovalDefinition) {
    setSelectedDocumentId(null);
    setSelectedDefinitionId(definition.definition_id);
  }

  function selectDocument(document: ElectronicApprovalDocument) {
    setSelectedDocumentId(document.document_id);
    setSelectedDefinitionId(document.definition_id);
  }

  const unavailable = !client || catalog.isError || documents.isError;
  return <section className={styles.page} aria-labelledby="electronic-approval-title">
    <header className={styles.header}>
      <div><p>업무 문서</p><h1 id="electronic-approval-title">전자결재</h1></div>
      <Button variant="secondary" size="sm" leadingIcon={<RefreshCw aria-hidden="true" size={16} />}
        disabled={!client || catalog.isFetching || documents.isFetching}
        onClick={() => void Promise.all([catalog.refetch(), documents.refetch()])}>새로고침</Button>
    </header>
    {unavailable ? <div className={styles.notice} role="alert">전자결재 서비스를 연결할 수 없습니다.</div> : null}
    {!unavailable && (catalog.isPending || documents.isPending) ? <div className={styles.notice} role="status">전자결재 문서를 불러오는 중입니다.</div> : null}
    {!unavailable && !catalog.isPending && !documents.isPending ? <div className={styles.layout}>
      <aside className={styles.sidebar} aria-label="전자결재 문서 탐색">
        <section className={styles.selector} aria-labelledby="document-type-title">
          <h2 id="document-type-title">새 문서 작성</h2>
          <Input label="문서 검색" value={search} onChange={event => setSearch(event.target.value)} />
          <Select label="업무 분류" value={category} onChange={event => setCategory(event.target.value)}>
            <option value="ALL">전체 분류</option>
            {categories.map(value => <option key={value} value={value}>{categoryLabel(value)}</option>)}
          </Select>
          <ul className={styles.typeList}>{filtered.map(item => <li key={item.definition_id}>
            <button type="button" aria-pressed={selectedDefinitionId === item.definition_id && !selectedDocumentId} onClick={() => begin(item)}>
              <FilePlus2 aria-hidden="true" size={16} /><span><strong>{item.display_name_ko}</strong><small>{categoryLabel(domain(item.document_type_code))}</small></span>
            </button>
          </li>)}</ul>
        </section>
        <section className={styles.documentList} aria-labelledby="my-document-title">
          <h2 id="my-document-title">내 문서 <span>{items.length}건</span></h2>
          {items.length ? <ul>{items.map(item => <li key={item.document_id}><button type="button" aria-pressed={selectedDocumentId === item.document_id} onClick={() => selectDocument(item)}>
            <strong>{item.current_revision.title}</strong><small>{stateLabel(item.state)} · revision {item.current_revision_no}</small>
          </button></li>)}</ul> : <p>작성한 문서가 없습니다.</p>}
        </section>
      </aside>
      <div className={styles.content}>
        {selectedDefinition?.document_type_code === "HR.LEAVE.CANCEL" || selectedDocument?.document_type_code === "HR.LEAVE.CANCEL" ? <LeaveCancellationEditor key={`cancellation:${selectedDocument?.document_id ?? selectedDefinitionId}`}
          client={client!} sessionKey={sessionKey} definition={selectedDefinition ?? { definition_id: selectedDocument!.definition_id, display_name_ko: "휴가 취소 신청서" }} document={selectedDocument}
          onChanged={async document => { await documents.refetch(); setSelectedDocumentId(document.document_id); }} /> : selectedDefinition ? <DocumentEditor key={`${selectedDefinition.definition_id}:${selectedDocument?.document_id ?? "new"}`}
          client={client!} definition={selectedDefinition} document={selectedDocument}
          onChanged={async document => { await documents.refetch(); setSelectedDocumentId(document.document_id); }} />
          : <EmptyState title="문서 유형을 선택하세요" description="업무 분류나 검색으로 문서를 찾은 뒤 새 초안을 작성할 수 있습니다." />}
      </div>
    </div> : null}
    {scopes.includes("hr:leave-cancellation:retry") && client?.leaveCancellation ? <LeaveCancellationRecovery port={client.leaveCancellation} /> : null}
  </section>;
}

function DocumentEditor({ client, definition, document, onChanged }: {
  readonly client: ElectronicApprovalClientPort;
  readonly definition: ElectronicApprovalDefinition;
  readonly document: ElectronicApprovalDocument | null;
  readonly onChanged: (document: ElectronicApprovalDocument) => Promise<void>;
}) {
  const [companyCode, setCompanyCode] = useState("");
  const [title, setTitle] = useState(document?.current_revision.title ?? definition.template_definition.title.default);
  const [projectCode, setProjectCode] = useState(document?.current_revision.project_code ?? "");
  const [values, setValues] = useState<Record<string, unknown>>(() => ({ ...(document?.current_revision.payload ?? {}) }));
  const [preview, setPreview] = useState<ElectronicApprovalPreview | null>(null);
  const [approvers, setApprovers] = useState<Record<number, string>>({});
  const [pending, setPending] = useState<"save" | "preview" | "submit" | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const editable = !document || document.state === "DRAFT";
  const allSelected = Boolean(preview?.required_stages.length) && preview!.required_stages.every(stage => approvers[stage.stage_order]);

  function updateValue(key: string, value: unknown) {
    setValues(current => ({ ...current, [key]: value }));
    setPreview(null); setApprovers({});
  }

  async function save() {
    setPending("save"); setMessage(null);
    try {
      const payload = normalizedPayload(definition, values, projectCode);
      const command = {
        document_id: document?.document_id ?? crypto.randomUUID(),
        revision_id: crypto.randomUUID(), definition_id: definition.definition_id,
        ...(document ? { company_id: document.company_id } : { company_code: companyCode }),
        title, project_code: projectCode.trim() || null, payload, attachment_manifest: [],
        ...(document ? { expected_version: document.version, expected_revision: document.current_revision_no } : {}),
      };
      const saved = document ? await client.revise(document.document_id, command) : await client.create(command);
      setMessage(document ? "새 revision으로 저장했습니다." : "초안을 저장했습니다.");
      await onChanged(saved);
    } catch (error) { setMessage(errorMessage(error)); }
    finally { setPending(null); }
  }

  async function loadPreview() {
    if (!document) { setMessage("초안을 먼저 저장하세요."); return; }
    setPending("preview"); setMessage(null);
    try {
      const loaded = await client.previewApproval(document.document_id, new Date().toISOString());
      setPreview(loaded);
      setApprovers(Object.fromEntries(loaded.required_stages.map(stage => [stage.stage_order, stage.candidates[0]?.subject_id ?? ""])));
    } catch (error) { setMessage(errorMessage(error)); }
    finally { setPending(null); }
  }

  async function submit() {
    if (!document || !preview || !allSelected) return;
    setPending("submit"); setMessage(null);
    try {
      const submitted = await client.submit(document, preview, preview.required_stages.map(stage => ({ stage_order: stage.stage_order, subject_id: approvers[stage.stage_order] })));
      setMessage("문서를 상신했습니다.");
      await onChanged(submitted);
    } catch (error) { setMessage(errorMessage(error)); }
    finally { setPending(null); }
  }

  return <article className={styles.editor}>
    <header><div><span>{document ? `${stateLabel(document.state)} · revision ${document.current_revision_no}` : "새 초안"}</span><h2>{definition.display_name_ko}</h2></div><small>{definition.document_type_code}</small></header>
    {document?.state === "REJECTED" && document.rejection_reason ? <div className={styles.notice} role="alert">반려 사유: {document.rejection_reason}</div> : null}
    <section className={styles.approvalLine} aria-labelledby="ea-approval-line-title">
      <div><h3 id="ea-approval-line-title">결재선</h3>{editable && document ? <Button variant="secondary" loading={pending === "preview"} onClick={() => void loadPreview()}>결재선 미리보기</Button> : null}</div>
      {preview ? <div className={styles.approvers}>{preview.required_stages.map(stage => <Select key={stage.stage_order} label={`${stage.stage_order}단계 · ${stage.position_type}`} value={approvers[stage.stage_order] ?? ""} onChange={event => setApprovers({ ...approvers, [stage.stage_order]: event.target.value })}>
        <option value="">결재자 선택</option>{stage.candidates.map(candidate => <option key={candidate.subject_id} value={candidate.subject_id}>{candidate.display_name}</option>)}
      </Select>)}</div> : <p>초안을 저장한 후 최신 조직 권한을 기준으로 결재선을 확인합니다.</p>}
    </section>
    <div className={styles.formGrid}>
      {!document ? <Input label="회사 코드" required value={companyCode} onChange={event => setCompanyCode(event.target.value.toUpperCase())} /> : null}
      <Input label="제목" required={definition.template_definition.title.required} disabled={!editable || !definition.template_definition.title.editable} value={title} onChange={event => setTitle(event.target.value)} />
      {definition.project_policy !== "FORBIDDEN" ? <Input label="Project Code" required={definition.project_policy === "REQUIRED"} disabled={!editable} value={projectCode} onChange={event => { setProjectCode(event.target.value.toUpperCase()); updateValue("project_code", event.target.value.toUpperCase()); }} /> : null}
      {definition.template_definition.fields.filter(field => field.key !== "project_code").map(field => <FieldInput key={field.key} field={field} value={values[field.key]} disabled={!editable} onChange={value => updateValue(field.key, value)} />)}
    </div>
    {editable ? <div className={styles.actions}><Button variant="secondary" leadingIcon={<Save aria-hidden="true" size={16} />} loading={pending === "save"} onClick={() => void save()}>초안 저장</Button>
      {document ? <Button leadingIcon={<Send aria-hidden="true" size={16} />} disabled={!allSelected} loading={pending === "submit"} onClick={() => void submit()}>상신</Button> : null}</div> : null}
    {message ? <p className={styles.message} role="status">{message}</p> : null}
  </article>;
}

function FieldInput({ field, value, disabled, onChange }: { readonly field: ElectronicApprovalField; readonly value: unknown; readonly disabled: boolean; readonly onChange: (value: unknown) => void }) {
  if (field.control === "MULTILINE_TEXT") return <div className={styles.full}><Textarea label={field.label} required={field.required} rows={5} disabled={disabled} value={stringValue(value)} onChange={event => onChange(event.target.value)} /></div>;
  if (field.control === "SELECT") return <Select label={field.label} required={field.required} disabled={disabled} value={stringValue(value)} onChange={event => onChange(event.target.value)}><option value="">선택</option>{field.options?.map(option => <option key={option} value={option}>{option}</option>)}</Select>;
  if (field.control === "DATE_RANGE") {
    const range = isObject(value) ? value : {};
    return <div className={styles.range}><Input label={`${field.label} 시작`} type="date" required={field.required} disabled={disabled} value={stringValue(range.start)} onChange={event => onChange({ ...range, start: event.target.value })} /><Input label={`${field.label} 종료`} type="date" required={field.required} disabled={disabled} value={stringValue(range.end)} onChange={event => onChange({ ...range, end: event.target.value })} /></div>;
  }
  if (field.control === "MONEY") {
    const money = isObject(value) ? value : {};
    return <MoneyInput label={field.label} required={field.required} disabled={disabled} value={stringValue(money.amount)} currencyCode={stringValue(money.currency_code) || "KRW"} onValueChange={amount => onChange({ ...money, amount })} onCurrencyChange={currency_code => onChange({ ...money, currency_code })} />;
  }
  return <Input label={field.label} type={field.control === "DATE" ? "date" : "text"} inputMode={field.control === "NUMBER" ? "decimal" : undefined} required={field.required} disabled={disabled} value={stringValue(value)} onChange={event => onChange(event.target.value)} />;
}

function normalizedPayload(definition: ElectronicApprovalDefinition, values: Record<string, unknown>, projectCode: string) {
  const admitted: Record<string, unknown> = {};
  for (const field of definition.template_definition.fields) {
    const value = field.key === "project_code" ? projectCode.trim() : values[field.key];
    if (value !== undefined && value !== null && value !== "") admitted[field.key] = value;
  }
  return admitted;
}
function domain(value: string) { return value.split(".", 1)[0] ?? "GENERAL"; }
function categoryLabel(value: string) { return ({ HR: "인사", FINANCE: "재무", GENERAL: "일반", LEGAL: "법무", TRAVEL: "출장", WELFARE: "복지", CONTROL: "내부통제", SECURITY: "보안", IT: "IT", PROJECT: "프로젝트", PROCUREMENT: "구매", SALES: "영업", MANUFACTURING: "생산" } as Record<string, string>)[value] ?? value; }
function stateLabel(value: ElectronicApprovalDocument["state"]) { return ({ DRAFT: "초안", SUBMITTED: "결재 중", APPROVED: "승인", REJECTED: "반려", CANCELLED: "취소" } as const)[value]; }
function stringValue(value: unknown) { return typeof value === "string" ? value : ""; }
function isObject(value: unknown): value is Record<string, unknown> { return Boolean(value) && typeof value === "object" && !Array.isArray(value); }
function errorMessage(error: unknown) { return error instanceof Error ? error.message : "요청을 처리하지 못했습니다."; }
