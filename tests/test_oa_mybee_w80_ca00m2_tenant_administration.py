from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from nex_oa.authorization_repository import InMemoryOaAuthorizationRepository
from nex_oa.memberships import InMemoryOaTenantMembershipRegistry
from nex_oa.subjects import InMemoryOaSubjectRegistry
from nex_oa.tenant_administration import (
    OA_PLATFORM_SCOPES,
    OA_TENANT_ADMIN_GROUP_ID,
    OA_TENANT_ADMIN_ROLE,
    OA_TENANT_ADMIN_ROLE_ID,
    OA_TENANT_ADMIN_SCOPES,
    InMemoryOaTenantAdministrationRepository,
    OaTenantAdministrationError,
    OaTenantAdministrationService,
    build_tenant_provision_command,
    build_tenant_transition_command,
    register_tenant_administration_routes,
)
from nex_oa.tenant_administration_repository import (
    SqlAlchemyOaTenantAdministrationRepository,
    _json_load,
    _tenant_from_row,
    _timestamp,
    build_tenant_administration_repository_for_runtime,
)
from nex_runtime import (
    DEFAULT_SERVICE_SCOPE,
    PERSISTENCE_MODE_POSTGRES,
    SERVICE_SPECS,
    build_service_app,
    issue_mock_service_token,
)
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parents[1]


def _memory_service():
    subjects = InMemoryOaSubjectRegistry()
    memberships = InMemoryOaTenantMembershipRegistry(subject_registry=subjects)
    authorization = InMemoryOaAuthorizationRepository()
    subjects.ensure_subject(
        {
            "tenant_id": "platform-home",
            "tenant_display_name": "Platform Home",
            "subject_id": "platform-admin",
            "subject_display_name": "Platform Admin",
        }
    )
    memberships.ensure_membership(
        {
            "tenant_id": "platform-home",
            "subject_id": "platform-admin",
        }
    )
    repository = InMemoryOaTenantAdministrationRepository(
        subject_registry=subjects,
        membership_registry=memberships,
        authorization_repository=authorization,
    )
    return (
        OaTenantAdministrationService(repository),
        repository,
        subjects,
        memberships,
        authorization,
    )


def _bootstrap_context():
    return {
        "bootstrap_authorized": True,
        "actor_service_id": "installer",
        "request_id": "req-bootstrap",
        "trace_id": "trace-bootstrap",
        "actor_tenant_id": None,
        "actor_subject_id": None,
    }


def _admin_context():
    return {
        "actor_service_id": "nex-ae-api",
        "actor_tenant_id": "platform-home",
        "actor_subject_id": "platform-admin",
        "request_id": "req-admin",
        "trace_id": "trace-admin",
    }


def _bootstrap(service: OaTenantAdministrationService, command_id="bootstrap-1"):
    return service.bootstrap_platform_admin(
        {
            "command_id": command_id,
            "subject_tenant_id": "platform-home",
            "subject_id": "platform-admin",
        },
        context=_bootstrap_context(),
    )


def _tenant_payload(command_id="tenant-1", display_name="Tenant One"):
    return {
        "command_id": command_id,
        "tenant_id": "tenant-one",
        "display_name": display_name,
        "first_admin_subject_id": "tenant-admin-1",
        "first_admin_display_name": "Tenant Admin One",
        "credential_bootstrap_ref": "oa.invitation:invite-1",
        "metadata": {"profile_ref": "tenant-policy.standard.v1"},
    }


def test_first_platform_admin_requires_bounded_bootstrap_and_exact_replay() -> None:
    service, repository, *_ = _memory_service()
    payload = {
        "command_id": "bootstrap-1",
        "subject_tenant_id": "platform-home",
        "subject_id": "platform-admin",
    }
    with pytest.raises(OaTenantAdministrationError, match="bootstrap authority"):
        service.bootstrap_platform_admin(
            payload, context={**_bootstrap_context(), "bootstrap_authorized": False}
        )

    first = service.bootstrap_platform_admin(payload, context=_bootstrap_context())
    replay = service.bootstrap_platform_admin(payload, context=_bootstrap_context())
    assert first == replay
    assert len(first["grants"]) == len(OA_PLATFORM_SCOPES)
    assert repository.count_active_platform_admins() == 1
    assert all(item["status"] == "ACTIVE" for item in first["grants"])

    mismatch = {**payload, "subject_id": "another-subject"}
    with pytest.raises(OaTenantAdministrationError, match="different semantics"):
        service.bootstrap_platform_admin(mismatch, context=_admin_context())

    with pytest.raises(OaTenantAdministrationError):
        service.bootstrap_platform_admin(
            mismatch,
            context=_bootstrap_context(),
        )

    second_command = {**payload, "command_id": "bootstrap-2"}
    assert (
        service.bootstrap_platform_admin(second_command, context=_admin_context())[
            "grants"
        ]
        == first["grants"]
    )


def test_platform_bootstrap_rejects_missing_active_subject() -> None:
    service, *_ = _memory_service()
    with pytest.raises(OaTenantAdministrationError, match="was not found"):
        service.bootstrap_platform_admin(
            {
                "command_id": "missing-bootstrap",
                "subject_tenant_id": "platform-home",
                "subject_id": "missing",
            },
            context=_bootstrap_context(),
        )


def test_platform_admin_provisions_atomic_active_tenant_and_reserved_baseline() -> None:
    service, repository, subjects, memberships, authorization = _memory_service()
    _bootstrap(service)

    result = service.provision_tenant(_tenant_payload(), context=_admin_context())
    replay = service.provision_tenant(_tenant_payload(), context=_admin_context())
    assert result == replay
    assert result["tenant"]["lifecycle_state"] == "ACTIVE"
    assert result["tenant"]["lifecycle_revision"] == 1
    assert result["first_admin"]["role"] == OA_TENANT_ADMIN_ROLE
    assert result["first_admin"]["scopes"] == list(OA_TENANT_ADMIN_SCOPES)
    assert result["credential_bootstrap_ref"] == "oa.invitation:invite-1"
    assert subjects.subjects[("tenant-one", "tenant-admin-1")]["status"] == "ACTIVE"
    membership = memberships.memberships[("tenant-one", "tenant-admin-1")]
    assert membership["roles"] == [OA_TENANT_ADMIN_ROLE]
    assert set(membership["scopes"]) == set(OA_TENANT_ADMIN_SCOPES)
    assert ("tenant-one", OA_TENANT_ADMIN_ROLE_ID) in authorization.roles
    assert ("tenant-one", OA_TENANT_ADMIN_GROUP_ID) in authorization.groups
    assert len(repository.events_by_command) == 2


def test_tenant_provision_rejects_non_platform_actor_and_idempotency_drift() -> None:
    service, *_ = _memory_service()
    with pytest.raises(OaTenantAdministrationError, match="Platform Tenant"):
        service.provision_tenant(_tenant_payload(), context=_admin_context())
    _bootstrap(service)
    service.provision_tenant(_tenant_payload(), context=_admin_context())
    with pytest.raises(OaTenantAdministrationError, match="different semantics"):
        service.provision_tenant(
            _tenant_payload(display_name="Changed"), context=_admin_context()
        )
    with pytest.raises(OaTenantAdministrationError, match="already exists"):
        service.provision_tenant(
            _tenant_payload(command_id="tenant-2"), context=_admin_context()
        )


def test_lifecycle_is_revision_bound_reactivatable_and_retirement_is_terminal() -> None:
    service, *_ = _memory_service()
    _bootstrap(service)
    service.provision_tenant(_tenant_payload(), context=_admin_context())

    suspended = service.transition_tenant(
        tenant_id="tenant-one",
        payload={
            "command_id": "suspend-1",
            "target_state": "SUSPENDED",
            "expected_revision": 1,
            "reason_code": "ADMIN_SUSPEND",
        },
        context=_admin_context(),
    )
    assert suspended["tenant"]["status"] == "DISABLED"
    assert suspended["tenant"]["lifecycle_revision"] == 2
    assert (
        service.transition_tenant(
            tenant_id="tenant-one",
            payload={
                "command_id": "suspend-1",
                "target_state": "SUSPENDED",
                "expected_revision": 1,
                "reason_code": "ADMIN_SUSPEND",
            },
            context=_admin_context(),
        )
        == suspended
    )

    active = service.transition_tenant(
        tenant_id="tenant-one",
        payload={
            "command_id": "activate-1",
            "target_state": "ACTIVE",
            "expected_revision": 2,
            "reason_code": "ADMIN_REACTIVATE",
        },
        context=_admin_context(),
    )
    assert active["tenant"]["status"] == "ACTIVE"
    retired = service.transition_tenant(
        tenant_id="tenant-one",
        payload={
            "command_id": "retire-1",
            "target_state": "RETIRED",
            "expected_revision": 3,
            "reason_code": "ADMIN_RETIRE",
        },
        context=_admin_context(),
    )
    assert retired["tenant"]["lifecycle_state"] == "RETIRED"
    with pytest.raises(OaTenantAdministrationError, match="not allowed"):
        service.transition_tenant(
            tenant_id="tenant-one",
            payload={
                "command_id": "retired-reactivate",
                "target_state": "ACTIVE",
                "expected_revision": 4,
                "reason_code": "INVALID",
            },
            context=_admin_context(),
        )


def test_reactivation_requires_active_tenant_admin_and_stale_revision_fails() -> None:
    service, _, _, memberships, _ = _memory_service()
    _bootstrap(service)
    service.provision_tenant(_tenant_payload(), context=_admin_context())
    service.transition_tenant(
        tenant_id="tenant-one",
        payload={
            "command_id": "suspend-1",
            "target_state": "SUSPENDED",
            "expected_revision": 1,
            "reason_code": "ADMIN_SUSPEND",
        },
        context=_admin_context(),
    )
    memberships.memberships[("tenant-one", "tenant-admin-1")]["status"] = "DISABLED"
    with pytest.raises(OaTenantAdministrationError, match="active Tenant Admin"):
        service.transition_tenant(
            tenant_id="tenant-one",
            payload={
                "command_id": "activate-1",
                "target_state": "ACTIVE",
                "expected_revision": 2,
                "reason_code": "ADMIN_REACTIVATE",
            },
            context=_admin_context(),
        )

    with pytest.raises(OaTenantAdministrationError, match="was not found"):
        service.transition_tenant(
            tenant_id="missing",
            payload={
                "command_id": "missing-transition",
                "target_state": "SUSPENDED",
                "expected_revision": 1,
                "reason_code": "MISSING",
            },
            context=_admin_context(),
        )
    with pytest.raises(OaTenantAdministrationError, match="revision is stale"):
        service.transition_tenant(
            tenant_id="tenant-one",
            payload={
                "command_id": "stale-1",
                "target_state": "RETIRED",
                "expected_revision": 1,
                "reason_code": "STALE",
            },
            context=_admin_context(),
        )


@pytest.mark.parametrize(
    "payload",
    (
        {**_tenant_payload(), "unknown": True},
        {
            key: value
            for key, value in _tenant_payload().items()
            if key != "credential_bootstrap_ref"
        },
        {**_tenant_payload(), "metadata": []},
    ),
)
def test_provision_command_rejects_unknown_missing_and_invalid_fields(payload) -> None:
    with pytest.raises(OaTenantAdministrationError):
        build_tenant_provision_command(payload)


def test_transition_command_rejects_invalid_state_revision_and_fields() -> None:
    valid = {
        "command_id": "transition-1",
        "target_state": "SUSPENDED",
        "expected_revision": 1,
        "reason_code": "TEST",
    }
    for payload in (
        {**valid, "target_state": "DELETED"},
        {**valid, "expected_revision": True},
        {**valid, "unknown": True},
    ):
        with pytest.raises(OaTenantAdministrationError):
            build_tenant_transition_command("tenant-one", payload)


def test_migration_adds_only_admitted_tables_and_lifecycle_columns() -> None:
    sql = (
        (ROOT / "database/nex-oa/migrations/2559_oa_tenant_administration.sql")
        .read_text(encoding="utf-8")
        .lower()
    )
    assert "add column if not exists lifecycle_state" in sql
    assert "add column if not exists lifecycle_revision" in sql
    assert "create table if not exists oa_platform_grant" in sql
    assert "create table if not exists oa_admin_event" in sql
    assert "create table if not exists oa_tenant_admin" not in sql
    assert "delete from" not in sql
    assert max(len(name) for name in ("oa_platform_grant", "oa_admin_event")) < 30


def test_canonical_openapi_admits_tenant_administration_operations() -> None:
    openapi = (ROOT / "contracts/openapi/nex-oa.openapi.yaml").read_text(
        encoding="utf-8"
    )
    assert "version: 0.0.0-w80-ca00m4" in openapi
    assert "/internal/v1/admin/platform-grants/bootstrap:" in openapi
    assert "/internal/v1/admin/tenants:" in openapi
    assert "/internal/v1/admin/tenants/{tenant_id}/lifecycle:" in openapi
    assert 'x-nex-required-scopes: [service:call, "platform:tenant:admin"]' in openapi


def test_sql_repository_provisions_and_replays_atomic_tenant(tmp_path: Path) -> None:
    engine = create_engine(f"sqlite+pysqlite:///{tmp_path / 'oa-admin.db'}")
    factory = sessionmaker(engine, expire_on_commit=False)
    _create_sqlite_schema(engine)
    repository = SqlAlchemyOaTenantAdministrationRepository(factory)
    service = OaTenantAdministrationService(repository)

    first = _bootstrap(service)
    assert len(first["grants"]) == len(OA_PLATFORM_SCOPES)
    assert (
        service.bootstrap_platform_admin(
            {
                "command_id": "bootstrap-1",
                "subject_tenant_id": "platform-home",
                "subject_id": "platform-admin",
            },
            context=_admin_context(),
        )
        == first
    )
    assert (
        service.bootstrap_platform_admin(
            {
                "command_id": "bootstrap-sql-2",
                "subject_tenant_id": "platform-home",
                "subject_id": "platform-admin",
            },
            context=_admin_context(),
        )["grants"]
        == first["grants"]
    )
    provisioned = service.provision_tenant(_tenant_payload(), context=_admin_context())
    assert (
        service.provision_tenant(_tenant_payload(), context=_admin_context())
        == provisioned
    )
    assert provisioned["tenant"]["lifecycle_state"] == "ACTIVE"
    with engine.connect() as connection:
        membership_metadata = connection.execute(
            text(
                "SELECT metadata FROM oa_tenant_memberships "
                "WHERE tenant_id = 'tenant-one' "
                "AND subject_id = 'tenant-admin-1'"
            )
        ).scalar_one()
    assert json.loads(membership_metadata) == {
        "credential_bootstrap_ref": "oa.invitation:invite-1"
    }
    assert repository.count_active_platform_admins() == 1
    assert repository.has_active_platform_scope(
        subject_tenant_id="platform-home",
        subject_id="platform-admin",
        scope="platform.tenant:admin",
    )
    assert repository.get_tenant("tenant-one")["lifecycle_state"] == "ACTIVE"
    assert repository.get_tenant("missing") is None
    with pytest.raises(OaTenantAdministrationError, match="different semantics"):
        service.provision_tenant(
            _tenant_payload(display_name="SQL Changed"), context=_admin_context()
        )
    with pytest.raises(OaTenantAdministrationError, match="already exists"):
        service.provision_tenant(
            _tenant_payload(command_id="sql-tenant-other"), context=_admin_context()
        )
    suspended = service.transition_tenant(
        tenant_id="tenant-one",
        payload={
            "command_id": "sql-suspend",
            "target_state": "SUSPENDED",
            "expected_revision": 1,
            "reason_code": "SQL_TEST",
        },
        context=_admin_context(),
    )
    assert suspended["tenant"]["lifecycle_revision"] == 2
    assert (
        service.transition_tenant(
            tenant_id="tenant-one",
            payload={
                "command_id": "sql-suspend",
                "target_state": "SUSPENDED",
                "expected_revision": 1,
                "reason_code": "SQL_TEST",
            },
            context=_admin_context(),
        )
        == suspended
    )
    active = service.transition_tenant(
        tenant_id="tenant-one",
        payload={
            "command_id": "sql-active",
            "target_state": "ACTIVE",
            "expected_revision": 2,
            "reason_code": "SQL_TEST",
        },
        context=_admin_context(),
    )
    assert active["tenant"]["lifecycle_state"] == "ACTIVE"
    with pytest.raises(OaTenantAdministrationError, match="was not found"):
        service.transition_tenant(
            tenant_id="missing",
            payload={
                "command_id": "sql-missing",
                "target_state": "SUSPENDED",
                "expected_revision": 1,
                "reason_code": "SQL_TEST",
            },
            context=_admin_context(),
        )
    with engine.connect() as connection:
        assert (
            connection.execute(text("SELECT COUNT(*) FROM oa_tenants")).scalar_one()
            == 2
        )
        assert (
            connection.execute(text("SELECT COUNT(*) FROM oa_admin_event")).scalar_one()
            == 5
        )
        assert (
            connection.execute(text("SELECT COUNT(*) FROM oa_group_roles")).scalar_one()
            == 1
        )


def test_internal_routes_require_service_scope_and_active_platform_grant() -> None:
    service, *_ = _memory_service()
    app = build_service_app(SERVICE_SPECS["nex-oa"])
    register_tenant_administration_routes(app, service=service)
    client = TestClient(app)

    assert (
        client.post(
            "/internal/v1/admin/platform-grants/bootstrap",
            json={
                "command_id": "unauthorized-bootstrap",
                "subject_tenant_id": "platform-home",
                "subject_id": "platform-admin",
            },
        ).status_code
        == 401
    )

    bootstrap = client.post(
        "/internal/v1/admin/platform-grants/bootstrap",
        json={
            "command_id": "route-bootstrap",
            "subject_tenant_id": "platform-home",
            "subject_id": "platform-admin",
        },
        headers=_service_headers("identity:bootstrap:write"),
    )
    assert bootstrap.status_code == 200
    assert bootstrap.json()["operation"] == "PLATFORM_ADMIN_GRANT"

    denied = client.post(
        "/internal/v1/admin/tenants",
        json=_tenant_payload("route-tenant"),
        headers=_service_headers(),
    )
    assert denied.status_code == 403
    assert denied.json()["error_code"] == "TOKEN_SCOPE_MISSING"

    headers = {
        **_service_headers("platform.tenant:admin"),
        "X-NeX-Actor-Tenant-Id": "platform-home",
        "X-NeX-Actor-Subject-Id": "platform-admin",
    }
    created = client.post(
        "/internal/v1/admin/tenants",
        json=_tenant_payload("route-tenant"),
        headers=headers,
    )
    assert created.status_code == 200
    assert created.json()["tenant"]["lifecycle_state"] == "ACTIVE"
    suspended = client.patch(
        "/internal/v1/admin/tenants/tenant-one/lifecycle",
        json={
            "command_id": "route-suspend",
            "target_state": "SUSPENDED",
            "expected_revision": 1,
            "reason_code": "ROUTE_TEST",
        },
        headers=headers,
    )
    assert suspended.status_code == 200
    assert suspended.json()["tenant"]["lifecycle_state"] == "SUSPENDED"

    missing_actor = client.post(
        "/internal/v1/admin/tenants",
        json={**_tenant_payload("route-other"), "tenant_id": "tenant-other"},
        headers=_service_headers("platform.tenant:admin"),
    )
    assert missing_actor.status_code == 400
    assert missing_actor.json()["error_code"] == "oa.admin_payload_invalid"

    denied_transition = client.patch(
        "/internal/v1/admin/tenants/tenant-one/lifecycle",
        json={
            "command_id": "denied-transition",
            "target_state": "RETIRED",
            "expected_revision": 2,
            "reason_code": "DENIED",
        },
        headers=_service_headers(),
    )
    assert denied_transition.status_code == 403


def test_service_get_tenant_is_platform_protected() -> None:
    service, *_ = _memory_service()
    _bootstrap(service)
    service.provision_tenant(_tenant_payload(), context=_admin_context())
    assert (
        service.get_tenant(tenant_id="tenant-one", context=_admin_context())["tenant"][
            "lifecycle_state"
        ]
        == "ACTIVE"
    )
    with pytest.raises(OaTenantAdministrationError, match="not found"):
        service.get_tenant(tenant_id="missing", context=_admin_context())


def _service_headers(*scopes: str) -> dict[str, str]:
    issued = issue_mock_service_token(
        service_id="nex-ae-api",
        audience="nex-oa",
        scopes=(DEFAULT_SERVICE_SCOPE, *scopes),
    )
    return {
        "Authorization": f"Bearer {issued.access_token}",
        "X-Request-ID": "request-w80-ca00m2",
        "traceparent": "00-1234567890abcdef1234567890abcdef-1234567890abcdef-01",
    }


def test_repository_builder_and_wire_helpers_fail_closed(tmp_path: Path) -> None:
    engine = create_engine(f"sqlite+pysqlite:///{tmp_path / 'builder.db'}")
    factory = sessionmaker(engine, expire_on_commit=False)
    postgres_runtime = SimpleNamespace(
        mode=PERSISTENCE_MODE_POSTGRES,
        api_session_factory=factory,
    )
    assert isinstance(
        build_tenant_administration_repository_for_runtime(
            postgres_runtime,
            subject_registry=object(),
            membership_registry=object(),
            authorization_repository=object(),
        ),
        SqlAlchemyOaTenantAdministrationRepository,
    )

    memory_runtime = SimpleNamespace(mode="MEMORY", api_session_factory=None)
    subjects = InMemoryOaSubjectRegistry()
    memberships = InMemoryOaTenantMembershipRegistry(subject_registry=subjects)
    authorization = InMemoryOaAuthorizationRepository()
    assert isinstance(
        build_tenant_administration_repository_for_runtime(
            memory_runtime,
            subject_registry=subjects,
            membership_registry=memberships,
            authorization_repository=authorization,
        ),
        InMemoryOaTenantAdministrationRepository,
    )
    for values in (
        (object(), memberships, authorization),
        (subjects, object(), authorization),
        (subjects, memberships, object()),
    ):
        with pytest.raises(TypeError):
            build_tenant_administration_repository_for_runtime(
                memory_runtime,
                subject_registry=values[0],
                membership_registry=values[1],
                authorization_repository=values[2],
            )

    with pytest.raises(OaTenantAdministrationError, match="was not found"):
        _tenant_from_row(None)
    assert _json_load(None, {"safe": True}) == {"safe": True}
    assert _json_load({"safe": True}, {}) == {"safe": True}
    assert _json_load(b'{"safe":true}', {}) == {"safe": True}
    assert _json_load(1, {"fallback": True}) == {"fallback": True}
    assert _timestamp(None) is None


def _create_sqlite_schema(engine) -> None:
    statements = (
        "CREATE TABLE oa_tenants (tenant_id TEXT PRIMARY KEY, tenant_ref_type TEXT DEFAULT 'oa.tenant', display_name TEXT, status TEXT, metadata TEXT, lifecycle_state TEXT, lifecycle_revision INTEGER, activated_at TEXT, suspended_at TEXT, retired_at TEXT, created_at TEXT, updated_at TEXT)",
        "CREATE TABLE oa_subjects (tenant_id TEXT, subject_id TEXT, subject_ref_type TEXT DEFAULT 'oa.user', display_name TEXT, status TEXT, revision INTEGER, metadata TEXT, created_at TEXT, updated_at TEXT, PRIMARY KEY (tenant_id, subject_ref_type, subject_id))",
        "CREATE TABLE oa_tenant_memberships (tenant_id TEXT, subject_ref_type TEXT DEFAULT 'oa.user', subject_id TEXT, membership_schema_version TEXT DEFAULT 'oa_tenant_membership.v1', status TEXT, revision INTEGER DEFAULT 1, roles TEXT, scopes TEXT, metadata TEXT, created_at TEXT, updated_at TEXT, PRIMARY KEY (tenant_id, subject_ref_type, subject_id))",
        "CREATE TABLE oa_roles (tenant_id TEXT, role_id TEXT, role_schema_version TEXT DEFAULT 'oa_role.v1', display_name TEXT, description TEXT, status TEXT, revision INTEGER, scopes TEXT, metadata TEXT, created_at TEXT, updated_at TEXT, PRIMARY KEY (tenant_id, role_id))",
        "CREATE TABLE oa_groups (tenant_id TEXT, group_id TEXT, group_schema_version TEXT DEFAULT 'oa_group.v1', display_name TEXT, description TEXT, status TEXT, revision INTEGER, metadata TEXT, created_at TEXT, updated_at TEXT, PRIMARY KEY (tenant_id, group_id))",
        "CREATE TABLE oa_group_members (tenant_id TEXT, group_id TEXT, subject_ref_type TEXT DEFAULT 'oa.user', subject_id TEXT, status TEXT, revision INTEGER, created_at TEXT, updated_at TEXT, PRIMARY KEY (tenant_id, group_id, subject_id))",
        "CREATE TABLE oa_group_roles (tenant_id TEXT, group_id TEXT, role_id TEXT, status TEXT, revision INTEGER, created_at TEXT, updated_at TEXT, PRIMARY KEY (tenant_id, group_id, role_id))",
        "CREATE TABLE oa_platform_grant (grant_id TEXT PRIMARY KEY, subject_tenant_id TEXT, subject_ref_type TEXT DEFAULT 'oa.user', subject_id TEXT, scope TEXT, status TEXT, revision INTEGER, granted_by_actor_ref TEXT, created_at TEXT, updated_at TEXT, UNIQUE (subject_tenant_id, subject_id, scope))",
        "CREATE TABLE oa_admin_event (event_id TEXT PRIMARY KEY, command_id TEXT UNIQUE, event_type TEXT, target_tenant_id TEXT, target_subject_id TEXT, previous_revision INTEGER, next_revision INTEGER, actor_ref TEXT, request_id TEXT, trace_id TEXT, payload_hash TEXT, details TEXT, occurred_at TEXT)",
    )
    with engine.begin() as connection:
        for statement in statements:
            connection.execute(text(statement))
        now = "2026-12-01T00:00:00Z"
        connection.execute(
            text(
                "INSERT INTO oa_tenants VALUES ('platform-home','oa.tenant','Platform Home','ACTIVE','{}','ACTIVE',1,:now,NULL,NULL,:now,:now)"
            ),
            {"now": now},
        )
        connection.execute(
            text(
                "INSERT INTO oa_subjects VALUES ('platform-home','platform-admin','oa.user','Platform Admin','ACTIVE',1,'{}',:now,:now)"
            ),
            {"now": now},
        )
        connection.execute(
            text(
                "INSERT INTO oa_tenant_memberships VALUES ('platform-home','oa.user','platform-admin','oa_tenant_membership.v1','ACTIVE',1,'[\"employee\"]','[\"service:call\"]','{}',:now,:now)"
            ),
            {"now": now},
        )
