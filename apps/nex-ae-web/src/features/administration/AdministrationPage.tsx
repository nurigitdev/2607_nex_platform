import { RefreshCw, ShieldCheck, UserPlus } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";

import type { AdministrationCapabilities, AdministrationClientPort } from "../../app/api/administrationClientPort";
import { Button, DataTable, EmptyState, Input, Select, StatusPill, Tabs } from "../../design-system/components";
import styles from "./AdministrationPage.module.css";

export function PlatformAdministrationPage({ client }: { readonly client: AdministrationClientPort | null }) {
  const [capabilities, setCapabilities] = useState<AdministrationCapabilities | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => { void loadCapabilities(client, setCapabilities, setError); }, [client]);
  if (!client || !capabilities) return <AdministrationLoading error={error} />;
  const selectedClient = client;
  if (!capabilities.platformTenantAdmin && !capabilities.platformObserve && !capabilities.platformControl) {
    return <AdministrationDenied />;
  }

  async function provision(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    await runAction(async () => selectedClient.provisionTenant({
      command_id: crypto.randomUUID(),
      tenant_id: text(values, "tenant_id"),
      display_name: text(values, "display_name"),
      first_admin_subject_id: text(values, "first_admin_subject_id"),
      first_admin_display_name: text(values, "first_admin_display_name"),
      credential_bootstrap_ref: text(values, "credential_bootstrap_ref"),
      metadata: {},
    }), "Tenant와 최초 관리자를 생성했습니다.", setMessage, setError);
  }

  async function transition(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    const tenantId = text(values, "target_tenant_id");
    await runAction(async () => selectedClient.transitionTenant(tenantId, {
      command_id: crypto.randomUUID(),
      target_state: text(values, "target_state"),
      expected_revision: number(values, "expected_revision"),
      reason_code: text(values, "reason_code"),
    }), "Tenant 상태를 변경했습니다.", setMessage, setError);
  }

  return (
    <section className={styles.page} aria-labelledby="platform-administration-title">
      <PageHeader eyebrow="Administration" title="Platform 관리" description="Tenant 생명주기와 공유 Platform 운영 권한을 관리합니다." />
      <Notice message={message} error={error} />
      {capabilities.platformTenantAdmin ? <div className={styles.columns}>
        <form className={styles.panel} onSubmit={event => void provision(event)}>
          <h2>Tenant 생성</h2>
          <Input name="tenant_id" label="Tenant ID" required />
          <Input name="display_name" label="Tenant 이름" required />
          <Input name="first_admin_subject_id" label="최초 관리자 사번" required />
          <Input name="first_admin_display_name" label="최초 관리자 이름" required />
          <Input name="credential_bootstrap_ref" label="최초 관리자 Credential Bootstrap Ref" required />
          <Button type="submit" leadingIcon={<UserPlus aria-hidden="true" size={16} />}>Tenant 생성</Button>
        </form>
        <form className={styles.panel} onSubmit={event => void transition(event)}>
          <h2>Tenant 상태 변경</h2>
          <Input name="target_tenant_id" label="Tenant ID" required />
          <Select name="target_state" label="변경 상태" required defaultValue="SUSPENDED">
            <option value="ACTIVE">활성</option><option value="SUSPENDED">정지</option><option value="RETIRED">퇴역</option>
          </Select>
          <Input name="expected_revision" type="number" min="1" defaultValue="1" label="현재 Revision" required />
          <Input name="reason_code" label="변경 사유 코드" required />
          <Button type="submit" variant="secondary">상태 변경</Button>
        </form>
      </div> : null}
      <section className={styles.panel}>
        <h2>운영 권한</h2>
        <dl className={styles.authorities}>
          <Authority label="Platform 관측" active={capabilities.platformObserve} />
          <Authority label="Platform 제어" active={capabilities.platformControl} />
          <Authority label="Tenant 생명주기" active={capabilities.platformTenantAdmin} />
        </dl>
      </section>
    </section>
  );
}

export function TenantAdministrationPage({ client }: { readonly client: AdministrationClientPort | null }) {
  const [capabilities, setCapabilities] = useState<AdministrationCapabilities | null>(null);
  const [authorization, setAuthorization] = useState<Record<string, unknown> | null>(null);
  const [accessEvents, setAccessEvents] = useState<readonly Record<string, unknown>[]>([]);
  const [observability, setObservability] = useState<Record<string, unknown> | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function refresh() {
    if (!client) return;
    setError(null);
    try {
      const next = await client.getCapabilities();
      setCapabilities(next);
      const [auth, events, status] = await Promise.all([
        next.tenantAuthorizationRead ? client.getAuthorization(next.tenantId) : Promise.resolve(null),
        next.tenantAuditRead ? client.getAccessEvents(next.tenantId) : Promise.resolve([]),
        next.tenantObserve ? client.getObservability(next.tenantId) : Promise.resolve(null),
      ]);
      setAuthorization(auth); setAccessEvents(events); setObservability(status);
    } catch (cause) { setError(errorMessage(cause)); }
  }
  useEffect(() => { void refresh(); }, [client]);
  if (!client || !capabilities) return <AdministrationLoading error={error} />;
  const visible = capabilities.tenantIdentityAdmin || capabilities.tenantAuthorizationAdmin || capabilities.tenantAuthorizationRead || capabilities.tenantAuditRead || capabilities.tenantObserve;
  if (!visible) return <AdministrationDenied />;

  const action = async (operation: () => Promise<unknown>, success: string) => {
    await runAction(operation, success, setMessage, setError);
    await refresh();
  };
  const items = [
    capabilities.tenantIdentityAdmin ? { id: "accounts", label: "사용자 계정", content: <AccountAdministration tenantId={capabilities.tenantId} client={client} onAction={action} /> } : null,
    capabilities.tenantAuthorizationRead || capabilities.tenantAuthorizationAdmin ? { id: "permissions", label: "Role과 Group", content: <AuthorizationAdministration tenantId={capabilities.tenantId} client={client} capabilities={capabilities} snapshot={authorization} onAction={action} /> } : null,
    capabilities.tenantAuditRead ? { id: "access", label: "접속 이력", count: accessEvents.length, content: <AccessHistory events={accessEvents} /> } : null,
    capabilities.tenantObserve ? { id: "status", label: "서비스 상태", content: <TenantServiceStatus projection={observability} /> } : null,
  ].filter((item): item is NonNullable<typeof item> => item !== null);

  return (
    <section className={styles.page} aria-labelledby="tenant-administration-title">
      <div className={styles.headingRow}>
        <PageHeader eyebrow={capabilities.tenantId} title="Tenant 관리" description="사용자, 권한, 접속 이력과 Tenant 범위 운영 상태를 관리합니다." />
        <Button variant="ghost" size="sm" leadingIcon={<RefreshCw aria-hidden="true" size={16} />} onClick={() => void refresh()}>새로고침</Button>
      </div>
      <Notice message={message} error={error} />
      <Tabs items={items} defaultValue={items[0].id} label="Tenant 관리 화면" />
    </section>
  );
}

function AccountAdministration({ tenantId, client, onAction }: { readonly tenantId: string; readonly client: AdministrationClientPort; readonly onAction: (operation: () => Promise<unknown>, success: string) => Promise<void> }) {
  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const values = new FormData(event.currentTarget);
    await onAction(() => client.createUser(tenantId, {
      command_id: crypto.randomUUID(), subject_id: text(values, "subject_id"), display_name: text(values, "display_name"), credential_bootstrap_ref: text(values, "credential_bootstrap_ref"), authority_profile: text(values, "authority_profile"), metadata: {},
    }), "사용자 계정을 추가했습니다.");
  }
  async function lifecycle(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const values = new FormData(event.currentTarget); const subjectId = text(values, "subject_id");
    await onAction(() => client.transitionUser(tenantId, subjectId, {
      command_id: crypto.randomUUID(), target_state: text(values, "target_state"), expected_subject_revision: number(values, "subject_revision"), expected_membership_revision: number(values, "membership_revision"), reason_code: text(values, "reason_code"),
    }), "사용자 상태를 변경했습니다. 기존 기록은 보존됩니다.");
  }
  return <div className={styles.columns}>
    <form className={styles.panel} onSubmit={event => void create(event)}><h2>사용자 추가</h2><Input name="subject_id" label="사번" required /><Input name="display_name" label="이름" required /><Select name="authority_profile" label="권한 프로필" defaultValue="ORDINARY_USER" required><option value="ORDINARY_USER">일반 사용자</option><option value="BUSINESS_APPROVER">업무 승인자</option><option value="ACCOUNTING_APPROVER">회계 승인자</option><option value="TENANT_OPERATOR">Tenant 운영자</option><option value="TENANT_ADMIN">Tenant 관리자</option></Select><Input name="credential_bootstrap_ref" label="Credential Bootstrap Ref" required /><Button type="submit" leadingIcon={<UserPlus aria-hidden="true" size={16} />}>사용자 추가</Button></form>
    <form className={styles.panel} onSubmit={event => void lifecycle(event)}><h2>사용자 활성 상태</h2><Input name="subject_id" label="사번" required /><Select name="target_state" label="변경 상태" defaultValue="SUSPENDED"><option value="ACTIVE">활성</option><option value="SUSPENDED">정지</option></Select><div className={styles.revisions}><Input name="subject_revision" type="number" min="1" defaultValue="1" label="사용자 Revision" required /><Input name="membership_revision" type="number" min="1" defaultValue="1" label="멤버십 Revision" required /></div><Input name="reason_code" label="변경 사유 코드" required /><Button type="submit" variant="secondary">상태 변경</Button><p>계정 삭제는 물리 삭제가 아니라 접근 정지로 처리됩니다.</p></form>
  </div>;
}

function AuthorizationAdministration({ tenantId, client, capabilities, snapshot, onAction }: { readonly tenantId: string; readonly client: AdministrationClientPort; readonly capabilities: AdministrationCapabilities; readonly snapshot: Record<string, unknown> | null; readonly onAction: (operation: () => Promise<unknown>, success: string) => Promise<void> }) {
  const roles = records(snapshot?.roles); const groups = records(snapshot?.groups);
  async function role(event: FormEvent<HTMLFormElement>) { event.preventDefault(); const values = new FormData(event.currentTarget); const roleId = text(values, "role_id"); await onAction(() => client.upsertRole(tenantId, roleId, { command_id: crypto.randomUUID(), display_name: text(values, "display_name"), status: "ACTIVE", scopes: text(values, "scopes").split(",").map(item => item.trim()).filter(Boolean), metadata: {} }), "Role을 저장했습니다."); }
  async function group(event: FormEvent<HTMLFormElement>) { event.preventDefault(); const values = new FormData(event.currentTarget); const groupId = text(values, "group_id"); await onAction(() => client.upsertGroup(tenantId, groupId, { command_id: crypto.randomUUID(), display_name: text(values, "display_name"), status: "ACTIVE", metadata: {} }), "Group을 저장했습니다."); }
  return <div className={styles.stack}>
    <div className={styles.columns}>
      <section className={styles.panel}><h2>Role</h2><DataTable caption="Tenant Role" rows={roles} rowKey={row => String(row.role_id ?? row.display_name ?? JSON.stringify(row))} columns={[{ key: "id", header: "Role ID", cell: row => value(row.role_id) }, { key: "name", header: "이름", cell: row => value(row.display_name) }, { key: "state", header: "상태", cell: row => value(row.status) }]} /></section>
      <section className={styles.panel}><h2>Group</h2><DataTable caption="Tenant Group" rows={groups} rowKey={row => String(row.group_id ?? row.display_name ?? JSON.stringify(row))} columns={[{ key: "id", header: "Group ID", cell: row => value(row.group_id) }, { key: "name", header: "이름", cell: row => value(row.display_name) }, { key: "state", header: "상태", cell: row => value(row.status) }]} /></section>
    </div>
    {capabilities.tenantAuthorizationAdmin ? <div className={styles.columns}>
      <form className={styles.panel} onSubmit={event => void role(event)}><h2>Role 추가·변경</h2><Input name="role_id" label="Role ID" required /><Input name="display_name" label="Role 이름" required /><Input name="scopes" label="위임 Scope" hint="쉼표로 구분합니다." required /><Button type="submit" leadingIcon={<ShieldCheck aria-hidden="true" size={16} />}>Role 저장</Button></form>
      <form className={styles.panel} onSubmit={event => void group(event)}><h2>Group 추가·변경</h2><Input name="group_id" label="Group ID" required /><Input name="display_name" label="Group 이름" required /><Button type="submit">Group 저장</Button></form>
    </div> : null}
  </div>;
}

function AccessHistory({ events }: { readonly events: readonly Record<string, unknown>[] }) {
  if (events.length === 0) return <EmptyState title="접속 이력이 없습니다" description="로그인, 로그아웃, 만료 및 관리자 강제종료 이력이 표시됩니다." />;
  return <section className={styles.panel}><h2>최근 접속 이력</h2><DataTable caption="접속 이력" rows={events} rowKey={row => String(row.event_id ?? `${accessAccount(row)}:${value(row.occurred_at ?? row.created_at)}:${value(row.event_type)}`)} columns={[{ key: "time", header: "시간", cell: row => formatAuditDateTime(row.occurred_at ?? row.created_at) }, { key: "account", header: "계정", cell: accessAccount }, { key: "name", header: "이름", cell: row => value(object(row.subject_identity).display_name) }, { key: "event", header: "이벤트", cell: row => value(row.event_type) }, { key: "outcome", header: "결과", cell: row => value(row.outcome) }]} /></section>;
}

function TenantServiceStatus({ projection }: { readonly projection: Record<string, unknown> | null }) {
  if (!projection) return <EmptyState title="서비스 상태를 확인할 수 없습니다" description="잠시 후 새로고침해 주세요." />;
  const services = object(projection.services); const cx = object(services["nex-cx"]); const mo = object(services["nex-mo"]); const storage = object(cx.storage); const index = object(cx.index); const capabilities = records(mo.capabilities);
  return <div className={styles.stack}><div className={styles.columns}><section className={styles.panel}><h2>CX 저장·색인</h2><StatusPill tone={tone(value(cx.availability))}>{label(value(cx.availability))}</StatusPill><dl className={styles.metrics}><div><dt>활성 문서</dt><dd>{value(storage.active_document_count)}</dd></div><div><dt>사용량</dt><dd>{formatBytes(storage.active_storage_bytes)}</dd></div><div><dt>색인 상태</dt><dd>{label(value(index.status))}</dd></div><div><dt>Chunk</dt><dd>{value(index.chunk_count)}</dd></div></dl></section><section className={styles.panel}><h2>MO Capability</h2><StatusPill tone={tone(value(mo.availability))}>{label(value(mo.availability))}</StatusPill><ul className={styles.capabilities}>{capabilities.map((item, indexValue) => <li key={`${value(item.capability)}-${indexValue}`}><span>{value(item.capability)}</span><strong>{label(value(item.availability))}</strong></li>)}</ul></section></div><p className={styles.privacy}>Provider 내부 상세, 모델 식별 정보, private content와 다른 Tenant 정보는 표시하지 않습니다.</p></div>;
}

function PageHeader({ eyebrow, title, description }: { readonly eyebrow: string; readonly title: string; readonly description: string }) { return <header className={styles.pageHeader}><span>{eyebrow}</span><h1 id={`${title === "Platform 관리" ? "platform" : "tenant"}-administration-title`}>{title}</h1><p>{description}</p></header>; }
function AdministrationLoading({ error }: { readonly error: string | null }) { return <section className={styles.page}>{error ? <div className={styles.error} role="alert">{error}</div> : <EmptyState title="관리 권한을 확인하고 있습니다" description="OA 권한 확인이 완료되면 관리 화면이 표시됩니다." />}</section>; }
function AdministrationDenied() { return <section className={styles.page}><div className={styles.error} role="alert">이 관리 화면에 접근할 권한이 없습니다.</div></section>; }
function Notice({ message, error }: { readonly message: string | null; readonly error: string | null }) { return <>{message ? <div className={styles.success} role="status">{message}</div> : null}{error ? <div className={styles.error} role="alert">{error}</div> : null}</>; }
function Authority({ label: authorityLabel, active }: { readonly label: string; readonly active: boolean }) { return <div><dt>{authorityLabel}</dt><dd><StatusPill tone={active ? "success" : "neutral"}>{active ? "허용" : "없음"}</StatusPill></dd></div>; }

async function loadCapabilities(client: AdministrationClientPort | null, setter: (value: AdministrationCapabilities) => void, errorSetter: (value: string) => void) { if (!client) return; try { setter(await client.getCapabilities()); } catch (cause) { errorSetter(errorMessage(cause)); } }
async function runAction(operation: () => Promise<unknown>, success: string, messageSetter: (value: string | null) => void, errorSetter: (value: string | null) => void) { messageSetter(null); errorSetter(null); try { await operation(); messageSetter(success); } catch (cause) { errorSetter(errorMessage(cause)); } }
function text(values: FormData, name: string) { return String(values.get(name) ?? "").trim(); }
function number(values: FormData, name: string) { return Number(text(values, name)); }
function records(value: unknown): readonly Record<string, unknown>[] { return Array.isArray(value) ? value.filter((item): item is Record<string, unknown> => Boolean(item) && typeof item === "object" && !Array.isArray(item)) : []; }
function object(value: unknown): Record<string, unknown> { return Boolean(value) && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : {}; }
function value(item: unknown) { return typeof item === "string" || typeof item === "number" ? String(item) : "-"; }
function errorMessage(cause: unknown) { return cause instanceof Error ? cause.message : "관리 요청을 처리하지 못했습니다."; }
function formatBytes(valueToFormat: unknown) { const bytes = typeof valueToFormat === "number" ? valueToFormat : Number(valueToFormat); if (!Number.isFinite(bytes)) return "-"; if (bytes < 1024) return `${bytes} B`; return `${(bytes / 1024).toFixed(1)} KB`; }
function accessAccount(row: Record<string, unknown>) { const identity = object(row.subject_identity); const subjectRef = object(row.subject_ref); return value(identity.account_id ?? subjectRef.id ?? row.subject_id); }
function formatAuditDateTime(valueToFormat: unknown) {
  if (typeof valueToFormat !== "string") return "-";
  const date = new Date(valueToFormat);
  if (Number.isNaN(date.valueOf())) return "-";
  const parts = Object.fromEntries(new Intl.DateTimeFormat("en-GB", { year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23", timeZone: "Asia/Seoul" }).formatToParts(date).map(part => [part.type, part.value]));
  return `${parts.year}-${parts.month}-${parts.day} ${parts.hour}:${parts.minute}:${parts.second}`;
}
function label(status: string) { return ({ AVAILABLE: "사용 가능", DEGRADED: "주의", UNAVAILABLE: "사용 불가", NOT_OBSERVED: "미확인", READY: "준비됨", EMPTY: "비어 있음", PARTIAL: "일부 완료" } as Record<string, string>)[status] ?? status; }
function tone(status: string): "success" | "warning" | "danger" | "neutral" { if (["AVAILABLE", "READY"].includes(status)) return "success"; if (["DEGRADED", "PARTIAL"].includes(status)) return "warning"; if (status === "UNAVAILABLE") return "danger"; return "neutral"; }
