from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from nex_eos import (
    EOS_BUDGET_BOOK_TABLE,
    EOS_BUSINESS_OPERATION_TABLE,
    EOS_IDEMPOTENCY_TABLE,
    EOS_LEGAL_ENTITY_TABLE,
    EOS_OUTBOX_TABLE,
    EOS_PROJECT_COMPANY_BINDING_TABLE,
    EOS_PROJECT_TABLE,
    EosBudgetBookError,
    EosBudgetBookService,
    SqlAlchemyEosBudgetBookRepository,
    SqlAlchemyEosBusinessTransactionCoordinator,
    budget_book_api,
    budget_book_payload_hash,
    parse_budget_book_commit,
)
from nex_eos.budget_book_api import register_budget_book_routes
from run_migrations import load_migrations
from sqlalchemy import create_engine, delete, func, select, update
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

TENANT = "VO00"
COMPANY_ID = "a1000000-0000-4000-8000-000000000001"
MOTHER_ID = "a1000000-0000-4000-8000-000000000002"
NVT_ID = "a1000000-0000-4000-8000-000000000003"
BOOK_ID = "a1000000-0000-4000-8000-000000000004"
APPROVAL_ID = "a1000000-0000-4000-8000-000000000005"
NOW = datetime(2026, 12, 11, 9, 0, tzinfo=UTC)
HASH_A = "sha256:" + "a" * 64
HASH_B = "sha256:" + "b" * 64


class AuthorizationSource:
    def __init__(self, *, active=True, scopes=None, revision="f" * 64):
        self.active = active
        self.scopes = scopes or ["finance:budget:approve"]
        self.revision = revision

    def effective_authorization(self, *, tenant_id, subject_id):
        return {
            "active": self.active,
            "tenant_id": tenant_id,
            "subject_id": subject_id,
            "scopes": self.scopes,
            "revision_hash": self.revision,
        }


class ApprovalRepository(SqlAlchemyEosBudgetBookRepository):
    approval = None

    def load_approval_context(self, *, tenant_id, approval_proof_id):
        assert tenant_id == TENANT
        assert approval_proof_id == APPROVAL_ID
        return self.approval


def _runtime(*, authorization=None):
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    for table in (
        EOS_BUSINESS_OPERATION_TABLE,
        EOS_IDEMPOTENCY_TABLE,
        EOS_OUTBOX_TABLE,
        EOS_LEGAL_ENTITY_TABLE,
        EOS_PROJECT_TABLE,
        EOS_PROJECT_COMPANY_BINDING_TABLE,
        EOS_BUDGET_BOOK_TABLE,
    ):
        table.create(engine)
    sessions = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    repository = ApprovalRepository(sessions)
    source = authorization or AuthorizationSource()
    coordinator = SqlAlchemyEosBusinessTransactionCoordinator(
        sessions,
        id_factory=iter(
            str(uuid.UUID(int=value)) for value in range(700, 900)
        ).__next__,
        clock=lambda: NOW,
    )
    service = EosBudgetBookService(
        repository=repository,
        coordinator=coordinator,
        authorization_source=source,
        clock=lambda: NOW,
    )
    runtime = SimpleNamespace(
        engine=engine,
        sessions=sessions,
        repository=repository,
        coordinator=coordinator,
        authorization_source=source,
        service=service,
    )
    _seed_foundation(runtime)
    return runtime


def _seed_foundation(runtime) -> None:
    with runtime.sessions.begin() as session:
        session.execute(
            EOS_LEGAL_ENTITY_TABLE.insert().values(
                tenant_id=TENANT,
                company_id=COMPANY_ID,
                company_code="VO00",
                name="Budget Book Company",
                functional_currency="KRW",
                presentation_currency="KRW",
                business_timezone="Asia/Seoul",
                status="ACTIVE",
                effective_from=date(2026, 1, 1),
                version=1,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        session.execute(
            EOS_PROJECT_TABLE.insert().values(
                tenant_id=TENANT,
                project_id=MOTHER_ID,
                project_code="VO00O260001",
                project_request_code="VO00R260001",
                purpose_type="O",
                origin="APPROVED_APPLICATION",
                approval_evidence_ref="eos.approval:mother",
                approval_evidence_hash=HASH_A,
                project_owner_subject_id="employee-owner",
                project_manager_subject_id="employee-pm",
                agent_sync_state="IN_SYNC",
                authorization_sync_state="IN_SYNC",
                authorization_version=1,
                name="2026 Common Cost Mother",
                parent_project_id=None,
                nvt_project_id=NVT_ID,
                hierarchy_depth=1,
                status="ACTIVE",
                start_date=date(2026, 1, 1),
                end_date=date(2026, 12, 31),
                currency="KRW",
                version=1,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        session.execute(
            EOS_PROJECT_COMPANY_BINDING_TABLE.insert().values(
                tenant_id=TENANT,
                binding_id=str(uuid.uuid4()),
                project_id=MOTHER_ID,
                company_id=COMPANY_ID,
                valid_from=date(2026, 1, 1),
                valid_until=None,
                approved_proof_hash=HASH_A,
                state="APPROVED",
                version=1,
                created_at=NOW,
                updated_at=NOW,
            )
        )


def _payload(
    *,
    version=1,
    policy="CHILD_ONLY",
    state="ACTIVE",
    effective_from="2026-01-01",
    effective_until=None,
    book_id=BOOK_ID,
    operation_id=None,
):
    payload = {
        "schema_version": "eos_budget_book_commit.v1",
        "business_operation_id": operation_id
        or str(uuid.uuid5(uuid.NAMESPACE_URL, f"book-operation-{version}")),
        "idempotency_key": f"budget-book-{version}",
        "payload_hash": HASH_A,
        "approval_proof_id": APPROVAL_ID,
        "budget_book": {
            "budget_book_id": book_id,
            "book_version": version,
            "fiscal_year": 2026,
            "mother_project_id": MOTHER_ID,
            "mother_project_code": "VO00O260001",
            "posting_policy": policy,
            "effective_from": effective_from,
            "effective_until": effective_until,
            "state": state,
            "source_ref": f"approved-document:budget-book-{version}",
            "source_hash": HASH_B,
        },
    }
    command = parse_budget_book_commit(
        tenant_id=TENANT,
        company_id=COMPANY_ID,
        payload=payload,
    )
    payload["payload_hash"] = budget_book_payload_hash(command)
    return payload


def _approve(runtime, payload) -> None:
    command = parse_budget_book_commit(
        tenant_id=TENANT,
        company_id=COMPANY_ID,
        payload=payload,
    )
    runtime.repository.approval = {
        "approval_domain": "BUSINESS_FORMAL",
        "instance_state": "APPROVED",
        "decision": "APPROVE",
        "authorized_by_oa": True,
        "payload_hash": command.payload_hash,
        "instance_payload_hash": command.payload_hash,
        "operation": command.operation,
        "protected_operation_ref": command.protected_operation_ref,
        "policy_hash": HASH_A,
        "instance_policy_hash": HASH_A,
        "business_operation_id": "approval-operation",
        "instance_operation_id": "approval-operation",
        "decided_by_id": "employee-budget-approver",
        "approval_proof_ref": f"eos.approval-proof:{APPROVAL_ID}",
    }


def _commit(runtime, payload, *, operation=None):
    _approve(runtime, payload)
    return runtime.service.commit(
        tenant_id=TENANT,
        company_id=COMPANY_ID,
        payload=payload,
        required_operation=operation,
    )


def test_ca00s2_migration_and_openapi_are_additive() -> None:
    migration = next(
        item
        for item in load_migrations("nex-eos")
        if item.version == "2567_eos_annual_budget_book"
    )
    compact = " ".join(migration.sql.lower().split())
    assert "create table if not exists eos_budget_book" in compact
    assert "'child_only', 'mother_and_child'" in compact
    assert "ux_eos_budget_book_year_version" in compact
    assert all(
        constraint.name is None or len(constraint.name) <= 63
        for constraint in EOS_BUDGET_BOOK_TABLE.constraints
    )

    spec = yaml.safe_load(
        Path("contracts/openapi/nex-eos.openapi.yaml").read_text(encoding="utf-8")
    )
    paths = spec["paths"]
    assert (
        paths["/internal/v2/finance/budget-books"]["post"]["operationId"]
        == "FINANCE.BUDGET_BOOK.CREATE"
    )
    assert (
        paths["/internal/v2/finance/budget-books/current"]["get"][
            "x-nex-side-effect-free"
        ]
        is True
    )


def test_budget_book_create_replay_and_effective_policy_revision() -> None:
    runtime = _runtime()
    first_payload = _payload()
    created = _commit(runtime, first_payload, operation="FINANCE.BUDGET_BOOK.CREATE")
    replay = _commit(runtime, first_payload, operation="FINANCE.BUDGET_BOOK.CREATE")
    second_payload = _payload(
        version=2,
        policy="MOTHER_AND_CHILD",
        effective_from="2026-07-01",
    )
    revised = _commit(
        runtime, second_payload, operation="FINANCE.BUDGET_BOOK.REVISE"
    )

    first_half = runtime.service.get_current(
        tenant_id=TENANT,
        company_id=COMPANY_ID,
        fiscal_year=2026,
        as_of=date(2026, 6, 30),
    )
    second_half = runtime.service.get_current(
        tenant_id=TENANT,
        company_id=COMPANY_ID,
        fiscal_year=2026,
        as_of=date(2026, 7, 1),
    )
    restarted_service = EosBudgetBookService(
        repository=runtime.repository,
        coordinator=runtime.coordinator,
        authorization_source=runtime.authorization_source,
        clock=lambda: NOW,
    )
    restarted = restarted_service.get_current(
        tenant_id=TENANT,
        company_id=COMPANY_ID,
        fiscal_year=2026,
        as_of=date(2026, 7, 1),
    )
    restarted_replay = restarted_service.commit(
        tenant_id=TENANT,
        company_id=COMPANY_ID,
        payload=second_payload,
        required_operation="FINANCE.BUDGET_BOOK.REVISE",
    )
    assert created["idempotency_disposition"] == "CREATED"
    assert replay["idempotency_disposition"] == "REPLAYED"
    assert revised["book_version"] == 2
    assert first_half["posting_policy"] == "CHILD_ONLY"
    assert second_half["posting_policy"] == "MOTHER_AND_CHILD"
    assert restarted["book_hash"] == second_half["book_hash"]
    assert restarted_replay["idempotency_disposition"] == "REPLAYED"
    with runtime.sessions() as session:
        assert session.scalar(select(func.count()).select_from(EOS_BUDGET_BOOK_TABLE)) == 2
        assert session.scalar(select(func.count()).select_from(EOS_OUTBOX_TABLE)) == 2
    runtime.engine.dispose()


def test_budget_book_closing_and_closed_are_terminal() -> None:
    runtime = _runtime()
    _commit(runtime, _payload())
    _commit(runtime, _payload(version=2, state="CLOSING"))
    _commit(runtime, _payload(version=3, state="CLOSED"))
    with pytest.raises(EosBudgetBookError, match="cannot transition"):
        _commit(runtime, _payload(version=4, state="ACTIVE"))
    runtime.engine.dispose()


def test_budget_book_rejects_duplicate_year_identity_and_non_root_mother() -> None:
    runtime = _runtime()
    _commit(runtime, _payload())
    with pytest.raises(EosBudgetBookError, match="another Budget Book"):
        _commit(
            runtime,
            _payload(
                version=2,
                book_id="a1000000-0000-4000-8000-000000000099",
            ),
        )

    other = _runtime()
    with other.sessions.begin() as session:
        session.execute(
            update(EOS_PROJECT_TABLE)
            .where(EOS_PROJECT_TABLE.c.project_id == MOTHER_ID)
            .values(
                parent_project_id=str(uuid.uuid4()),
                nvt_project_id=None,
                hierarchy_depth=2,
            )
        )
    with pytest.raises(EosBudgetBookError, match="approved root Project"):
        _commit(other, _payload())
    runtime.engine.dispose()
    other.engine.dispose()


@pytest.mark.parametrize(
    ("mutate", "error"),
    [
        (lambda value: value.update(extra="bad"), "payload"),
        (lambda value: value.update(schema_version="v0"), "schema_version"),
        (lambda value: value.update(budget_book={}), "budget_book"),
        (lambda value: value.update(payload_hash="bad"), "payload_hash"),
        (
            lambda value: value["budget_book"].update(posting_policy="DIRECT"),
            "posting_policy",
        ),
        (
            lambda value: value["budget_book"].update(state="DRAFT"),
            "state",
        ),
        (
            lambda value: value["budget_book"].update(effective_from="2027-01-01"),
            "fiscal_year",
        ),
        (
            lambda value: value["budget_book"].update(effective_until="2025-12-31"),
            "effective_until",
        ),
    ],
)
def test_budget_book_command_fail_closed_matrix(mutate, error) -> None:
    payload = _payload()
    mutate(payload)
    with pytest.raises(EosBudgetBookError, match=error):
        parse_budget_book_commit(
            tenant_id=TENANT,
            company_id=COMPANY_ID,
            payload=payload,
        )


def test_budget_book_denied_authority_and_operation_mismatch_have_zero_mutation() -> None:
    runtime = _runtime(authorization=AuthorizationSource(scopes=["finance:other"]))
    payload = _payload()
    _approve(runtime, payload)
    with pytest.raises(EosBudgetBookError) as denied:
        runtime.service.commit(
            tenant_id=TENANT,
            company_id=COMPANY_ID,
            payload=payload,
        )
    assert denied.value.status_code == 403
    with runtime.sessions() as session:
        assert session.scalar(select(func.count()).select_from(EOS_BUDGET_BOOK_TABLE)) == 0

    allowed = _runtime()
    payload = _payload()
    _approve(allowed, payload)
    with pytest.raises(EosBudgetBookError, match="requested operation"):
        allowed.service.commit(
            tenant_id=TENANT,
            company_id=COMPANY_ID,
            payload=payload,
            required_operation="FINANCE.BUDGET_BOOK.REVISE",
        )
    runtime.engine.dispose()
    allowed.engine.dispose()


def test_budget_book_api_create_revise_get_and_path_mismatch(monkeypatch) -> None:
    runtime = _runtime()
    app = FastAPI()
    app.state.eos_budget_book_service = runtime.service
    register_budget_book_routes(app)
    monkeypatch.setattr(budget_book_api, "_admit", lambda *args, **kwargs: None)
    client = TestClient(app)
    headers = {"X-NeX-Tenant-Id": TENANT, "X-NeX-Company-Id": COMPANY_ID}

    first = _payload()
    _approve(runtime, first)
    response = client.post(
        "/internal/v2/finance/budget-books", json=first, headers=headers
    )
    assert response.status_code == 201

    second = _payload(version=2, policy="MOTHER_AND_CHILD")
    _approve(runtime, second)
    response = client.post(
        f"/internal/v2/finance/budget-books/{BOOK_ID}/revisions",
        json=second,
        headers=headers,
    )
    assert response.status_code == 201
    response = client.get(
        "/internal/v2/finance/budget-books/current",
        params={"fiscal_year": 2026, "as_of": "2026-12-31"},
        headers=headers,
    )
    assert response.status_code == 200
    assert response.json()["posting_policy"] == "MOTHER_AND_CHILD"

    mismatch = client.post(
        "/internal/v2/finance/budget-books/"
        "a1000000-0000-4000-8000-000000000099/revisions",
        json=second,
        headers=headers,
    )
    assert mismatch.status_code == 422
    runtime.engine.dispose()


@pytest.mark.parametrize(
    ("mutation", "error"),
    [
        (
            lambda session: session.execute(
                delete(EOS_LEGAL_ENTITY_TABLE).where(
                    EOS_LEGAL_ENTITY_TABLE.c.company_id == COMPANY_ID
                )
            ),
            "LegalEntity",
        ),
        (
            lambda session: session.execute(
                update(EOS_LEGAL_ENTITY_TABLE)
                .where(EOS_LEGAL_ENTITY_TABLE.c.company_id == COMPANY_ID)
                .values(status="INACTIVE")
            ),
            "active LegalEntity",
        ),
        (
            lambda session: session.execute(
                update(EOS_PROJECT_TABLE)
                .where(EOS_PROJECT_TABLE.c.project_id == MOTHER_ID)
                .values(project_code="VO00O250001")
            ),
            "identity",
        ),
        (
            lambda session: session.execute(
                delete(EOS_PROJECT_COMPANY_BINDING_TABLE).where(
                    EOS_PROJECT_COMPANY_BINDING_TABLE.c.project_id == MOTHER_ID
                )
            ),
            "Company binding",
        ),
    ],
)
def test_budget_book_authority_foundation_guards(mutation, error) -> None:
    runtime = _runtime()
    with runtime.sessions.begin() as session:
        mutation(session)
    with pytest.raises(EosBudgetBookError, match=error):
        _commit(runtime, _payload())
    runtime.engine.dispose()


def test_budget_book_project_year_and_revision_order_guards() -> None:
    runtime = _runtime()
    with runtime.sessions.begin() as session:
        session.execute(
            update(EOS_PROJECT_TABLE)
            .where(EOS_PROJECT_TABLE.c.project_id == MOTHER_ID)
            .values(project_code="VO00O250001")
        )
    wrong_year = _payload()
    wrong_year["budget_book"]["mother_project_code"] = "VO00O250001"
    command = parse_budget_book_commit(
        tenant_id=TENANT, company_id=COMPANY_ID, payload=wrong_year
    )
    wrong_year["payload_hash"] = budget_book_payload_hash(command)
    with pytest.raises(EosBudgetBookError, match="code year"):
        _commit(runtime, wrong_year)
    runtime.engine.dispose()

    initial = _runtime()
    with pytest.raises(EosBudgetBookError, match="version 1"):
        _commit(initial, _payload(version=2))
    _commit(initial, _payload())
    with pytest.raises(EosBudgetBookError, match="next immutable revision"):
        _commit(initial, _payload(version=3))
    initial.engine.dispose()

    effective = _runtime()
    _commit(effective, _payload(effective_from="2026-07-01"))
    with pytest.raises(EosBudgetBookError, match="cannot move backward"):
        _commit(effective, _payload(version=2, effective_from="2026-06-01"))
    effective.engine.dispose()


def test_budget_book_service_hash_approval_transaction_and_query_guards() -> None:
    runtime = _runtime()
    payload = _payload()
    payload["payload_hash"] = HASH_B
    with pytest.raises(EosBudgetBookError, match="payload_hash"):
        runtime.service.commit(
            tenant_id=TENANT, company_id=COMPANY_ID, payload=payload
        )

    payload = _payload()
    runtime.repository.approval = None
    with pytest.raises(EosBudgetBookError, match="approval proof"):
        runtime.service.commit(
            tenant_id=TENANT, company_id=COMPANY_ID, payload=payload
        )

    class NoSessionCoordinator:
        def execute(self, request, mutation):
            return mutation(None)

    no_session = EosBudgetBookService(
        repository=runtime.repository,
        coordinator=NoSessionCoordinator(),
        authorization_source=runtime.authorization_source,
        clock=lambda: NOW,
    )
    _approve(runtime, payload)
    with pytest.raises(EosBudgetBookError, match="active EOS transaction"):
        no_session.commit(tenant_id=TENANT, company_id=COMPANY_ID, payload=payload)

    with pytest.raises(EosBudgetBookError, match="as_of"):
        runtime.service.get_current(
            tenant_id=TENANT,
            company_id=COMPANY_ID,
            fiscal_year=2026,
            as_of="2026-01-01",
        )
    with pytest.raises(EosBudgetBookError, match="not found"):
        runtime.service.get_current(
            tenant_id=TENANT,
            company_id=COMPANY_ID,
            fiscal_year=2025,
            as_of=date(2025, 1, 1),
        )
    runtime.engine.dispose()


@pytest.mark.parametrize(
    ("field", "value", "error"),
    [
        ("fiscal_year", 1999, "between 2000"),
        ("book_version", True, "positive integer"),
        ("business_operation_id", 1, "UUID"),
        ("business_operation_id", "not-a-uuid", "UUID"),
        ("idempotency_key", " padded ", "invalid format"),
        ("effective_from", 20260101, "ISO date"),
        ("effective_from", "2026-99-99", "ISO date"),
    ],
)
def test_budget_book_scalar_validation_branches(field, value, error) -> None:
    payload = _payload()
    target = payload["budget_book"] if field in payload["budget_book"] else payload
    target[field] = value
    with pytest.raises(EosBudgetBookError, match=error):
        parse_budget_book_commit(
            tenant_id=TENANT, company_id=COMPANY_ID, payload=payload
        )


def test_budget_book_effective_until_year_and_clock_guards() -> None:
    payload = _payload()
    payload["budget_book"]["effective_until"] = "2027-01-01"
    with pytest.raises(EosBudgetBookError, match="effective_until.*fiscal_year"):
        parse_budget_book_commit(
            tenant_id=TENANT, company_id=COMPANY_ID, payload=payload
        )

    runtime = _runtime()
    payload = _payload()
    _approve(runtime, payload)
    naive_clock = EosBudgetBookService(
        repository=runtime.repository,
        coordinator=runtime.coordinator,
        authorization_source=runtime.authorization_source,
        clock=lambda: datetime(2026, 1, 1),  # noqa: DTZ001 - invalid clock fixture
    )
    with pytest.raises(EosBudgetBookError, match="timezone-aware"):
        naive_clock.commit(tenant_id=TENANT, company_id=COMPANY_ID, payload=payload)
    runtime.engine.dispose()


def test_budget_book_api_fail_closed_admission_service_and_domain_errors(
    monkeypatch,
) -> None:
    denied = JSONResponse({"error": "denied"}, status_code=401)
    denied_app = FastAPI()
    register_budget_book_routes(denied_app)
    monkeypatch.setattr(budget_book_api, "_admit", lambda *args, **kwargs: denied)
    denied_client = TestClient(denied_app)
    headers = {"X-NeX-Tenant-Id": TENANT, "X-NeX-Company-Id": COMPANY_ID}
    assert denied_client.post(
        "/internal/v2/finance/budget-books", json=_payload(), headers=headers
    ).status_code == 401
    assert denied_client.post(
        f"/internal/v2/finance/budget-books/{BOOK_ID}/revisions",
        json=_payload(version=2),
        headers=headers,
    ).status_code == 401
    assert denied_client.get(
        "/internal/v2/finance/budget-books/current",
        params={"fiscal_year": 2026},
        headers=headers,
    ).status_code == 401

    unavailable_app = FastAPI()
    register_budget_book_routes(unavailable_app)
    monkeypatch.setattr(budget_book_api, "_admit", lambda *args, **kwargs: None)
    unavailable_client = TestClient(unavailable_app)
    assert unavailable_client.post(
        "/internal/v2/finance/budget-books", json=_payload(), headers=headers
    ).status_code == 503
    assert unavailable_client.get(
        "/internal/v2/finance/budget-books/current",
        params={"fiscal_year": 2026},
        headers=headers,
    ).status_code == 503

    runtime = _runtime()
    domain_app = FastAPI()
    domain_app.state.eos_budget_book_service = runtime.service
    register_budget_book_routes(domain_app)
    domain_client = TestClient(domain_app)
    assert domain_client.post(
        "/internal/v2/finance/budget-books", json=_payload(), headers=headers
    ).status_code == 404
    assert domain_client.get(
        "/internal/v2/finance/budget-books/current",
        params={"fiscal_year": 2025, "as_of": "2025-01-01"},
        headers=headers,
    ).status_code == 404
    runtime.engine.dispose()


def test_budget_book_admission_route_class_is_write_only(monkeypatch) -> None:
    captured = []

    def admit(request, authorization, **kwargs):
        captured.append(kwargs)

    monkeypatch.setattr(budget_book_api, "admit_service_token_from_request", admit)
    request = SimpleNamespace()
    assert budget_book_api._admit(request, None) is None
    assert budget_book_api._admit(request, None, write=True) is None
    assert "route_class" not in captured[0]
    assert captured[1]["route_class"] == "WRITE"


def test_budget_book_repository_exact_hash_conflict_and_mother_change() -> None:
    runtime = _runtime()
    payload = _payload()
    _commit(runtime, payload)
    command = parse_budget_book_commit(
        tenant_id=TENANT, company_id=COMPANY_ID, payload=payload
    )
    with runtime.sessions.begin() as session:
        session.execute(
            update(EOS_BUDGET_BOOK_TABLE)
            .where(EOS_BUDGET_BOOK_TABLE.c.budget_book_id == BOOK_ID)
            .values(book_hash=HASH_B)
        )
        with pytest.raises(EosBudgetBookError, match="immutable semantics"):
            runtime.repository.create_in_session(
                session, command, runtime.repository.approval, created_at=NOW
            )
    runtime.engine.dispose()

    changed = _runtime()
    _commit(changed, _payload())
    with changed.sessions.begin() as session:
        session.execute(
            update(EOS_BUDGET_BOOK_TABLE)
            .where(EOS_BUDGET_BOOK_TABLE.c.budget_book_id == BOOK_ID)
            .values(mother_project_id=str(uuid.uuid4()))
        )
    with pytest.raises(EosBudgetBookError, match="Mother Project cannot change"):
        _commit(changed, _payload(version=2))
    changed.engine.dispose()
