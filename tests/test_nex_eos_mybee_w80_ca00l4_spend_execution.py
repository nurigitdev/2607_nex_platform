from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_eos import (
    EOS_APPROVED_DOCUMENT_TABLE,
    EOS_LEGAL_ENTITY_TABLE,
    EOS_NUMBER_COUNTER_TABLE,
    EOS_NUMBER_ENTITY_TABLE,
    EOS_NUMBER_ISSUE_TABLE,
    EOS_NUMBER_TENANT_TABLE,
    EOS_PROJECT_TABLE,
    EOS_SPEND_EVIDENCE_TABLE,
    EOS_SPEND_EXECUTION_TABLE,
    BusinessNumberProfileInput,
    EosBusinessNumberService,
    EosSpendExecutionError,
    EosSpendExecutionService,
    ResolvedObjectRef,
    SpendAllocationInput,
    SpendEvidenceInput,
    SpendExecutionDraftInput,
    SqlAlchemyEosSpendExecutionRepository,
)
from nex_eos import spend_executions as spend_module
from nex_eos.project_authorization import EosProjectAuthorizationEvidence
from nex_eos.spend_execution_api import register_spend_execution_routes
from nex_runtime import DEFAULT_SERVICE_SCOPE, issue_mock_service_token
from run_migrations import load_migrations
from sqlalchemy import create_engine, func, select, update
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

ROOT = Path(__file__).resolve().parents[1]
TENANT = "VO00"
COMPANY = "c4000000-0000-4000-8000-000000000001"
ENVELOPE = "c4000000-0000-4000-8000-000000000002"
PROJECT_A = "c4000000-0000-4000-8000-000000000003"
PROJECT_B = "c4000000-0000-4000-8000-000000000004"
PROJECT_CODE_A = "VO00D260001"
PROJECT_CODE_B = "VO00D260002"
RECORDER = "employee-1001"
NOW = datetime(2026, 11, 30, 3, 4, 5, tzinfo=UTC)
APPROVAL_HASH = "sha256:" + "a" * 64


class Resolver:
    def __init__(self) -> None:
        self.available = True

    def resolve_object_ref(self, **kwargs):
        if not self.available:
            raise RuntimeError("resolver unavailable")
        return ResolvedObjectRef(
            object_ref=kwargs["object_ref"],
            storage_owner="nex-ae-api",
            tenant_id=kwargs["tenant_id"],
            purpose=kwargs["required_purpose"],
            status="READY",
            content_sha256="b" * 64,
            size_bytes=321,
            media_type="application/pdf",
            authenticated=True,
            immutable=True,
            version_ref="version-001",
        )


class Authorizer:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def authorize(self, **kwargs):
        self.calls.append(kwargs)
        return EosProjectAuthorizationEvidence(
            decision_ref=f"oa:decision:{kwargs['project_id']}",
            project_code=kwargs["expected_project_code"],
            project_role="MEMBER",
            project_status="ACTIVE",
            source_version=7,
            projection_event_hash="sha256:" + "c" * 64,
            authorization_revision_hash="sha256:" + "d" * 64,
            decided_at=NOW.isoformat(),
        )


@pytest.fixture()
def runtime():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    for table in (
        EOS_LEGAL_ENTITY_TABLE,
        EOS_PROJECT_TABLE,
        EOS_APPROVED_DOCUMENT_TABLE,
        EOS_NUMBER_TENANT_TABLE,
        EOS_NUMBER_ENTITY_TABLE,
        EOS_NUMBER_COUNTER_TABLE,
        EOS_NUMBER_ISSUE_TABLE,
        EOS_SPEND_EXECUTION_TABLE,
        EOS_SPEND_EVIDENCE_TABLE,
    ):
        table.create(engine)
    # Allocation references both Project and SpendExecution and is created by
    # metadata order after its parents in production migrations.
    from nex_eos import EOS_SPEND_ALLOCATION_TABLE

    EOS_SPEND_ALLOCATION_TABLE.create(engine)
    sessions = sessionmaker(engine, expire_on_commit=False)
    with sessions.begin() as session:
        session.execute(
            EOS_LEGAL_ENTITY_TABLE.insert().values(
                tenant_id=TENANT,
                company_id=COMPANY,
                company_code="NVT",
                name="NVT Company",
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
        for index, (project_id, project_code) in enumerate(
            ((PROJECT_A, PROJECT_CODE_A), (PROJECT_B, PROJECT_CODE_B)), start=1
        ):
            session.execute(
                EOS_PROJECT_TABLE.insert().values(
                    tenant_id=TENANT,
                    project_id=project_id,
                    project_code=project_code,
                    project_request_code=f"VO00R26000{index}",
                    purpose_type="D",
                    origin="APPROVED_APPLICATION",
                    approval_evidence_ref=f"eos.approval:w80-ca00l4-{index}",
                    approval_evidence_hash="sha256:" + str(index) * 64,
                    project_owner_subject_id="employee-owner",
                    project_manager_subject_id="employee-pm",
                    agent_sync_state="IN_SYNC",
                    authorization_sync_state="IN_SYNC",
                    authorization_version=7,
                    name=f"Project {index}",
                    parent_project_id=None,
                    nvt_project_id=str(uuid.uuid4()),
                    hierarchy_depth=1,
                    status="ACTIVE",
                    start_date=date(2026, 1, 1),
                    end_date=None,
                    currency="KRW",
                    version=1,
                    created_at=NOW,
                    updated_at=NOW,
                )
            )
        session.execute(
            EOS_APPROVED_DOCUMENT_TABLE.insert().values(
                tenant_id=TENANT,
                envelope_id=ENVELOPE,
                company_id=COMPANY,
                approved_document_id="proposal:w80-ca00l4",
                document_revision=1,
                document_type="EXPENSE_PROPOSAL",
                work_code="FL0000001",
                document_content_hash="sha256:" + "1" * 64,
                attachment_manifest_hash="sha256:" + "2" * 64,
                business_approval_proof_id=str(uuid.uuid4()),
                scoped_document_evidence_id=None,
                business_proof_hash="sha256:" + "3" * 64,
                approval_policy_id=str(uuid.uuid4()),
                approval_policy_version=1,
                approval_policy_hash="sha256:" + "4" * 64,
                scope_type="PROJECT_SET",
                project_set_hash="sha256:" + "5" * 64,
                allowed_project_ids=[PROJECT_A, PROJECT_B],
                allowed_project_codes=[PROJECT_CODE_A, PROJECT_CODE_B],
                approved_amount=Decimal("1000.0000"),
                approved_currency="KRW",
                tolerance_policy_hash=None,
                valid_from=NOW - timedelta(days=1),
                valid_until=NOW + timedelta(days=30),
                state="ACTIVE",
                approved_at=NOW - timedelta(days=1),
                approved_by_ref_type="oa.user",
                approved_by_id="employee-approver",
                source_work_item_ref="wc:approval:w80-ca00l4",
                payload_hash=APPROVAL_HASH,
                created_business_operation_id=str(uuid.uuid4()),
                created_at=NOW - timedelta(days=1),
            )
        )
    numbers = EosBusinessNumberService(sessions, clock=lambda: NOW)
    numbers.register_profile(
        BusinessNumberProfileInput(
            tenant_id=TENANT,
            company_id=COMPANY,
            tenant_code="VO00",
            entity_code="NVT0",
            business_timezone="Asia/Seoul",
        ),
        created_at=NOW,
    )
    resolver = Resolver()
    repository = SqlAlchemyEosSpendExecutionRepository(
        sessions,
        business_numbers=numbers,
        evidence_resolver=resolver,
    )
    authorizer = Authorizer()
    service = EosSpendExecutionService(
        repository=repository,
        project_authorizer=authorizer,  # type: ignore[arg-type]
    )
    yield sessions, resolver, repository, authorizer, service
    engine.dispose()


def _draft(index: int = 1, amount: str = "600") -> SpendExecutionDraftInput:
    total = Decimal(amount)
    return SpendExecutionDraftInput(
        tenant_id=TENANT,
        execution_id=f"d4000000-0000-4000-8000-{index:012d}",
        company_id=COMPANY,
        envelope_id=ENVELOPE,
        recorder_subject_id=RECORDER,
        execution_date=NOW.date(),
        original_currency="KRW",
        executed_amount=total,
        allocations=(
            SpendAllocationInput(
                project_id=PROJECT_A,
                project_code=PROJECT_CODE_A,
                allocated_amount=total,
            ),
        ),
        replay_key=f"expense:w80-ca00l4:{index}",
        approved_document_hash=APPROVAL_HASH,
        source_type="SUPPLIER_INVOICE",
        source_ref=f"supplier:{index}",
    )


def _evidence(evidence_id: str | None = None) -> SpendEvidenceInput:
    return SpendEvidenceInput(
        evidence_id=evidence_id or "e4000000-0000-4000-8000-000000000001",
        evidence_type="TAX_INVOICE",
        object_ref="obj_w80_ca00l4_000001",
        display_name="tax-invoice.pdf",
        media_type="application/pdf",
        size_bytes=321,
        content_sha256="b" * 64,
        source_identity="supplier-1001",
        external_document_no="INV-2026-001",
        issue_date=NOW.date(),
        evidence_amount=Decimal(600),
        evidence_currency="KRW",
    )


def test_partial_execution_reservation_replay_and_cancellation(runtime) -> None:
    _sessions, _resolver, _repository, authorizer, service = runtime
    first = service.create_draft(_draft())
    assert first["state"] == "DRAFT"
    assert first["spend_execution_no"] is None
    assert first["available_amount"] == "1000.0000"

    recorded = service.record(
        tenant_id=TENANT,
        execution_id=_draft().execution_id,
        actor_subject_id=RECORDER,
        correlation_id="w80-ca00l4-first",
    )
    replay = service.record(
        tenant_id=TENANT,
        execution_id=_draft().execution_id,
        actor_subject_id=RECORDER,
        correlation_id="w80-ca00l4-first",
    )
    assert replay == recorded
    assert recorded["spend_execution_no"] == "VO00-NVT0-SE-2026-000001"
    assert recorded["active_execution_amount"] == "600.0000"
    assert recorded["available_amount"] == "400.0000"
    assert authorizer.calls[0]["action"] == "finance:spend-execution:record"

    service.create_draft(_draft(2, "400"))
    second = service.record(
        tenant_id=TENANT,
        execution_id=_draft(2, "400").execution_id,
        actor_subject_id=RECORDER,
        correlation_id="w80-ca00l4-second",
    )
    assert second["available_amount"] == "0.0000"
    cancelled = service.cancel(
        tenant_id=TENANT,
        execution_id=_draft(2, "400").execution_id,
        actor_subject_id=RECORDER,
    )
    assert cancelled["state"] == "CANCELLED"
    assert cancelled["available_amount"] == "400.0000"
    assert service.cancel(
        tenant_id=TENANT,
        execution_id=_draft(2, "400").execution_id,
        actor_subject_id=RECORDER,
    ) == cancelled


def test_allowance_project_and_allocation_conservation_fail_closed(runtime) -> None:
    sessions, _resolver, repository, _authorizer, service = runtime
    service.create_draft(_draft())
    service.record(
        tenant_id=TENANT,
        execution_id=_draft().execution_id,
        actor_subject_id=RECORDER,
        correlation_id="first",
    )
    service.create_draft(_draft(2, "500"))
    with pytest.raises(EosSpendExecutionError) as exceeded:
        repository.record(
            tenant_id=TENANT,
            execution_id=_draft(2, "500").execution_id,
            actor_subject_id=RECORDER,
            authorization_hash="sha256:" + "e" * 64,
            recorded_at=NOW,
        )
    assert exceeded.value.error_code == "EOS_SPEND_ALLOWANCE_EXCEEDED"
    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(EOS_NUMBER_ISSUE_TABLE)) == 1

    with pytest.raises(EosSpendExecutionError, match="allocations must equal"):
        service.create_draft(
            replace(
                _draft(3),
                allocations=(
                    SpendAllocationInput(PROJECT_A, PROJECT_CODE_A, Decimal(500)),
                ),
            )
        )
    with pytest.raises(EosSpendExecutionError) as outside:
        service.create_draft(
            replace(
                _draft(4),
                allocations=(
                    SpendAllocationInput(
                        str(uuid.uuid4()), "VO00D269999", Decimal(600)
                    ),
                ),
            )
        )
    assert outside.value.error_code == "EOS_SPEND_PROJECT_SCOPE_INVALID"


def test_evidence_is_private_object_bound_duplicate_safe_and_restart_safe(runtime) -> None:
    sessions, resolver, _repository, _authorizer, service = runtime
    service.create_draft(_draft())
    service.record(
        tenant_id=TENANT,
        execution_id=_draft().execution_id,
        actor_subject_id=RECORDER,
        correlation_id="evidence",
    )
    attached = service.attach_evidence(
        tenant_id=TENANT,
        execution_id=_draft().execution_id,
        actor_subject_id=RECORDER,
        value=_evidence(),
        created_at=NOW,
    )
    replay = service.attach_evidence(
        tenant_id=TENANT,
        execution_id=_draft().execution_id,
        actor_subject_id=RECORDER,
        value=_evidence(),
        created_at=NOW,
    )
    assert replay == attached
    assert attached["state"] == "EVIDENCE_READY"
    assert attached["evidence"][0]["object_ref"] == "obj_w80_ca00l4_000001"
    assert "bytes" not in attached["evidence"][0]

    with pytest.raises(EosSpendExecutionError) as duplicate:
        service.attach_evidence(
            tenant_id=TENANT,
            execution_id=_draft().execution_id,
            actor_subject_id=RECORDER,
            value=_evidence("e4000000-0000-4000-8000-000000000002"),
            created_at=NOW,
        )
    assert duplicate.value.error_code == "EOS_SPEND_EXECUTION_CONFLICT"
    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(EOS_SPEND_EVIDENCE_TABLE)) == 1

    resolver.available = False
    with pytest.raises(EosSpendExecutionError) as unavailable:
        service.attach_evidence(
            tenant_id=TENANT,
            execution_id=_draft().execution_id,
            actor_subject_id=RECORDER,
            value=replace(
                _evidence(),
                evidence_id="e4000000-0000-4000-8000-000000000003",
                object_ref="obj_w80_ca00l4_000003",
                external_document_no="INV-2026-003",
            ),
        )
    assert unavailable.value.retryable is True


def test_returned_voucher_correction_evidence_is_append_only_and_cas_safe(runtime) -> None:
    sessions, _resolver, repository, _authorizer, service = runtime
    service.create_draft(_draft())
    service.record(
        tenant_id=TENANT,
        execution_id=_draft().execution_id,
        actor_subject_id=RECORDER,
        correlation_id="correction-evidence",
    )
    service.attach_evidence(
        tenant_id=TENANT,
        execution_id=_draft().execution_id,
        actor_subject_id=RECORDER,
        value=_evidence(),
        created_at=NOW,
    )
    with sessions.begin() as session:
        session.execute(
            update(EOS_SPEND_EXECUTION_TABLE)
            .where(EOS_SPEND_EXECUTION_TABLE.c.execution_id == _draft().execution_id)
            .values(state="VOUCHER_LINKED")
        )
    addition = replace(
        _evidence(),
        evidence_id="e4000000-0000-4000-8000-000000000009",
        object_ref="obj_w80_ca00l4_000009",
        external_document_no="INV-2026-009",
    )
    resolved = repository.resolve_evidence(tenant_id=TENANT, value=addition)

    with sessions.begin() as session:
        amended = repository.append_correction_evidence_in_session(
            session,
            tenant_id=TENANT,
            execution_id=_draft().execution_id,
            actor_subject_id=RECORDER,
            evidence=resolved,
            updated_at=NOW + timedelta(seconds=1),
        )
    assert amended["state"] == "VOUCHER_LINKED"
    assert len(amended["evidence"]) == 2

    with sessions.begin() as session:
        replay = repository.append_correction_evidence_in_session(
            session,
            tenant_id=TENANT,
            execution_id=_draft().execution_id,
            actor_subject_id=RECORDER,
            evidence=resolved,
            updated_at=NOW + timedelta(seconds=2),
        )
    assert len(replay["evidence"]) == 2

    with sessions.begin() as session:
        with pytest.raises(EosSpendExecutionError, match="Only the spend recorder"):
            repository.append_correction_evidence_in_session(
                session,
                tenant_id=TENANT,
                execution_id=_draft().execution_id,
                actor_subject_id="employee-other",
                evidence=resolved,
            )
    tampered = {**resolved, "evidence_hash": "sha256:" + "f" * 64}
    with pytest.raises(EosSpendExecutionError, match="hash is invalid"):
        spend_module._resolved_evidence(tampered)


def test_correction_evidence_rejects_unlinked_and_cross_execution_identity(runtime) -> None:
    sessions, _resolver, repository, _authorizer, service = runtime
    service.create_draft(_draft())
    service.record(
        tenant_id=TENANT,
        execution_id=_draft().execution_id,
        actor_subject_id=RECORDER,
        correlation_id="unlinked-correction",
    )
    resolved = repository.resolve_evidence(tenant_id=TENANT, value=_evidence())
    with sessions.begin() as session:
        with pytest.raises(EosSpendExecutionError, match="linked VoucherCandidate"):
            repository.append_correction_evidence_in_session(
                session,
                tenant_id=TENANT,
                execution_id=_draft().execution_id,
                actor_subject_id=RECORDER,
                evidence=resolved,
            )

    service.attach_evidence(
        tenant_id=TENANT,
        execution_id=_draft().execution_id,
        actor_subject_id=RECORDER,
        value=_evidence(),
    )
    service.create_draft(_draft(2, "400"))
    service.record(
        tenant_id=TENANT,
        execution_id=_draft(2, "400").execution_id,
        actor_subject_id=RECORDER,
        correlation_id="cross-execution-correction",
    )
    with sessions.begin() as session:
        session.execute(
            update(EOS_SPEND_EXECUTION_TABLE)
            .where(EOS_SPEND_EXECUTION_TABLE.c.execution_id == _draft(2, "400").execution_id)
            .values(state="VOUCHER_LINKED")
        )
        with pytest.raises(EosSpendExecutionError, match="different semantics"):
            repository.append_correction_evidence_in_session(
                session,
                tenant_id=TENANT,
                execution_id=_draft(2, "400").execution_id,
                actor_subject_id=RECORDER,
                evidence=resolved,
            )


def test_owner_boundary_and_replay_semantics(runtime) -> None:
    _sessions, _resolver, repository, _authorizer, service = runtime
    created = service.create_draft(_draft())
    assert service.create_draft(_draft()) == created
    assert service.get(
        tenant_id=TENANT,
        execution_id=_draft().execution_id,
        actor_subject_id="employee-other",
    ) is None
    with pytest.raises(EosSpendExecutionError) as replay:
        service.create_draft(
            replace(
                _draft(),
                executed_amount=Decimal(601),
                allocations=(
                    SpendAllocationInput(PROJECT_A, PROJECT_CODE_A, Decimal(601)),
                ),
            )
        )
    assert replay.value.error_code == "EOS_SPEND_EXECUTION_CONFLICT"
    with pytest.raises(EosSpendExecutionError) as forbidden:
        repository.cancel(
            tenant_id=TENANT,
            execution_id=_draft().execution_id,
            actor_subject_id="employee-other",
        )
    assert forbidden.value.error_code == "EOS_SPEND_EXECUTION_FORBIDDEN"


def test_state_conflicts_and_exact_cancel_replay(runtime) -> None:
    _sessions, _resolver, repository, _authorizer, service = runtime
    service.create_draft(_draft())
    with pytest.raises(EosSpendExecutionError, match="active unlinked"):
        service.attach_evidence(
            tenant_id=TENANT,
            execution_id=_draft().execution_id,
            actor_subject_id=RECORDER,
            value=_evidence(),
        )
    recorded = service.record(
        tenant_id=TENANT,
        execution_id=_draft().execution_id,
        actor_subject_id=RECORDER,
        correlation_id="state-conflict",
    )
    with pytest.raises(EosSpendExecutionError, match="authority conflicts"):
        repository.record(
            tenant_id=TENANT,
            execution_id=_draft().execution_id,
            actor_subject_id=RECORDER,
            authorization_hash="sha256:" + "f" * 64,
        )
    cancelled = service.cancel(
        tenant_id=TENANT,
        execution_id=recorded["execution_id"],
        actor_subject_id=RECORDER,
    )
    assert service.cancel(
        tenant_id=TENANT,
        execution_id=recorded["execution_id"],
        actor_subject_id=RECORDER,
    ) == cancelled
    with pytest.raises(EosSpendExecutionError, match="DRAFT"):
        repository.record(
            tenant_id=TENANT,
            execution_id=recorded["execution_id"],
            actor_subject_id=RECORDER,
            authorization_hash="sha256:" + "f" * 64,
        )


@pytest.mark.parametrize(
    "operation",
    (
        lambda: spend_module._draft_payload(object()),
        lambda: spend_module._allocations(()),
        lambda: spend_module._allocations("invalid"),
        lambda: spend_module._allocations((object(),)),
        lambda: spend_module._allocations(
            (
                SpendAllocationInput(PROJECT_A, PROJECT_CODE_A, Decimal(1)),
                SpendAllocationInput(PROJECT_A, PROJECT_CODE_B, Decimal(1)),
            )
        ),
        lambda: spend_module._allocations(
            (
                SpendAllocationInput(PROJECT_A, PROJECT_CODE_A, Decimal(1)),
                SpendAllocationInput(PROJECT_B, PROJECT_CODE_A, Decimal(1)),
            )
        ),
        lambda: spend_module._uuid("id", "not-a-uuid"),
        lambda: spend_module._scoped_id("scope", "bad value"),
        lambda: spend_module._optional_text("", 10),
        lambda: spend_module._text("text", "", 10),
        lambda: spend_module._choice("choice", "bad", frozenset({"GOOD"})),
        lambda: spend_module._project_code("bad"),
        lambda: spend_module._currency("K"),
        lambda: spend_module._hash_ref("hash", "bad"),
        lambda: spend_module._object_ref("bad/reference"),
        lambda: spend_module._media_type("bad"),
        lambda: spend_module._sha256("bad"),
        lambda: spend_module._money("not-money"),
        lambda: spend_module._money(0),
        lambda: spend_module._money_or_zero(-1),
        lambda: spend_module._optional_money(Decimal(1), None),
        lambda: spend_module._date("date", NOW),
        lambda: spend_module._instant(NOW.date()),
        lambda: spend_module._stored_instant("bad"),
        lambda: spend_module._non_negative_int("size", True),
        lambda: spend_module._non_negative_int("size", "bad"),
        lambda: spend_module._non_negative_int("size", -1),
    ),
)
def test_domain_input_validation_is_typed_and_fail_closed(operation) -> None:
    with pytest.raises(EosSpendExecutionError) as caught:
        operation()
    assert caught.value.status_code in {409, 422, 503}


def test_resolved_object_integrity_and_wire_helpers() -> None:
    with pytest.raises(EosSpendExecutionError, match="invalid result"):
        spend_module._require_resolved_object(
            object(),
            tenant_id=TENANT,
            object_ref="obj_w80_ca00l4_000001",
            media_type="application/pdf",
            size_bytes=321,
            content_sha256="b" * 64,
        )
    mismatched = ResolvedObjectRef(
        object_ref="obj_w80_ca00l4_000001",
        storage_owner="nex-ae-api",
        tenant_id=TENANT,
        purpose="WRONG_PURPOSE",
        status="READY",
        content_sha256="b" * 64,
        size_bytes=321,
        media_type="application/pdf",
        authenticated=True,
        immutable=True,
        version_ref=None,
    )
    with pytest.raises(EosSpendExecutionError, match="does not match"):
        spend_module._require_resolved_object(
            mismatched,
            tenant_id=TENANT,
            object_ref="obj_w80_ca00l4_000001",
            media_type="application/pdf",
            size_bytes=321,
            content_sha256="b" * 64,
        )
    value = uuid.uuid4()
    assert spend_module._wire({"id": value, "optional": None}) == {
        "id": str(value),
        "optional": None,
    }
    assert spend_module._optional_money(None, None) == (None, None)
    assert spend_module._stored_instant(None) is None


def test_migration_is_additive_short_named_and_inventory_admitted() -> None:
    path = ROOT / "database/nex-eos/migrations/2557_eos_spend_execution_evidence.sql"
    sql = path.read_text(encoding="utf-8")
    for name in (
        "eos_spend_execution",
        "eos_spend_allocation",
        "eos_spend_evidence",
    ):
        assert f"CREATE TABLE IF NOT EXISTS {name}" in sql
        assert len(name) <= 24
    assert "trg_eos_spend_allocation_append_only" in sql
    assert "trg_eos_spend_evidence_append_only" in sql
    versions = [migration.version for migration in load_migrations("nex-eos")]
    assert versions.count("2557_eos_spend_execution_evidence") == 1


class ApiService:
    def __init__(self) -> None:
        self.created: SpendExecutionDraftInput | None = None
        self.evidence: SpendEvidenceInput | None = None

    def create_draft(self, value: SpendExecutionDraftInput) -> dict[str, Any]:
        self.created = value
        return {"execution_id": value.execution_id, "state": "DRAFT"}

    def get(self, **kwargs) -> dict[str, Any] | None:
        if kwargs["execution_id"] == _draft().execution_id:
            return {"execution_id": kwargs["execution_id"], "state": "DRAFT"}
        return None

    def record(self, **kwargs) -> dict[str, Any]:
        return {
            "execution_id": kwargs["execution_id"],
            "state": "RECORDED",
            "spend_execution_no": "VO00-NVT0-SE-2026-000001",
        }

    def attach_evidence(self, **kwargs) -> dict[str, Any]:
        self.evidence = kwargs["value"]
        return {"execution_id": kwargs["execution_id"], "state": "EVIDENCE_READY"}

    def cancel(self, **kwargs) -> dict[str, Any]:
        return {"execution_id": kwargs["execution_id"], "state": "CANCELLED"}


def _api_headers() -> dict[str, str]:
    token = issue_mock_service_token(
        service_id="nex-ae-api",
        audience="nex-eos",
        scopes=(DEFAULT_SERVICE_SCOPE,),
    )
    return {
        "Authorization": f"Bearer {token.access_token}",
        "X-NeX-Tenant-Id": TENANT,
        "X-NeX-Subject-Id": RECORDER,
    }


def _api_client(*, available: bool = True) -> tuple[TestClient, ApiService]:
    app = FastAPI()
    service = ApiService()
    app.state.eos_spend_execution_service = service if available else None
    register_spend_execution_routes(app)
    return TestClient(app), service


def test_product_api_is_trusted_owner_scoped_and_fail_closed() -> None:
    client, service = _api_client()
    created = client.post(
        "/internal/v2/spend-executions",
        headers=_api_headers(),
        json={
            "execution_id": _draft().execution_id,
            "company_id": COMPANY,
            "envelope_id": ENVELOPE,
            "execution_date": "2026-11-30",
            "original_currency": "KRW",
            "executed_amount": "600.0000",
            "allocations": [
                {
                    "project_id": PROJECT_A,
                    "project_code": PROJECT_CODE_A,
                    "allocated_amount": "600.0000",
                }
            ],
            "replay_key": "api-replay-001",
            "approved_document_hash": APPROVAL_HASH,
            "source_type": "SUPPLIER_INVOICE",
        },
    )
    recorded = client.post(
        f"/internal/v2/spend-executions/{_draft().execution_id}:record",
        headers=_api_headers(),
    )
    attached = client.post(
        f"/internal/v2/spend-executions/{_draft().execution_id}:evidence",
        headers=_api_headers(),
        json={
            "evidence_id": _evidence().evidence_id,
            "evidence_type": "TAX_INVOICE",
            "object_ref": "obj_w80_ca00l4_000001",
            "display_name": "invoice.pdf",
            "media_type": "application/pdf",
            "size_bytes": 321,
            "content_sha256": "b" * 64,
            "external_document_no": "INV-001",
        },
    )

    assert created.status_code == 201
    assert recorded.json()["spend_execution_no"] == "VO00-NVT0-SE-2026-000001"
    assert attached.status_code == 200
    assert service.created is not None
    assert service.created.tenant_id == TENANT
    assert service.created.recorder_subject_id == RECORDER
    assert service.evidence is not None
    assert service.evidence.object_ref == "obj_w80_ca00l4_000001"
    assert client.get(
        f"/internal/v2/spend-executions/{uuid.uuid4()}",
        headers=_api_headers(),
    ).status_code == 404
    assert client.get(
        f"/internal/v2/spend-executions/{_draft().execution_id}",
        headers={
            "X-NeX-Tenant-Id": TENANT,
            "X-NeX-Subject-Id": RECORDER,
        },
    ).status_code == 401
    unavailable, _ = _api_client(available=False)
    assert unavailable.post(
        "/internal/v2/spend-executions",
        headers=_api_headers(),
        json={},
    ).status_code == 503
    assert client.post(
        "/internal/v2/spend-executions",
        headers=_api_headers(),
        json={"execution_date": 20261130, "allocations": []},
    ).status_code == 422
    assert client.post(
        f"/internal/v2/spend-executions/{_draft().execution_id}:evidence",
        headers=_api_headers(),
        json={"size_bytes": True},
    ).status_code == 422


def test_openapi_admits_the_spend_execution_lifecycle() -> None:
    spec = yaml.safe_load(
        (ROOT / "contracts/openapi/nex-eos.openapi.yaml").read_text(encoding="utf-8")
    )
    paths = spec["paths"]
    assert paths["/internal/v2/spend-executions"]["post"]["operationId"] == (
        "FINANCE.SPEND_EXECUTION.CREATE"
    )
    assert paths["/internal/v2/spend-executions/{execution_id}"]["get"][
        "operationId"
    ] == "FINANCE.SPEND_EXECUTION.GET"
    for action, operation in (
        ("record", "FINANCE.SPEND_EXECUTION.RECORD"),
        ("evidence", "FINANCE.SPEND_EXECUTION.ATTACH_EVIDENCE"),
        ("cancel", "FINANCE.SPEND_EXECUTION.CANCEL"),
    ):
        assert paths[
            f"/internal/v2/spend-executions/{{execution_id}}:{action}"
        ]["post"]["operationId"] == operation
