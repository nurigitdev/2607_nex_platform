import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";

import type { BudgetAmendmentKind, ProjectBudgetClientPort, ProjectBudgetRequest, ProjectBudgetRequestInput } from "../../app/api/projectBudgetClientPort";
import { Button, Input, Select, StatusPill, Textarea } from "../../design-system/components";
import styles from "./ProjectBudgetPage.module.css";

const CURRENT_YEAR = new Date().getFullYear();

export function ProjectBudgetPage({ client }: { readonly client: ProjectBudgetClientPort | null }) {
  const queryClient = useQueryClient();
  const [fiscalYear, setFiscalYear] = useState(CURRENT_YEAR);
  const [companyId, setCompanyId] = useState("");
  const [formOpen, setFormOpen] = useState(false);
  const overview = useQuery({
    queryKey: ["project-budget", client?.clientMode, fiscalYear, companyId],
    queryFn: () => client!.getOverview(fiscalYear, companyId || undefined),
    enabled: Boolean(client),
  });
  const create = useMutation<ProjectBudgetRequest, Error, ProjectBudgetRequestInput>({
    mutationFn: input => client!.createRequest(input),
    onSuccess: () => {
      setFormOpen(false);
      void queryClient.invalidateQueries({ queryKey: ["project-budget"] });
    },
  });
  if (!client) return <section className={styles.page}><h1>Project 예산</h1><p className={styles.notice}>Project 예산 서비스를 사용할 수 없습니다.</p></section>;
  const data = overview.data;
  return <section className={styles.page} aria-labelledby="project-budget-title">
    <header className={styles.header}>
      <div><p>Project</p><h1 id="project-budget-title">Project 예산</h1></div>
      <Button onClick={() => setFormOpen(value => !value)}>{formOpen ? "닫기" : "예산 변경 신청"}</Button>
    </header>
    <div className={styles.toolbar}>
      <Input label="회계연도" type="number" min={2000} max={9999} value={fiscalYear} onChange={event => setFiscalYear(Number(event.target.value))} />
      <Select label="법인" value={companyId || data?.selectedCompany.companyId || ""} onChange={event => setCompanyId(event.target.value)}>
        {(data?.companies ?? []).map(company => <option key={company.companyId} value={company.companyId}>{company.companyCode} · {company.name}</option>)}
      </Select>
      <Button variant="secondary" onClick={() => void overview.refetch()} loading={overview.isFetching}>새로고침</Button>
    </div>
    {overview.isError ? <p role="alert" className={styles.notice}>Project 예산 현황을 불러오지 못했습니다.</p> : null}
    {data ? <>
      <section className={styles.book} aria-label="연간 Budget Book">
        <div><span>Mother Project</span><strong>{data.budgetBook?.motherProjectCode ?? "미설정"}</strong></div>
        <div><span>Posting 정책</span><strong>{policyLabel(data.budgetBook?.postingPolicy)}</strong></div>
        <div><span>상태</span><StatusPill tone={data.budgetBook?.state === "ACTIVE" ? "success" : "neutral"}>{data.budgetBook?.state ?? "없음"}</StatusPill></div>
      </section>
      <BudgetViews views={data.views} currency={data.selectedCompany.functionalCurrency} />
      {formOpen && data.budgetBook ? <BudgetRequestForm
        companyId={data.selectedCompany.companyId}
        currency={data.selectedCompany.functionalCurrency}
        postingPolicy={data.budgetBook.postingPolicy}
        existingLines={data.lines}
        pending={create.isPending}
        onSubmit={input => create.mutate(input)}
      /> : null}
      <BudgetLines lines={data.lines} />
      <RequestList requests={data.ownerRequests} onSubmit={request => client.submitRequest(request.requestId, request.version).then(() => queryClient.invalidateQueries({ queryKey: ["project-budget"] }))} />
    </> : null}
  </section>;
}

function BudgetViews({ views, currency }: { readonly views: Readonly<Record<string, Readonly<Record<string, string>>>>; readonly currency: string }) {
  return <div className={styles.summary}>{["DIRECT", "CHILDREN", "CONSOLIDATED"].map(view => <section key={view}>
    <span>{({ DIRECT: "Mother 직접", CHILDREN: "Child 배정", CONSOLIDATED: "통합" } as const)[view as "DIRECT"]}</span>
    <strong>{money(views[view]?.available, currency)}</strong>
    <small>승인 {money(views[view]?.approved, currency)} · 전기 {money(views[view]?.posted, currency)}</small>
  </section>)}</div>;
}

function BudgetLines({ lines }: { readonly lines: readonly { projectCode: string; accountCode: string; currency: string; partitionKind: string; approvedAmount: string; reservedAmount: string; committedAmount: string; postedAmount: string; availableAmount: string }[] }) {
  return <section className={styles.section} aria-labelledby="budget-lines-title"><h2 id="budget-lines-title">Project·계정별 예산</h2><div className={styles.tableFrame}><table>
    <thead><tr><th>Project Code</th><th>계정과목</th><th>구분</th><th>승인</th><th>예약</th><th>확정</th><th>전기</th><th>가용</th></tr></thead>
    <tbody>{lines.map((line, index) => <tr key={`${line.projectCode}-${line.accountCode}-${index}`}><td><strong>{line.projectCode}</strong></td><td>{line.accountCode}</td><td>{partitionLabel(line.partitionKind)}</td><td>{money(line.approvedAmount, line.currency)}</td><td>{money(line.reservedAmount, line.currency)}</td><td>{money(line.committedAmount, line.currency)}</td><td>{money(line.postedAmount, line.currency)}</td><td>{money(line.availableAmount, line.currency)}</td></tr>)}</tbody>
  </table>{lines.length === 0 ? <p className={styles.notice}>활성 Project 예산이 없습니다.</p> : null}</div></section>;
}

function BudgetRequestForm({ companyId, currency, postingPolicy, existingLines, pending, onSubmit }: {
  readonly companyId: string; readonly currency: string; readonly postingPolicy: "CHILD_ONLY" | "MOTHER_AND_CHILD"; readonly pending: boolean;
  readonly existingLines: readonly { budgetId: string; budgetVersion: number; bindingId: string; bindingVersion: number; projectCode: string; accountCode: string; currency: string; partitionKind: string }[];
  readonly onSubmit: (input: Parameters<ProjectBudgetClientPort["createRequest"]>[0]) => void;
}) {
  const [kind, setKind] = useState<BudgetAmendmentKind>("INCREASE");
  const [target, setTarget] = useState("CHILD_PROJECT");
  const [projectCode, setProjectCode] = useState("");
  const [accountCode, setAccountCode] = useState("");
  const [amount, setAmount] = useState("");
  const [sourceIndex, setSourceIndex] = useState("0");
  const [rationale, setRationale] = useState("");
  const [requestedPolicy, setRequestedPolicy] = useState<"CHILD_ONLY" | "MOTHER_AND_CHILD">(postingPolicy === "CHILD_ONLY" ? "MOTHER_AND_CHILD" : "CHILD_ONLY");
  const effectiveDate = useMemo(() => new Date().toISOString().slice(0, 10), []);
  const policyChange = kind === "POLICY_CHANGE";
  const existingAuthorityRequired = kind === "DECREASE" || kind === "TRANSFER";
  const source = existingLines[Number(sourceIndex)];
  return <form className={styles.form} onSubmit={event => {
    event.preventDefault();
    onSubmit({
      company_id: companyId,
      amendment_kind: kind,
      ...(policyChange ? { requested_posting_policy: requestedPolicy } : {}),
      effective_date: effectiveDate,
      rationale,
      lines: policyChange ? [] : existingAuthorityRequired && source ? [
        {
          allocation_target: source.partitionKind,
          change_direction: "DECREASE",
          project_code: source.projectCode,
          account_code: source.accountCode,
          currency: source.currency,
          amount,
          current_budget_id: source.budgetId,
          expected_budget_version: source.budgetVersion,
          current_binding_id: source.bindingId,
          expected_binding_version: source.bindingVersion,
        },
        ...(kind === "TRANSFER" ? [{ allocation_target: target, change_direction: "INCREASE", project_code: projectCode.trim().toUpperCase(), account_code: accountCode.trim(), currency, amount }] : []),
      ] : [{ allocation_target: target, change_direction: "INCREASE", project_code: projectCode.trim().toUpperCase(), account_code: accountCode.trim(), currency, amount }],
    });
  }}>
    <h2>예산 변경 신청</h2>
    <div className={styles.formGrid}>
      <Select label="변경 유형" value={kind} onChange={event => setKind(event.target.value as BudgetAmendmentKind)}>{["INITIAL", "INCREASE", "DECREASE", "TRANSFER", "POLICY_CHANGE"].map(value => <option key={value}>{value}</option>)}</Select>
      {policyChange ? <Select label="변경할 Posting 정책" value={requestedPolicy} onChange={event => setRequestedPolicy(event.target.value as typeof requestedPolicy)}><option value="CHILD_ONLY">Child Project만</option><option value="MOTHER_AND_CHILD">Mother·Child 병행</option></Select> : <>
        {existingAuthorityRequired ? <Select label="감소 원천 예산" value={sourceIndex} onChange={event => setSourceIndex(event.target.value)}>{existingLines.map((line, index) => <option key={`${line.projectCode}-${line.accountCode}-${index}`} value={index}>{line.projectCode} · {line.accountCode}</option>)}</Select> : null}
        <Select label="배정 대상" value={target} onChange={event => setTarget(event.target.value)}><option value="CHILD_PROJECT">Child Project</option><option value="MOTHER_DIRECT">Mother 직접</option><option value="UNALLOCATED_POOL">미배정 Pool</option></Select>
        {kind !== "DECREASE" ? <><Input label="Project Code" required value={projectCode} onChange={event => setProjectCode(event.target.value)} />
        <Input label="계정과목 Code" required value={accountCode} onChange={event => setAccountCode(event.target.value)} /></> : null}
        <Input label={`금액 (${currency})`} required type="number" min="0.0001" step="0.0001" value={amount} onChange={event => setAmount(event.target.value)} />
      </>}
    </div>
    <Textarea label="변경 사유" required value={rationale} onChange={event => setRationale(event.target.value)} />
    <Button type="submit" loading={pending}>DRAFT 저장</Button>
  </form>;
}

function RequestList({ requests, onSubmit }: { readonly requests: readonly { requestId: string; amendmentKind: string; state: string; version: number; rationale: string }[]; readonly onSubmit: (request: { requestId: string; version: number }) => Promise<unknown> }) {
  return <section className={styles.section} aria-labelledby="budget-requests-title"><h2 id="budget-requests-title">내 예산 신청</h2><div className={styles.requestList}>{requests.map(request => <article key={request.requestId}><div><strong>{request.amendmentKind}</strong><span>{request.rationale}</span></div><StatusPill tone={request.state === "APPROVED" ? "success" : request.state === "REJECTED" ? "danger" : "neutral"}>{request.state}</StatusPill>{request.state === "DRAFT" ? <Button size="sm" onClick={() => void onSubmit(request)}>결재 상신</Button> : null}</article>)}</div></section>;
}

function money(value: string | undefined, currency: string) {
  const amount = Number(value ?? 0);
  return new Intl.NumberFormat("ko-KR", { style: "currency", currency, maximumFractionDigits: ["KRW", "JPY", "VND"].includes(currency) ? 0 : 2 }).format(Number.isFinite(amount) ? amount : 0);
}
function policyLabel(value: string | undefined) { return value === "CHILD_ONLY" ? "Child Project만" : value === "MOTHER_AND_CHILD" ? "Mother·Child 병행" : "미설정"; }
function partitionLabel(value: string) { return ({ MOTHER_DIRECT: "Mother 직접", CHILD_PROJECT: "Child Project", UNALLOCATED_POOL: "미배정 Pool" } as Record<string, string>)[value] ?? value; }
