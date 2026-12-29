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
  const [organization, setOrganization] = useState<Record<string, unknown> | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function refresh() {
    if (!client) return;
    setError(null);
    try {
      const next = await client.getCapabilities();
      setCapabilities(next);
      const results = await Promise.allSettled([
        next.tenantAuthorizationRead
          ? client.getAuthorization(next.tenantId).then(setAuthorization)
          : Promise.resolve(setAuthorization(null)),
        next.tenantAuditRead
          ? client.getAccessEvents(next.tenantId).then(setAccessEvents)
          : Promise.resolve(setAccessEvents([])),
        next.tenantObserve
          ? client.getObservability(next.tenantId).then(setObservability)
          : Promise.resolve(setObservability(null)),
        next.tenantOrganizationRead
          ? client.getOrganization(next.tenantId).then(setOrganization)
          : Promise.resolve(setOrganization(null)),
      ]);
      const failure = results.find(result => result.status === "rejected");
      if (failure?.status === "rejected") setError(errorMessage(failure.reason));
    } catch (cause) { setError(errorMessage(cause)); }
  }
  useEffect(() => { void refresh(); }, [client]);
  if (!client || !capabilities) return <AdministrationLoading error={error} />;
  const visible = capabilities.tenantIdentityAdmin || capabilities.tenantAuthorizationAdmin || capabilities.tenantAuthorizationRead || capabilities.tenantOrganizationRead || capabilities.tenantAuditRead || capabilities.tenantObserve;
  if (!visible) return <AdministrationDenied />;

  const action = async (operation: () => Promise<unknown>, success: string) => {
    await runAction(operation, success, setMessage, setError);
    await refresh();
  };
  const items = [
    capabilities.tenantIdentityAdmin ? { id: "accounts", label: "사용자 계정", content: <AccountAdministration tenantId={capabilities.tenantId} client={client} onAction={action} /> } : null,
    capabilities.tenantAuthorizationRead || capabilities.tenantAuthorizationAdmin ? { id: "permissions", label: "Role과 Group", content: <AuthorizationAdministration tenantId={capabilities.tenantId} client={client} capabilities={capabilities} snapshot={authorization} onAction={action} /> } : null,
    capabilities.tenantOrganizationRead ? { id: "organization", label: "조직도", content: <OrganizationAdministration tenantId={capabilities.tenantId} client={client} canAdmin={capabilities.tenantOrganizationAdmin} snapshot={organization} onAction={action} /> } : null,
    capabilities.tenantAuditRead ? { id: "access", label: "접속 이력", count: accessEvents.length, content: <AccessHistory events={accessEvents} /> } : null,
    capabilities.tenantObserve ? { id: "status", label: "서비스 상태", content: <TenantServiceStatus tenantId={capabilities.tenantId} client={client} projection={observability} /> } : null,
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
    <form className={styles.panel} onSubmit={event => void create(event)}><h2>사용자 추가</h2><Input name="subject_id" label="사번" required /><Input name="display_name" label="이름" required /><Select name="authority_profile" label="권한 프로필" defaultValue="ORDINARY_USER" required><option value="ORDINARY_USER">일반 사용자</option><option value="BUSINESS_APPROVER">업무 승인자</option><option value="ACCOUNTING_APPROVER">회계 승인자</option><option value="TENANT_OPERATOR">Tenant 운영자</option><option value="TENANT_ADMIN">Tenant 관리자</option><option value="ATTENDANCE_EMPLOYEE">근태 본인 조회</option><option value="ATTENDANCE_MANAGER">근태 조직 조회</option><option value="ATTENDANCE_OPERATOR">근태 월마감 운영</option><option value="ATTENDANCE_ADMINISTRATOR">근태 설정 관리자</option><option value="HR_DOCUMENT_REQUESTER">HR 문서 신청</option><option value="HR_CONSENT_APPROVER">HR 합의 승인자</option><option value="LEAVE_CANCELLATION_EMPLOYEE">휴가 취소 신청</option><option value="LEAVE_CANCELLATION_OPERATOR">휴가 취소 반영 복구</option></Select><Input name="credential_bootstrap_ref" label="Credential Bootstrap Ref" required /><Button type="submit" leadingIcon={<UserPlus aria-hidden="true" size={16} />}>사용자 추가</Button></form>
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

function OrganizationAdministration({ tenantId, client, canAdmin, snapshot, onAction }: { readonly tenantId: string; readonly client: AdministrationClientPort; readonly canAdmin: boolean; readonly snapshot: Record<string, unknown> | null; readonly onAction: (operation: () => Promise<unknown>, success: string) => Promise<void> }) {
  const units = orderedUnits(records(snapshot?.org_units));
  const positions = records(snapshot?.positions);
  const memberships = records(snapshot?.memberships);
  const assignments = records(snapshot?.position_assignments);
  const unitById = new Map(units.map(unit => [value(unit.org_unit_id), unit]));
  const positionById = new Map(positions.map(position => [value(position.position_id), position]));
  const activeUnits = units.filter(unit => value(unit.status) === "ACTIVE");
  const activePositions = positions.filter(position => value(position.status) === "ACTIVE");

  async function createUnit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const values = new FormData(event.currentTarget);
    await onAction(() => client.createOrgUnit(tenantId, { org_unit_id: crypto.randomUUID(), org_unit_code: text(values, "org_unit_code"), name: text(values, "name"), org_unit_type: text(values, "org_unit_type"), parent_org_unit_id: text(values, "parent_org_unit_id") || null, effective_from: new Date().toISOString() }), "조직 단위를 추가했습니다.");
  }
  async function createMembership(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const values = new FormData(event.currentTarget);
    await onAction(() => client.assignOrganizationMembership(tenantId, { org_membership_id: crypto.randomUUID(), org_unit_id: text(values, "org_unit_id"), principal_ref: { type: "oa.user", id: text(values, "principal_id") }, membership_kind: text(values, "membership_kind"), effective_from: new Date().toISOString() }), "사용자 소속을 배치했습니다.");
  }
  async function createPosition(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const values = new FormData(event.currentTarget);
    await onAction(() => client.createPosition(tenantId, { position_id: crypto.randomUUID(), org_unit_id: text(values, "org_unit_id"), position_type: text(values, "position_type") }), "조직 리더 직책을 추가했습니다.");
  }
  async function assignPosition(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const values = new FormData(event.currentTarget);
    await onAction(() => client.assignPosition(tenantId, { position_assignment_id: crypto.randomUUID(), position_id: text(values, "position_id"), principal_ref: { type: "oa.user", id: text(values, "principal_id") }, effective_from: new Date().toISOString() }), "리더 직책 담당자를 배치했습니다.");
  }

  if (!snapshot) return <EmptyState title="조직 정보를 불러올 수 없습니다" description="EOS 조직 저장소 상태를 확인한 후 새로고침해 주세요." />;
  return <div className={styles.stack}>
    <section className={styles.panel}>
      <h2>조직도</h2>
      {units.length === 0 ? <EmptyState title="등록된 조직이 없습니다" description="회사 조직부터 추가해 주세요." /> : <DataTable caption="Tenant 조직도" rows={units} rowKey={row => value(row.org_unit_id)} columns={[
        { key: "code", header: "조직 코드", cell: row => value(row.org_unit_code) },
        { key: "name", header: "조직", cell: row => <span className={styles.orgName} style={{ paddingInlineStart: `${unitDepth(row, unitById) * 20}px` }}>{value(row.name)}</span> },
        { key: "type", header: "유형", cell: row => organizationTypeLabel(value(row.org_unit_type)) },
        { key: "status", header: "상태", cell: row => <StatusPill tone={value(row.status) === "ACTIVE" ? "success" : "neutral"}>{value(row.status) === "ACTIVE" ? "활성" : "비활성"}</StatusPill> },
      ]} />}
    </section>
    <div className={styles.columns}>
      <section className={styles.panel}><h2>사용자 소속</h2><DataTable caption="조직 소속" rows={memberships} rowKey={row => value(row.org_membership_id)} columns={[{ key: "user", header: "계정", cell: row => value(row.principal_id) }, { key: "unit", header: "조직", cell: row => value(unitById.get(value(row.org_unit_id))?.name) }, { key: "kind", header: "구분", cell: row => value(row.membership_kind) === "PRIMARY" ? "주 소속" : "겸직" }, { key: "status", header: "상태", cell: row => value(row.status) === "ACTIVE" ? "활성" : "비활성" }]} /></section>
      <section className={styles.panel}><h2>리더 직책</h2><DataTable caption="리더 직책 담당자" rows={assignments} rowKey={row => value(row.position_assignment_id)} columns={[{ key: "position", header: "직책", cell: row => positionLabel(value(positionById.get(value(row.position_id))?.position_type)) }, { key: "unit", header: "조직", cell: row => value(unitById.get(value(positionById.get(value(row.position_id))?.org_unit_id))?.name) }, { key: "user", header: "계정", cell: row => value(row.principal_id) }, { key: "status", header: "상태", cell: row => value(row.status) === "ACTIVE" ? "활성" : "비활성" }]} /></section>
    </div>
    {canAdmin ? <div className={styles.columns}>
      <form className={styles.panel} onSubmit={event => void createUnit(event)}><h2>조직 추가</h2><Input name="org_unit_code" label="조직 코드" required /><Input name="name" label="조직 이름" required /><Select name="org_unit_type" label="조직 유형" defaultValue="TEAM" required><option value="COMPANY">회사</option><option value="GROUP">그룹</option><option value="TEAM">팀</option><option value="PART">파트</option></Select><Select name="parent_org_unit_id" label="상위 조직" defaultValue=""><option value="">상위 조직 없음</option>{activeUnits.map(unit => <option key={value(unit.org_unit_id)} value={value(unit.org_unit_id)}>{value(unit.org_unit_code)} · {value(unit.name)}</option>)}</Select><Button type="submit">조직 추가</Button></form>
      <form className={styles.panel} onSubmit={event => void createMembership(event)}><h2>사용자 소속 배치</h2><Input name="principal_id" label="사용자 계정" required /><Select name="org_unit_id" label="소속 조직" required defaultValue=""><option value="" disabled>조직 선택</option>{activeUnits.map(unit => <option key={value(unit.org_unit_id)} value={value(unit.org_unit_id)}>{value(unit.org_unit_code)} · {value(unit.name)}</option>)}</Select><Select name="membership_kind" label="소속 구분" defaultValue="PRIMARY" required><option value="PRIMARY">주 소속</option><option value="SECONDARY">겸직</option></Select><Button type="submit">소속 배치</Button></form>
      <form className={styles.panel} onSubmit={event => void createPosition(event)}><h2>리더 직책 추가</h2><Select name="org_unit_id" label="대상 조직" required defaultValue=""><option value="" disabled>조직 선택</option>{activeUnits.map(unit => <option key={value(unit.org_unit_id)} value={value(unit.org_unit_id)}>{value(unit.org_unit_code)} · {value(unit.name)}</option>)}</Select><Select name="position_type" label="직책" defaultValue="TEAM_LEAD" required><option value="PART_LEAD">파트장</option><option value="TEAM_LEAD">팀장</option><option value="GROUP_LEAD">그룹장</option><option value="CEO">대표이사</option><option value="CHAIRMAN">회장</option></Select><Button type="submit">직책 추가</Button></form>
      <form className={styles.panel} onSubmit={event => void assignPosition(event)}><h2>리더 담당자 배치</h2><Select name="position_id" label="리더 직책" required defaultValue=""><option value="" disabled>직책 선택</option>{activePositions.map(position => { const unit = unitById.get(value(position.org_unit_id)); return <option key={value(position.position_id)} value={value(position.position_id)}>{value(unit?.name)} · {positionLabel(value(position.position_type))}</option>; })}</Select><Input name="principal_id" label="사용자 계정" required /><Button type="submit">담당자 배치</Button></form>
    </div> : <p className={styles.privacy}>조직 조회 권한만 있습니다. 변경은 Tenant 조직 관리자에게 요청하세요.</p>}
  </div>;
}

function AccessHistory({ events }: { readonly events: readonly Record<string, unknown>[] }) {
  const pageSize = 25;
  const [page, setPage] = useState(1);
  const pageCount = Math.max(1, Math.ceil(events.length / pageSize));
  const admittedPage = Math.min(page, pageCount);
  const start = (admittedPage - 1) * pageSize;
  const visibleEvents = events.slice(start, start + pageSize);
  useEffect(() => setPage(current => Math.min(current, pageCount)), [pageCount]);
  if (events.length === 0) return <EmptyState title="접속 이력이 없습니다" description="로그인, 로그아웃, 만료 및 관리자 강제종료 이력이 표시됩니다." />;
  return <section className={styles.panel}>
    <div className={styles.tableHeading}><h2>최근 접속 이력</h2><span>{start + 1}-{Math.min(start + pageSize, events.length)} / {events.length}건</span></div>
    <DataTable caption="접속 이력" rows={visibleEvents} rowKey={row => String(row.event_id ?? `${accessAccount(row)}:${value(row.occurred_at ?? row.created_at)}:${value(row.event_type)}`)} columns={[{ key: "time", header: "시간", cell: row => formatAuditDateTime(row.occurred_at ?? row.created_at) }, { key: "account", header: "계정", cell: accessAccount }, { key: "name", header: "이름", cell: row => value(object(row.subject_identity).display_name) }, { key: "event", header: "이벤트", cell: row => value(row.event_type) }, { key: "outcome", header: "결과", cell: row => value(row.outcome) }]} />
    <nav className={styles.pagination} aria-label="접속 이력 페이지">
      <Button variant="secondary" size="sm" disabled={admittedPage === 1} onClick={() => setPage(current => Math.max(1, current - 1))}>이전</Button>
      <span>{admittedPage} / {pageCount} 페이지</span>
      <Button variant="secondary" size="sm" disabled={admittedPage === pageCount} onClick={() => setPage(current => Math.min(pageCount, current + 1))}>다음</Button>
    </nav>
  </section>;
}

function TenantServiceStatus({ tenantId, client, projection }: { readonly tenantId: string; readonly client: AdministrationClientPort; readonly projection: Record<string, unknown> | null }) {
  const [current, setCurrent] = useState<Record<string, unknown> | null>(projection);
  const [windowHours, setWindowHours] = useState<24 | 72 | 168>(24);
  const [pageCursors, setPageCursors] = useState<readonly (string | null)[]>([null]);
  const [pageIndex, setPageIndex] = useState(0);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  useEffect(() => setCurrent(projection), [projection]);

  async function load(nextWindow: 24 | 72 | 168, cursor: string | null, nextHistory: readonly (string | null)[], nextIndex: number) {
    setLoading(true); setLoadError(null);
    try {
      const result = await client.getObservability(tenantId, { windowHours: nextWindow, cursor, limit: 25 });
      setCurrent(result); setWindowHours(nextWindow); setPageCursors(nextHistory); setPageIndex(nextIndex);
    } catch (cause) { setLoadError(errorMessage(cause)); }
    finally { setLoading(false); }
  }

  if (!current) return <EmptyState title="서비스 상태를 확인할 수 없습니다" description="잠시 후 새로고침해 주세요." />;
  const services = object(current.services); const cx = object(services["nex-cx"]); const mo = object(services["nex-mo"]); const storage = object(cx.storage); const index = object(cx.index); const capabilities = records(mo.capabilities);
  const operations = object(current.operations); const sourceRows = Object.entries(object(operations.service_statuses)).map(([serviceId, status]): Record<string, unknown> => ({ service_id: serviceId, ...object(status) }));
  const issues = records(operations.issues); const incidents = records(operations.public_incidents); const pagination = object(operations.pagination); const nextCursor = typeof pagination.next_cursor === "string" ? pagination.next_cursor : null;
  const previousCursor = pageIndex > 0 ? pageCursors[pageIndex - 1] : null;
  return <div className={styles.stack}>
    <div className={styles.columns}><section className={styles.panel}><h2>CX 저장·색인</h2><StatusPill tone={tone(value(cx.availability))}>{label(value(cx.availability))}</StatusPill><dl className={styles.metrics}><div><dt>활성 문서</dt><dd>{value(storage.active_document_count)}</dd></div><div><dt>사용량</dt><dd>{formatBytes(storage.active_storage_bytes)}</dd></div><div><dt>색인 상태</dt><dd>{label(value(index.status))}</dd></div><div><dt>Chunk</dt><dd>{value(index.chunk_count)}</dd></div></dl></section><section className={styles.panel}><h2>MO Capability</h2><StatusPill tone={tone(value(mo.availability))}>{label(value(mo.availability))}</StatusPill><ul className={styles.capabilities}>{capabilities.map((item, indexValue) => <li key={`${value(item.capability)}-${indexValue}`}><span>{value(item.capability)}</span><strong>{label(value(item.availability))}</strong></li>)}</ul></section></div>
    <section className={styles.panel} aria-busy={loading}>
      <div className={styles.tableHeading}><div><h2>Tenant 운영 상태</h2><StatusPill tone={tone(value(operations.projection_status))}>{label(value(operations.projection_status))}</StatusPill></div><Select label="조회 기간" value={String(windowHours)} onChange={event => { const next = Number(event.currentTarget.value) as 24 | 72 | 168; void load(next, null, [null], 0); }}><option value="24">최근 24시간</option><option value="72">최근 3일</option><option value="168">최근 7일</option></Select></div>
      {loadError ? <div className={styles.error} role="alert">{loadError}</div> : null}
      <DataTable caption="Tenant 서비스 관측 상태" rows={sourceRows} rowKey={row => value(row.service_id)} columns={[{ key: "service", header: "서비스", cell: row => value(row.service_id) }, { key: "availability", header: "상태", cell: row => <StatusPill tone={tone(value(row.availability))}>{label(value(row.availability))}</StatusPill> }, { key: "last", header: "마지막 관측", cell: row => formatAuditDateTime(row.last_observed_at) }]} />
    </section>
    <section className={styles.panel}>
      <div className={styles.tableHeading}><h2>Tenant 운영 이슈</h2><span>{value(pagination.returned)}건 표시</span></div>
      {issues.length ? <DataTable caption="Tenant 운영 이슈 요약" rows={issues} rowKey={row => `${value(row.service_id)}:${value(row.event_code)}:${value(row.last_observed_at)}`} columns={[{ key: "time", header: "최근 발생", cell: row => formatAuditDateTime(row.last_observed_at) }, { key: "service", header: "서비스", cell: row => value(row.service_id) }, { key: "category", header: "분류", cell: row => label(value(row.category)) }, { key: "event", header: "이벤트", cell: row => value(row.event_code) }, { key: "severity", header: "심각도", cell: row => <StatusPill tone={tone(value(row.severity_band))}>{label(value(row.severity_band))}</StatusPill> }, { key: "status", header: "상태", cell: row => label(value(row.current_status)) }, { key: "count", header: "발생 구간", cell: row => value(row.occurrence_band) }, { key: "support", header: "지원 참조", cell: row => compactReference(row.support_correlation_reference) }]} /> : <EmptyState title="표시할 Tenant 운영 이슈가 없습니다" description="선택한 기간의 안전한 이슈 요약만 표시됩니다." />}
      <nav className={styles.pagination} aria-label="Tenant 운영 이슈 페이지"><Button variant="secondary" size="sm" disabled={loading || pageIndex === 0} onClick={() => void load(windowHours, previousCursor, pageCursors, pageIndex - 1)}>이전</Button><span>{pageIndex + 1} 페이지</span><Button variant="secondary" size="sm" disabled={loading || !nextCursor} onClick={() => { if (!nextCursor) return; const history = [...pageCursors.slice(0, pageIndex + 1), nextCursor]; void load(windowHours, nextCursor, history, pageIndex + 1); }}>다음</Button></nav>
    </section>
    {incidents.length ? <section className={styles.panel}><h2>공개 Incident 안내</h2><DataTable caption="Tenant 공개 Incident" rows={incidents} rowKey={row => value(row.incident_ref)} columns={[{ key: "time", header: "갱신", cell: row => formatAuditDateTime(row.last_observed_at) }, { key: "status", header: "상태", cell: row => label(value(row.status)) }, { key: "reference", header: "지원 참조", cell: row => compactReference(row.incident_ref) }]} /></section> : null}
    <p className={styles.privacy}>원문 메시지, 진단 증적, 인프라·Provider 상세, 개인 정보와 다른 Tenant 정보는 표시하지 않습니다.</p>
  </div>;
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
function orderedUnits(units: readonly Record<string, unknown>[]) { const byParent = new Map<string, Record<string, unknown>[]>(); for (const unit of units) { const parent = value(unit.parent_org_unit_id); const key = parent === "-" ? "" : parent; byParent.set(key, [...(byParent.get(key) ?? []), unit]); } for (const children of byParent.values()) children.sort((left, right) => value(left.org_unit_code).localeCompare(value(right.org_unit_code))); const result: Record<string, unknown>[] = []; const visit = (parent: string) => { for (const unit of byParent.get(parent) ?? []) { result.push(unit); visit(value(unit.org_unit_id)); } }; visit(""); return result.length === units.length ? result : [...units]; }
function unitDepth(unit: Record<string, unknown>, byId: ReadonlyMap<string, Record<string, unknown>>) { let depth = 0; let parent = value(unit.parent_org_unit_id); const visited = new Set<string>(); while (parent !== "-" && byId.has(parent) && !visited.has(parent)) { visited.add(parent); depth += 1; parent = value(byId.get(parent)?.parent_org_unit_id); } return depth; }
function organizationTypeLabel(type: string) { return ({ COMPANY: "회사", GROUP: "그룹", TEAM: "팀", PART: "파트" } as Record<string, string>)[type] ?? type; }
function positionLabel(type: string) { return ({ PART_LEAD: "파트장", TEAM_LEAD: "팀장", GROUP_LEAD: "그룹장", CEO: "대표이사", CHAIRMAN: "회장" } as Record<string, string>)[type] ?? type; }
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
  return `${parts.year}/${parts.month}/${parts.day} ${parts.hour}:${parts.minute}:${parts.second}`;
}
function compactReference(reference: unknown) { const normalized = value(reference); return normalized.length > 20 ? `${normalized.slice(0, 12)}...${normalized.slice(-6)}` : normalized; }
function label(status: string) { return ({ AVAILABLE: "사용 가능", DEGRADED: "주의", UNAVAILABLE: "사용 불가", NOT_CONFIGURED: "미구성", NOT_OBSERVED: "미확인", READY: "준비됨", EMPTY: "비어 있음", PARTIAL: "일부 완료", ACTIVE: "진행 중", RESOLVED: "해결됨", INFO: "정보", WARNING: "경고", ERROR: "오류", CRITICAL: "심각", AUTHORIZATION: "권한", WORKFLOW: "업무 흐름", DATA: "데이터", AI_CAPABILITY: "AI 기능", SERVICE: "서비스" } as Record<string, string>)[status] ?? status; }
function tone(status: string): "success" | "warning" | "danger" | "neutral" { if (["AVAILABLE", "READY", "RESOLVED"].includes(status)) return "success"; if (["DEGRADED", "PARTIAL", "WARNING"].includes(status)) return "warning"; if (["UNAVAILABLE", "ERROR", "CRITICAL"].includes(status)) return "danger"; return "neutral"; }
