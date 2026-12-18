import { AlertTriangle, ChevronLeft, ChevronRight, Clock3, RefreshCw, Search } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";

import {
  OWNER_SERVICE_IDS,
  type OperationsClientPort,
  type OperationsDiagnosticSessionProjection,
  type OperationsLogEntry,
  type OperationsLogPage,
  type OperationsObservabilityProjection,
  type OperationsRetentionProjection,
} from "../../app/api/operationsClientPort";
import { Button, Checkbox, EmptyState, Input, Select, StatusPill, Tabs } from "../../design-system/components";
import styles from "./PlatformOperationsWorkspace.module.css";

const SERVICE_LABELS: Readonly<Record<string, string>> = Object.freeze({
  "nex-oa": "OA", "nex-ag": "AG", "nex-ae-api": "AE", "nex-cx": "CX",
  "nex-mo": "MO", "nex-wc": "WC", "nex-eos": "EOS", "nex-wa": "WA",
});

interface FilterState {
  readonly serviceIds: readonly string[];
  readonly severity: string;
  readonly eventCode: string;
  readonly correlationType: "" | "trace_id" | "request_id" | "job_id";
  readonly correlationValue: string;
  readonly hours: string;
  readonly pageSize: "25" | "50" | "100";
}

interface SearchWindow {
  readonly since: string;
  readonly until: string;
}

const DEFAULT_FILTER: FilterState = Object.freeze({
  serviceIds: Object.freeze(["nex-ae-api", "nex-wc", "nex-eos"]),
  severity: "",
  eventCode: "",
  correlationType: "",
  correlationValue: "",
  hours: "1",
  pageSize: "50",
});

export function PlatformOperationsWorkspace({
  client,
  canControl,
}: {
  readonly client: OperationsClientPort;
  readonly canControl: boolean;
}) {
  const [filters, setFilters] = useState<FilterState>(DEFAULT_FILTER);
  const [logs, setLogs] = useState<OperationsLogPage | null>(null);
  const [selected, setSelected] = useState<OperationsLogEntry | null>(null);
  const [cursorStack, setCursorStack] = useState<readonly (string | null)[]>(Object.freeze([null]));
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [autoRefresh, setAutoRefresh] = useState(false);
  const [observability, setObservability] = useState<OperationsObservabilityProjection | null>(null);
  const [retention, setRetention] = useState<OperationsRetentionProjection | null>(null);
  const [diagnostics, setDiagnostics] = useState<OperationsDiagnosticSessionProjection | null>(null);
  const refreshInFlight = useRef(false);
  const searchWindowRef = useRef<SearchWindow | null>(null);
  const currentCursor = cursorStack[cursorStack.length - 1] ?? null;
  const correlationMode = Boolean(filters.correlationType && filters.correlationValue.trim());

  async function search(
    cursor: string | null = null,
    preserveSelection = false,
    requestedFilters = filters,
    requestedWindow: SearchWindow | null = null,
  ) {
    const requestedCorrelationMode = Boolean(requestedFilters.correlationType && requestedFilters.correlationValue.trim());
    if (!requestedCorrelationMode && requestedFilters.serviceIds.length === 0) {
      setError("일반 기간 검색에는 하나 이상의 서비스를 선택해야 합니다.");
      return;
    }
    if (refreshInFlight.current) return;
    refreshInFlight.current = true;
    setLoading(true);
    setError(null);
    try {
      const now = new Date();
      const searchWindow = requestedWindow ?? Object.freeze({
        since: new Date(now.getTime() - Number(requestedFilters.hours) * 3_600_000).toISOString(),
        until: now.toISOString(),
      });
      searchWindowRef.current = searchWindow;
      const result = await client.searchLogs({
        serviceIds: requestedCorrelationMode ? [] : requestedFilters.serviceIds,
        severity: requestedFilters.severity || null,
        eventCode: requestedFilters.eventCode || null,
        correlationType: requestedFilters.correlationType || null,
        correlationValue: requestedFilters.correlationValue || null,
        since: searchWindow.since,
        until: searchWindow.until,
        cursor,
        limit: Number(requestedFilters.pageSize),
      });
      setLogs(result);
      if (!preserveSelection || !result.logs.some(item => item.logId === selected?.logId)) setSelected(null);
    } catch (cause) {
      setError(operationError(cause));
    } finally {
      setLoading(false);
      refreshInFlight.current = false;
    }
  }

  async function loadSupportingViews() {
    try {
      const [observed, retained, sessions] = await Promise.all([
        client.getObservability(), client.getRetention(), client.getDiagnosticSessions(),
      ]);
      setObservability(observed);
      setRetention(retained);
      setDiagnostics(sessions);
    } catch (cause) {
      setError(operationError(cause));
    }
  }

  useEffect(() => { void search(); void loadSupportingViews(); }, [client]);
  useEffect(() => {
    if (!autoRefresh || currentCursor || correlationMode) return undefined;
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") void search(null, true);
    }, 15_000);
    return () => window.clearInterval(timer);
  }, [autoRefresh, currentCursor, correlationMode, filters]);

  function updateFilter<K extends keyof FilterState>(key: K, value: FilterState[K]) {
    setFilters(current => Object.freeze({ ...current, [key]: value }));
    setCursorStack(Object.freeze([null]));
    setLogs(null);
    setSelected(null);
  }

  function updatePageSize(value: FilterState["pageSize"]) {
    const requestedFilters = Object.freeze({ ...filters, pageSize: value });
    setFilters(requestedFilters);
    setCursorStack(Object.freeze([null]));
    setSelected(null);
    void search(null, false, requestedFilters);
  }

  function toggleService(serviceId: string) {
    updateFilter("serviceIds", filters.serviceIds.includes(serviceId)
      ? Object.freeze(filters.serviceIds.filter(item => item !== serviceId))
      : Object.freeze([...filters.serviceIds, serviceId]));
  }

  async function showDetail(item: OperationsLogEntry) {
    setSelected(item);
    try { setSelected(await client.getLogDetail(item.serviceId, item.logId)); }
    catch (cause) { setError(operationError(cause)); }
  }

  async function openTimeline(item: OperationsLogEntry) {
    const type = item.traceId ? "trace_id" : item.requestId ? "request_id" : item.jobId ? "job_id" : "";
    const value = item.traceId ?? item.requestId ?? item.jobId ?? "";
    if (!type || !value) return;
    const timelineFilters = Object.freeze({ ...filters, correlationType: type, correlationValue: value });
    setFilters(timelineFilters);
    setCursorStack(Object.freeze([null]));
    await search(null, false, timelineFilters);
  }

  const logPanel = <LogPanel
    filters={filters}
    logs={logs}
    selected={selected}
    loading={loading}
    error={error}
    correlationMode={correlationMode}
    autoRefresh={autoRefresh}
    canGoBack={cursorStack.length > 1}
    pageNumber={cursorStack.length}
    onToggleService={toggleService}
    onFilter={updateFilter}
    onSearch={() => { setCursorStack(Object.freeze([null])); void search(); }}
    onSelect={item => void showDetail(item)}
    onTimeline={item => void openTimeline(item)}
    onAutoRefresh={setAutoRefresh}
    onPageSize={updatePageSize}
    onNext={() => {
      if (!logs?.nextCursor) return;
      setAutoRefresh(false);
      setCursorStack(current => Object.freeze([...current, logs.nextCursor]));
      void search(logs.nextCursor, false, filters, searchWindowRef.current);
    }}
    onPrevious={() => {
      if (cursorStack.length <= 1) return;
      const previous = cursorStack[cursorStack.length - 2] ?? null;
      setCursorStack(current => Object.freeze(current.slice(0, -1)));
      void search(previous, false, filters, searchWindowRef.current);
    }}
  />;

  return (
    <section className={styles.workspace} aria-labelledby="platform-operations-title">
      <div className={styles.workspaceHeader}>
        <div><span>Platform Administration</span><h2 id="platform-operations-title">Platform 운영</h2></div>
        <Button variant="ghost" size="sm" leadingIcon={<RefreshCw aria-hidden="true" size={16} />} disabled={loading} onClick={() => { void search(currentCursor, true, filters, currentCursor ? searchWindowRef.current : null); void loadSupportingViews(); }}>전체 새로고침</Button>
      </div>
      <div className={styles.tabsBoundary}>
        <Tabs label="Platform 운영 보기" defaultValue="logs" items={[
          { id: "logs", label: "운영 로그", count: logs?.logs.length, content: logPanel },
          { id: "signals", label: "SLO·Alert·Incident", count: observability?.alerts.length, content: <SignalPanel value={observability} canControl={canControl} client={client} onChanged={loadSupportingViews} /> },
          { id: "retention", label: "보존·진단 증적", content: <RetentionPanel retention={retention} diagnostics={diagnostics} canControl={canControl} client={client} onChanged={loadSupportingViews} /> },
        ]} />
      </div>
    </section>
  );
}

function LogPanel({ filters, logs, selected, loading, error, correlationMode, autoRefresh, canGoBack, pageNumber, onToggleService, onFilter, onSearch, onSelect, onTimeline, onAutoRefresh, onPageSize, onNext, onPrevious }: {
  readonly filters: FilterState; readonly logs: OperationsLogPage | null; readonly selected: OperationsLogEntry | null;
  readonly loading: boolean; readonly error: string | null; readonly correlationMode: boolean; readonly autoRefresh: boolean; readonly canGoBack: boolean; readonly pageNumber: number;
  readonly onToggleService: (value: string) => void; readonly onFilter: <K extends keyof FilterState>(key: K, value: FilterState[K]) => void;
  readonly onSearch: () => void; readonly onSelect: (item: OperationsLogEntry) => void; readonly onTimeline: (item: OperationsLogEntry) => void;
  readonly onAutoRefresh: (value: boolean) => void; readonly onPageSize: (value: FilterState["pageSize"]) => void; readonly onNext: () => void; readonly onPrevious: () => void;
}) {
  return <div className={styles.logWorkspace}>
    <div className={styles.filterBar}>
      <Select label="기간" value={filters.hours} onChange={event => onFilter("hours", event.target.value)}><option value="1">최근 1시간</option><option value="6">최근 6시간</option><option value="24">최근 24시간</option></Select>
      <Select label="Severity" value={filters.severity} onChange={event => onFilter("severity", event.target.value)}><option value="">전체</option><option value="DEBUG">DEBUG</option><option value="INFO">INFO</option><option value="WARNING">WARNING</option><option value="ERROR">ERROR</option><option value="CRITICAL">CRITICAL</option></Select>
      <Input label="Event code" value={filters.eventCode} maxLength={128} onChange={event => onFilter("eventCode", event.target.value)} />
      <Select label="Correlation" value={filters.correlationType} onChange={event => onFilter("correlationType", event.target.value as FilterState["correlationType"])}><option value="">사용 안 함</option><option value="trace_id">Trace ID</option><option value="request_id">Request ID</option><option value="job_id">Job ID</option></Select>
      <Input label="Correlation ID" value={filters.correlationValue} disabled={!filters.correlationType} onChange={event => onFilter("correlationValue", event.target.value)} />
      <Button leadingIcon={<Search aria-hidden="true" size={16} />} disabled={loading} onClick={onSearch}>검색</Button>
    </div>
    <fieldset className={styles.serviceSelector} disabled={correlationMode}><legend>{correlationMode ? "Correlation 검색: 전체 owner-service" : "검색 서비스"}</legend>{OWNER_SERVICE_IDS.map(serviceId => <Checkbox key={serviceId} label={SERVICE_LABELS[serviceId]} checked={correlationMode || filters.serviceIds.includes(serviceId)} onChange={() => onToggleService(serviceId)} />)}</fieldset>
    <div className={styles.sourceStrip} aria-label="로그 source 상태">{Object.entries(logs?.sourceStatuses ?? {}).map(([serviceId, status]) => <div key={serviceId}><strong>{SERVICE_LABELS[serviceId]}</strong><StatusPill tone={sourceTone(status.status)}>{sourceLabel(status.status)}</StatusPill></div>)}</div>
    <div className={styles.toolbar}><Checkbox label="자동 새로고침" checked={autoRefresh} disabled={correlationMode || pageNumber > 1} onChange={event => onAutoRefresh(event.target.checked)} /><span><Clock3 aria-hidden="true" size={14} /> Asia/Seoul · YYYY-MM-DD HH:mm:ss</span>{logs?.projectionStatus === "DEGRADED" ? <StatusPill tone="warning">PARTIAL</StatusPill> : null}</div>
    {error ? <div className={styles.error} role="alert">{error}</div> : null}
    {!logs || (!loading && logs.logs.length === 0) ? <EmptyState title={loading ? "로그를 검색하고 있습니다" : "조건에 맞는 로그가 없습니다"} description="기간과 서비스 선택을 확인해 주세요." /> : <div className={styles.tableScroll}><table className={styles.logTable}><thead><tr><th>시간</th><th>Severity</th><th>서비스</th><th>Event code</th><th>메시지</th><th>Correlation</th><th>Outcome</th></tr></thead><tbody>{logs.logs.map(item => <tr key={`${item.serviceId}:${item.logId}`} className={selected?.logId === item.logId ? styles.selectedRow : undefined} onClick={() => onSelect(item)}><td>{formatTimestamp(item.observedAt)}</td><td><span className={styles.severity}><AlertTriangle aria-hidden="true" size={14} />{item.severity}</span></td><td>{SERVICE_LABELS[item.serviceId]}</td><td title={item.eventCode ?? "-"}>{item.eventCode ?? "-"}</td><td title={item.message}>{item.message}</td><td title={item.traceId ?? item.requestId ?? item.jobId ?? "-"}>{shortRef(item.traceId ?? item.requestId ?? item.jobId)}</td><td>{item.outcome ?? "-"}</td></tr>)}</tbody></table></div>}
    <nav className={styles.pagination} aria-label="운영 로그 페이지">
      <div className={styles.pageSize}><Select label="페이지당 표시" value={filters.pageSize} onChange={event => onPageSize(event.target.value as FilterState["pageSize"])}><option value="25">25건</option><option value="50">50건</option><option value="100">100건</option></Select></div>
      <span className={styles.pageSummary} aria-live="polite">{pageNumber}페이지 · {logs?.logs.length ?? 0}건 표시</span>
      <div className={styles.pageActions}><Button variant="secondary" size="sm" leadingIcon={<ChevronLeft aria-hidden="true" size={16} />} disabled={!canGoBack || loading} onClick={onPrevious}>이전</Button><Button variant="secondary" size="sm" leadingIcon={<ChevronRight aria-hidden="true" size={16} />} disabled={!logs?.nextCursor || loading} onClick={onNext}>다음</Button></div>
    </nav>
    {selected ? <LogDetail item={selected} onTimeline={() => onTimeline(selected)} /> : null}
  </div>;
}

function LogDetail({ item, onTimeline }: { readonly item: OperationsLogEntry; readonly onTimeline: () => void }) {
  const correlation = item.traceId ?? item.requestId ?? item.jobId;
  return <aside className={styles.detail} aria-label="운영 로그 상세"><div><h3>로그 상세</h3>{correlation ? <Button variant="secondary" size="sm" onClick={onTimeline}>Cross-service timeline</Button> : null}</div><dl><div><dt>시간</dt><dd>{formatTimestamp(item.observedAt)}</dd></div><div><dt>서비스</dt><dd>{item.serviceId}</dd></div><div><dt>Event code</dt><dd>{item.eventCode ?? "-"}</dd></div><div><dt>Operation</dt><dd>{item.operation ?? "-"}</dd></div><div><dt>Tenant attribution</dt><dd>{item.tenantAttribution ?? "미분류"}</dd></div><div><dt>Trace</dt><dd>{item.traceId ?? "-"}</dd></div><div><dt>Request</dt><dd>{item.requestId ?? "-"}</dd></div><div><dt>Job</dt><dd>{item.jobId ?? "-"}</dd></div></dl><p>{item.message}</p></aside>;
}

function SignalPanel({ value, canControl, client, onChanged }: { readonly value: OperationsObservabilityProjection | null; readonly canControl: boolean; readonly client: OperationsClientPort; readonly onChanged: () => Promise<void> }) {
  if (!value) return <EmptyState title="SLO와 Alert 정보를 확인하고 있습니다" description="관측 정보가 준비되면 표시됩니다." />;
  return <div className={styles.signalPanel}><div className={styles.signalSummary}><strong>관측 상태</strong><StatusPill tone={sourceTone(value.status)}>{sourceLabel(value.status)}</StatusPill><span>SLO {value.slos.length}개 · Alert {value.alerts.length}개 · Incident 연결 {value.incidents.length}개</span></div><section><h3>SLO</h3><SafeObjectTable rows={value.slos} keys={["policy_id", "service_id", "status", "observed_at"]} /></section><section><h3>Alert와 Incident</h3>{value.alerts.length === 0 ? <EmptyState title="활성 Alert가 없습니다" description="구조화된 event code 기반 Alert가 여기에 표시됩니다." /> : <div className={styles.alertList}>{value.alerts.map((alert, index) => { const id = text(alert.alert_id) || `alert-${index}`; return <article key={id}><div><strong>{text(alert.policy_id) || id}</strong><StatusPill tone={sourceTone(text(alert.state))}>{sourceLabel(text(alert.state))}</StatusPill></div><p>{text(alert.safe_message) || "관련 로그와 runbook을 확인해 주세요."}</p>{canControl ? <div><Button size="sm" variant="secondary" onClick={() => void client.acknowledgeAlert(id, "browser-session").then(onChanged)}>확인</Button><Button size="sm" variant="ghost" onClick={() => void client.suppressAlert(id, 900, "OPERATOR_REVIEW").then(onChanged)}>15분 억제</Button></div> : null}</article>; })}</div>}</section></div>;
}

function RetentionPanel({ retention, diagnostics, canControl, client, onChanged }: { readonly retention: OperationsRetentionProjection | null; readonly diagnostics: OperationsDiagnosticSessionProjection | null; readonly canControl: boolean; readonly client: OperationsClientPort; readonly onChanged: () => Promise<void> }) {
  return <div className={styles.retentionPanel}><section><h3>Owner별 로그 보존</h3>{retention ? <><div className={styles.signalSummary}><StatusPill tone={sourceTone(retention.projectionStatus)}>{sourceLabel(retention.projectionStatus)}</StatusPill><span>삭제 후보 {retention.totalCandidateCount}건 · 실행 이력 {retention.history.length}건</span></div><SafeObjectTable rows={Object.entries(retention.sourceStatuses).map(([service_id, value]) => ({ service_id, ...value }))} keys={["service_id", "status", "candidate_count", "deleted_count"]} />{canControl ? <Button variant="secondary" size="sm" onClick={() => void client.purgeLogs("nex-ae-api", { retention_cutoff: new Date(Date.now() - 30 * 86_400_000).toISOString(), retention_days: 30, dry_run: true, delete_enabled: false, idempotency_key: `web-dry-run-${Date.now()}` }).then(onChanged)}>AE dry-run 다시 실행</Button> : null}</> : <EmptyState title="보존 정책을 확인하고 있습니다" description="Owner 서비스의 보존 상태가 표시됩니다." />}</section><section><h3>진단 증적 세션</h3>{diagnostics?.sessions.length ? <table className={styles.logTable}><thead><tr><th>Session</th><th>Mode</th><th>생성 시간</th><th>무결성</th><th>파일</th><th>보존</th></tr></thead><tbody>{diagnostics.sessions.map(session => <tr key={session.sessionId}><td>{session.sessionId}</td><td>{session.mode}</td><td>{session.createdAt ? formatTimestamp(session.createdAt) : "-"}</td><td>{session.integrityStatus}</td><td>{session.evidenceFileCount}</td><td>{session.retentionDays == null ? "-" : `${session.retentionDays}일`}</td></tr>)}</tbody></table> : <EmptyState title="진단 증적 세션이 없습니다" description={`현재 evidence mode: ${diagnostics?.evidenceMode ?? "OFF"}`} />}</section></div>;
}

function SafeObjectTable({ rows, keys }: { readonly rows: readonly Readonly<Record<string, unknown>>[]; readonly keys: readonly string[] }) {
  if (!rows.length) return <EmptyState title="표시할 항목이 없습니다" description="새 관측 결과가 여기에 표시됩니다." />;
  return <div className={styles.tableScroll}><table className={styles.logTable}><thead><tr>{keys.map(key => <th key={key}>{key}</th>)}</tr></thead><tbody>{rows.map((row, index) => <tr key={text(row.id) || text(row.alert_id) || text(row.policy_id) || String(index)}>{keys.map(key => <td key={key}>{text(row[key]) || "-"}</td>)}</tr>)}</tbody></table></div>;
}

function formatTimestamp(value: string) {
  const parts = Object.fromEntries(new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Seoul", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23" }).formatToParts(new Date(value)).map(part => [part.type, part.value]));
  return `${parts.year}-${parts.month}-${parts.day} ${parts.hour}:${parts.minute}:${parts.second}`;
}
function shortRef(value: string | null) { return value ? (value.length > 18 ? `${value.slice(0, 8)}…${value.slice(-6)}` : value) : "-"; }
function sourceTone(status: string): "success" | "warning" | "danger" | "neutral" { if (["READY", "HEALTHY", "AVAILABLE", "EMPTY"].includes(status)) return "success"; if (["DEGRADED", "AT_RISK", "ACKNOWLEDGED", "SUPPRESSED"].includes(status)) return "warning"; if (["UNAVAILABLE", "BREACHED", "FIRING", "DENIED"].includes(status)) return "danger"; return "neutral"; }
function sourceLabel(status: string) { return ({ READY: "정상", HEALTHY: "정상", AVAILABLE: "수집 가능", EMPTY: "결과 없음", DEGRADED: "부분 장애", UNAVAILABLE: "사용 불가", NOT_CONFIGURED: "미설정", DENIED: "권한 거부", FIRING: "발생", ACKNOWLEDGED: "확인됨", SUPPRESSED: "억제됨" } as Record<string, string>)[status] ?? (status || "미확인"); }
function operationError(cause: unknown) { return cause instanceof Error ? cause.message : "운영 정보를 불러오지 못했습니다."; }
function text(value: unknown) { if (typeof value === "string") return value; if (typeof value === "number" || typeof value === "boolean") return String(value); return ""; }
