from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest
from nex_eos import (
    ELECTRONIC_APPROVAL_DOCUMENT_INVENTORY,
    EOS_EA_DOCUMENT_REVISION_TABLE,
    EOS_LEGAL_ENTITY_TABLE,
    EOS_METADATA,
    ElectronicApprovalDocumentDecisionInput,
    ElectronicApprovalDocumentRevisionInput,
    ElectronicApprovalDocumentSubmissionInput,
    EosElectronicApprovalDocumentError,
    SqlAlchemyEosElectronicApprovalCatalogRepository,
    SqlAlchemyEosElectronicApprovalDocumentRepository,
    candidate_definition_input,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from run_migrations import load_migrations
from sqlalchemy import create_engine, func, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

TENANT = "VO00"
COMPANY_ID = "31000000-0000-4000-8000-000000000001"
OWNER = "employee-1001"
OTHER_OWNER = "employee-2002"
NOW = datetime(2026, 11, 29, 10, 0, tzinfo=UTC)
PROJECT_CODE = "VO00D260001"


def _hash(value: str) -> str:
    return semantic_sha256_hash_ref({"value": value})


@pytest.fixture
def documents():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    EOS_METADATA.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with factory.begin() as session:
        session.execute(
            EOS_LEGAL_ENTITY_TABLE.insert().values(
                tenant_id=TENANT,
                company_id=COMPANY_ID,
                company_code="VO00",
                name="NeX Test Company",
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
    catalog = SqlAlchemyEosElectronicApprovalCatalogRepository(factory)
    repository = SqlAlchemyEosElectronicApprovalDocumentRepository(factory)
    yield repository, catalog, factory
    engine.dispose()


def _inventory(document_type_code: str):
    return next(
        item
        for item in ELECTRONIC_APPROVAL_DOCUMENT_INVENTORY
        if item.document_type_code == document_type_code
    )


def _activate(
    catalog,
    *,
    document_type_code: str = "HR.LEAVE.REQUEST",
    template_definition=None,
    definition_id: str | None = None,
):
    candidate = candidate_definition_input(
        _inventory(document_type_code),
        tenant_id=TENANT,
        catalog_version="2026.11",
        actor_subject_id="catalog-admin",
    )
    candidate = replace(
        candidate,
        definition_id=definition_id or str(uuid.uuid4()),
        template_definition=template_definition or candidate.template_definition,
        activation_blockers=(),
        handler_key="eos.electronic_approval_document.v1",
        oa_action="document:submit",
        approval_policy_ref="approval-policy:document:v1",
    )
    current = catalog.append_definition(candidate, created_at=NOW)
    for target in ("REVIEWED", "ADMITTED_INACTIVE", "ACTIVE"):
        current = catalog.transition(
            tenant_id=TENANT,
            definition_id=current["definition_id"],
            expected_version=current["activation"]["version"],
            target_state=target,
            actor_subject_id="catalog-operator",
            remaining_blockers=(),
            effective_from=NOW - timedelta(days=1) if target == "ACTIVE" else None,
            changed_at=NOW,
        )
    return current


def _revision(
    definition,
    *,
    document_id: str | None = None,
    revision_id: str | None = None,
    owner: str = OWNER,
    title: str = "휴가 신청",
    payload=None,
    project_code: str | None = None,
    attachments=(),
):
    return ElectronicApprovalDocumentRevisionInput(
        tenant_id=TENANT,
        document_id=document_id or str(uuid.uuid4()),
        revision_id=revision_id or str(uuid.uuid4()),
        definition_id=definition["definition_id"],
        company_id=COMPANY_ID,
        owner_subject_id=owner,
        title=title,
        payload=payload or {"details": "연차 휴가를 신청합니다."},
        project_code=project_code,
        attachment_manifest=attachments,
    )


def _submission(created, *, owner: str = OWNER, case_id: str | None = None):
    return ElectronicApprovalDocumentSubmissionInput(
        tenant_id=TENANT,
        document_id=created["document_id"],
        owner_subject_id=owner,
        expected_version=created["version"],
        expected_revision=created["current_revision_no"],
        content_hash=created["current_revision"]["content_hash"],
        approval_case_id=case_id or str(uuid.uuid4()),
        approval_line_hash=_hash("approval-line"),
    )


def _decision(submitted, decision="APPROVED", receipt="receipt"):
    return ElectronicApprovalDocumentDecisionInput(
        tenant_id=TENANT,
        document_id=submitted["document_id"],
        approval_case_id=submitted["approval_case_id"],
        decision=decision,
        approval_receipt_hash=_hash(receipt),
        decided_by_subject_id="approver-3003",
    )


def _error_code(exc) -> str:
    return exc.value.error_code


def test_draft_revision_is_append_only_owner_scoped_and_replay_safe(documents) -> None:
    repository, catalog, factory = documents
    definition = _activate(catalog)
    value = _revision(
        definition,
        attachments=(
            {
                "object_ref": "s3://private/leave-proof.pdf",
                "size": 128,
                "media_type": "application/pdf",
                "content_hash": _hash("leave-proof"),
            },
        ),
    )

    created = repository.create_draft(value, created_at=NOW)
    replay = repository.create_draft(value, created_at=NOW + timedelta(minutes=1))
    unchanged = repository.revise_draft(
        value,
        expected_version=1,
        expected_revision=1,
        actor_subject_id=OWNER,
        changed_at=NOW + timedelta(minutes=2),
    )
    revised = repository.revise_draft(
        replace(
            value,
            revision_id=str(uuid.uuid4()),
            title="휴가 신청 수정본",
            payload={"details": "연차 휴가 일정을 수정합니다."},
        ),
        expected_version=1,
        expected_revision=1,
        actor_subject_id=OWNER,
        changed_at=NOW + timedelta(minutes=3),
    )

    assert replay == created
    assert unchanged == created
    assert revised["version"] == revised["current_revision_no"] == 2
    assert revised["current_revision"]["predecessor_revision_no"] == 1
    assert revised["current_revision"]["attachment_manifest"][0]["size"] == 128
    assert (
        repository.get_owner(
            tenant_id=TENANT,
            document_id=value.document_id,
            owner_subject_id=OWNER,
        )
        == revised
    )
    assert (
        repository.get_owner(
            tenant_id=TENANT,
            document_id=value.document_id,
            owner_subject_id=OTHER_OWNER,
        )
        is None
    )
    assert (
        repository.get_owner(
            tenant_id=TENANT,
            document_id=str(uuid.uuid4()),
            owner_subject_id=OWNER,
        )
        is None
    )
    assert [
        item["document_id"]
        for item in repository.list_owner(
            tenant_id=TENANT, owner_subject_id=OWNER, states=["DRAFT"]
        )
    ] == [value.document_id]
    assert (
        repository.list_owner(tenant_id=TENANT, owner_subject_id=OWNER, states=[]) == []
    )
    retired = catalog.transition(
        tenant_id=TENANT,
        definition_id=definition["definition_id"],
        expected_version=definition["activation"]["version"],
        target_state="RETIRED",
        actor_subject_id="catalog-operator",
        changed_at=NOW + timedelta(hours=1),
    )
    assert retired["activation"]["state"] == "RETIRED"
    assert (
        repository.create_draft(
            replace(
                value,
                revision_id=str(uuid.uuid4()),
                title="휴가 신청 수정본",
                payload={"details": "연차 휴가 일정을 수정합니다."},
            ),
            created_at=NOW + timedelta(hours=2),
        )
        == revised
    )
    with factory() as session:
        assert (
            session.scalar(
                select(func.count()).select_from(EOS_EA_DOCUMENT_REVISION_TABLE)
            )
            == 2
        )


def test_submission_and_decision_lifecycle_is_idempotent(documents) -> None:
    repository, catalog, _factory = documents
    definition = _activate(catalog)
    created = repository.create_draft(_revision(definition), created_at=NOW)
    submission = _submission(created)

    submitted = repository.submit(submission, submitted_at=NOW + timedelta(minutes=1))
    assert (
        repository.submit(submission, submitted_at=NOW + timedelta(minutes=2))
        == submitted
    )
    approved = repository.apply_decision(
        _decision(submitted), decided_at=NOW + timedelta(minutes=3)
    )
    assert (
        repository.apply_decision(
            _decision(submitted), decided_at=NOW + timedelta(minutes=4)
        )
        == approved
    )
    assert approved["state"] == "APPROVED"
    assert approved["submitted_revision_no"] == 1
    assert approved["version"] == 3

    with pytest.raises(EosElectronicApprovalDocumentError) as conflict:
        repository.apply_decision(_decision(submitted, "REJECTED", "other"))
    assert _error_code(conflict) == "EA_DOCUMENT_CONFLICT"
    with pytest.raises(EosElectronicApprovalDocumentError) as revise:
        repository.revise_draft(
            _revision(
                definition,
                document_id=created["document_id"],
                revision_id=str(uuid.uuid4()),
            ),
            expected_version=approved["version"],
            expected_revision=1,
            actor_subject_id=OWNER,
        )
    assert _error_code(revise) == "EA_DOCUMENT_STATE_CONFLICT"


def test_rejection_and_draft_cancellation_are_terminal(documents) -> None:
    repository, catalog, _factory = documents
    definition = _activate(catalog)
    first = repository.create_draft(_revision(definition), created_at=NOW)
    submitted = repository.submit(_submission(first))
    rejected = repository.apply_decision(_decision(submitted, "REJECTED"))
    assert rejected["state"] == "REJECTED"

    second = repository.create_draft(_revision(definition), created_at=NOW)
    cancelled = repository.cancel_draft(
        tenant_id=TENANT,
        document_id=second["document_id"],
        owner_subject_id=OWNER,
        expected_version=1,
        cancelled_at=NOW + timedelta(minutes=1),
    )
    assert cancelled["state"] == "CANCELLED"
    assert (
        repository.cancel_draft(
            tenant_id=TENANT,
            document_id=second["document_id"],
            owner_subject_id=OWNER,
            expected_version=1,
        )
        == cancelled
    )
    with pytest.raises(EosElectronicApprovalDocumentError) as submit:
        repository.submit(_submission(second))
    assert _error_code(submit) == "EA_DOCUMENT_STATE_CONFLICT"


def test_project_policy_is_driven_by_catalog_not_storage_defaults(documents) -> None:
    repository, catalog, _factory = documents
    leave = _activate(catalog)
    memo = _activate(catalog, document_type_code="GENERAL.MEMO.PROPOSE")

    with pytest.raises(EosElectronicApprovalDocumentError) as forbidden:
        repository.create_draft(_revision(leave, project_code=PROJECT_CODE))
    assert _error_code(forbidden) == "EA_DOCUMENT_INVALID"

    no_project = repository.create_draft(
        _revision(memo, payload={"details": "전사 공지 기안"})
    )
    with_project = repository.create_draft(
        _revision(
            memo,
            payload={
                "project_code": PROJECT_CODE,
                "details": "Project 협조 기안",
            },
            project_code=PROJECT_CODE,
        )
    )
    assert no_project["current_revision"]["project_code"] is None
    assert with_project["current_revision"]["project_code"] == PROJECT_CODE


def test_typed_template_payload_and_attachments_are_fail_closed(documents) -> None:
    repository, catalog, _factory = documents
    template = {
        "template_kind": "FIELD_LIST",
        "title": {"default": "휴가신청서", "editable": True, "required": True},
        "fields": [
            {"key": "reason", "label": "사유", "control": "TEXT", "required": True},
            {"key": "on_date", "label": "일자", "control": "DATE", "required": True},
            {
                "key": "period",
                "label": "기간",
                "control": "DATE_RANGE",
                "required": True,
            },
            {"key": "days", "label": "일수", "control": "NUMBER", "required": True},
            {
                "key": "kind",
                "label": "유형",
                "control": "SELECT",
                "required": True,
                "options": ["ANNUAL", "HALF_DAY"],
            },
        ],
    }
    definition = _activate(catalog, template_definition=template)
    valid = _revision(
        definition,
        payload={
            "reason": "개인 사유",
            "on_date": "2026-12-01",
            "period": {"start": "2026-12-01", "end": "2026-12-02"},
            "days": "2.0",
            "kind": "ANNUAL",
        },
    )
    created = repository.create_draft(valid)
    assert created["current_revision"]["payload"]["days"] == "2.0"

    invalid_payloads = (
        {**valid.payload, "unknown": "x"},
        {**valid.payload, "on_date": "not-a-date"},
        {**valid.payload, "period": {"start": "2026-12-02", "end": "2026-12-01"}},
        {**valid.payload, "days": "02"},
        {**valid.payload, "kind": "UNKNOWN"},
        {key: value for key, value in valid.payload.items() if key != "reason"},
    )
    for payload in invalid_payloads:
        with pytest.raises(EosElectronicApprovalDocumentError) as error:
            repository.create_draft(
                replace(
                    valid,
                    document_id=str(uuid.uuid4()),
                    revision_id=str(uuid.uuid4()),
                    payload=payload,
                )
            )
        assert _error_code(error) == "EA_DOCUMENT_INVALID"

    invalid_attachments = (
        "not-a-sequence",
        ({"object_ref": "s3://x"},),
        (
            {
                "object_ref": "s3://x",
                "size": 0,
                "media_type": "text/plain",
                "content_hash": _hash("x"),
            },
        ),
    )
    for attachments in invalid_attachments:
        with pytest.raises(EosElectronicApprovalDocumentError):
            repository.create_draft(
                replace(
                    valid,
                    document_id=str(uuid.uuid4()),
                    revision_id=str(uuid.uuid4()),
                    attachment_manifest=attachments,
                )
            )


def test_non_financial_store_rejects_inactive_and_financial_definitions(
    documents,
) -> None:
    repository, catalog, _factory = documents
    inactive_candidate = candidate_definition_input(
        _inventory("HR.LEAVE.REQUEST"),
        tenant_id=TENANT,
        catalog_version="2026.11",
        actor_subject_id="catalog-admin",
    )
    inactive = catalog.append_definition(inactive_candidate, created_at=NOW)
    with pytest.raises(EosElectronicApprovalDocumentError) as unavailable:
        repository.create_draft(_revision(inactive), created_at=NOW)
    assert _error_code(unavailable) == "EA_DOCUMENT_DEFINITION_UNAVAILABLE"

    financial = _activate(
        catalog,
        document_type_code="FINANCE.PERSONAL_EXPENSE.CLAIM",
    )
    with pytest.raises(EosElectronicApprovalDocumentError) as wrong_store:
        repository.create_draft(
            _revision(
                financial,
                payload={
                    "project_code": PROJECT_CODE,
                    "requested_amount": {
                        "currency_code": "KRW",
                        "amount": "10000",
                    },
                    "details": "개인 경비",
                },
                project_code=PROJECT_CODE,
            )
        )
    assert _error_code(wrong_store) == "EA_DOCUMENT_INVALID"


def test_document_conflicts_and_authorization_fail_closed(documents) -> None:
    repository, catalog, _factory = documents
    definition = _activate(catalog)
    value = _revision(definition)
    created = repository.create_draft(value)

    with pytest.raises(EosElectronicApprovalDocumentError) as identity:
        repository.create_draft(replace(value, title="different"))
    assert _error_code(identity) == "EA_DOCUMENT_CONFLICT"
    with pytest.raises(EosElectronicApprovalDocumentError) as owner:
        repository.revise_draft(
            replace(value, revision_id=str(uuid.uuid4())),
            expected_version=1,
            expected_revision=1,
            actor_subject_id=OTHER_OWNER,
        )
    assert _error_code(owner) == "EA_DOCUMENT_FORBIDDEN"
    with pytest.raises(EosElectronicApprovalDocumentError) as stale:
        repository.revise_draft(
            replace(value, revision_id=str(uuid.uuid4())),
            expected_version=2,
            expected_revision=1,
            actor_subject_id=OWNER,
        )
    assert _error_code(stale) == "EA_DOCUMENT_VERSION_CONFLICT"
    with pytest.raises(EosElectronicApprovalDocumentError) as stale_cancel:
        repository.cancel_draft(
            tenant_id=TENANT,
            document_id=created["document_id"],
            owner_subject_id=OWNER,
            expected_version=2,
        )
    assert _error_code(stale_cancel) == "EA_DOCUMENT_VERSION_CONFLICT"

    memo = _activate(catalog, document_type_code="GENERAL.MEMO.PROPOSE")
    with pytest.raises(EosElectronicApprovalDocumentError) as changed_definition:
        repository.revise_draft(
            _revision(
                memo,
                document_id=created["document_id"],
                revision_id=str(uuid.uuid4()),
                payload={"details": "definition change"},
            ),
            expected_version=1,
            expected_revision=1,
            actor_subject_id=OWNER,
        )
    assert _error_code(changed_definition) == "EA_DOCUMENT_CONFLICT"
    with pytest.raises(EosElectronicApprovalDocumentError) as changed_owner:
        repository.revise_draft(
            replace(
                value,
                revision_id=str(uuid.uuid4()),
                owner_subject_id=OTHER_OWNER,
            ),
            expected_version=1,
            expected_revision=1,
            actor_subject_id=OWNER,
        )
    assert _error_code(changed_owner) == "EA_DOCUMENT_CONFLICT"
    with pytest.raises(EosElectronicApprovalDocumentError) as missing:
        repository.cancel_draft(
            tenant_id=TENANT,
            document_id=str(uuid.uuid4()),
            owner_subject_id=OWNER,
            expected_version=1,
        )
    assert _error_code(missing) == "EA_DOCUMENT_NOT_FOUND"

    bad_submission = replace(_submission(created), content_hash=_hash("stale-content"))
    with pytest.raises(EosElectronicApprovalDocumentError) as stale_content:
        repository.submit(bad_submission)
    assert _error_code(stale_content) == "EA_DOCUMENT_CONFLICT"
    with pytest.raises(EosElectronicApprovalDocumentError) as wrong_owner:
        repository.submit(_submission(created, owner=OTHER_OWNER))
    assert _error_code(wrong_owner) == "EA_DOCUMENT_FORBIDDEN"

    submitted = repository.submit(_submission(created))
    with pytest.raises(EosElectronicApprovalDocumentError) as replay_conflict:
        repository.submit(_submission(created, case_id=str(uuid.uuid4())))
    assert _error_code(replay_conflict) == "EA_DOCUMENT_CONFLICT"
    with pytest.raises(EosElectronicApprovalDocumentError) as wrong_case:
        repository.apply_decision(
            replace(_decision(submitted), approval_case_id=str(uuid.uuid4()))
        )
    assert _error_code(wrong_case) == "EA_DOCUMENT_CONFLICT"

    not_submitted = repository.create_draft(_revision(definition))
    with pytest.raises(EosElectronicApprovalDocumentError) as premature_decision:
        repository.apply_decision(
            ElectronicApprovalDocumentDecisionInput(
                tenant_id=TENANT,
                document_id=not_submitted["document_id"],
                approval_case_id=str(uuid.uuid4()),
                decision="APPROVED",
                approval_receipt_hash=_hash("premature"),
                decided_by_subject_id="approver-3003",
            )
        )
    assert _error_code(premature_decision) == "EA_DOCUMENT_STATE_CONFLICT"


def test_money_and_optional_template_fields_are_typed(documents) -> None:
    repository, catalog, _factory = documents
    travel = _activate(catalog, document_type_code="TRAVEL.DOMESTIC.REQUEST")
    base = _revision(
        travel,
        payload={
            "details": "국내 출장",
            "requested_amount": {"currency_code": "KRW", "amount": "120000"},
        },
    )
    created = repository.create_draft(base)
    assert created["current_revision"]["payload"]["requested_amount"] == {
        "currency_code": "KRW",
        "amount": "120000",
    }

    for requested_amount in (
        "120000",
        {"currency_code": "krw", "amount": "120000"},
        {"currency_code": "KRW", "amount": "01"},
    ):
        with pytest.raises(EosElectronicApprovalDocumentError):
            repository.create_draft(
                replace(
                    base,
                    document_id=str(uuid.uuid4()),
                    revision_id=str(uuid.uuid4()),
                    payload={
                        "details": "국내 출장",
                        "requested_amount": requested_amount,
                    },
                )
            )


def test_invalid_command_scalars_are_fail_closed(documents) -> None:
    repository, catalog, _factory = documents
    definition = _activate(catalog)
    created = repository.create_draft(_revision(definition))
    bad_commands = (
        lambda: repository.list_owner(
            tenant_id=TENANT, owner_subject_id=OWNER, states=["UNKNOWN"]
        ),
        lambda: repository.cancel_draft(
            tenant_id=TENANT,
            document_id=created["document_id"],
            owner_subject_id=OWNER,
            expected_version=0,
        ),
        lambda: repository.create_draft(
            _revision(definition), created_at=datetime(2026, 1, 1)
        ),
        lambda: repository.submit(
            replace(_submission(created), approval_line_hash="not-a-hash")
        ),
        lambda: repository.apply_decision(
            ElectronicApprovalDocumentDecisionInput(
                tenant_id=TENANT,
                document_id=created["document_id"],
                approval_case_id=str(uuid.uuid4()),
                decision="PENDING",
                approval_receipt_hash=_hash("bad-decision"),
                decided_by_subject_id="approver-3003",
            )
        ),
    )
    for command in bad_commands:
        with pytest.raises(EosElectronicApprovalDocumentError) as error:
            command()
        assert _error_code(error) == "EA_DOCUMENT_INVALID"


@pytest.mark.parametrize(
    ("change", "error_code"),
    (
        ({"document_id": "bad"}, "EA_DOCUMENT_INVALID"),
        ({"owner_subject_id": " bad"}, "EA_DOCUMENT_INVALID"),
        ({"title": ""}, "EA_DOCUMENT_INVALID"),
        ({"project_code": "BAD"}, "EA_DOCUMENT_INVALID"),
        ({"payload": "not-an-object"}, "EA_DOCUMENT_INVALID"),
    ),
)
def test_document_rejects_invalid_revision_identity(
    documents, change, error_code
) -> None:
    repository, catalog, _factory = documents
    definition = _activate(catalog)
    with pytest.raises(EosElectronicApprovalDocumentError) as error:
        repository.create_draft(replace(_revision(definition), **change))
    assert _error_code(error) == error_code


def test_document_repository_maps_storage_failures_to_retryable_unavailable() -> None:
    class BrokenFactory:
        def __call__(self):
            raise SQLAlchemyError("offline")

        def begin(self):
            raise SQLAlchemyError("offline")

    repository = SqlAlchemyEosElectronicApprovalDocumentRepository(BrokenFactory())
    with pytest.raises(EosElectronicApprovalDocumentError) as get_error:
        repository.get_owner(
            tenant_id=TENANT,
            document_id=str(uuid.uuid4()),
            owner_subject_id=OWNER,
        )
    assert get_error.value.status_code == 503
    assert get_error.value.retryable is True
    with pytest.raises(EosElectronicApprovalDocumentError) as list_error:
        repository.list_owner(tenant_id=TENANT, owner_subject_id=OWNER)
    assert list_error.value.retryable is True

    valid_revision = ElectronicApprovalDocumentRevisionInput(
        tenant_id=TENANT,
        document_id=str(uuid.uuid4()),
        revision_id=str(uuid.uuid4()),
        definition_id=str(uuid.uuid4()),
        company_id=COMPANY_ID,
        owner_subject_id=OWNER,
        title="Storage failure",
        payload={"details": "offline"},
    )
    calls = (
        lambda: repository.create_draft(valid_revision, created_at=NOW),
        lambda: repository.revise_draft(
            valid_revision,
            expected_version=1,
            expected_revision=1,
            actor_subject_id=OWNER,
            changed_at=NOW,
        ),
        lambda: repository.submit(
            ElectronicApprovalDocumentSubmissionInput(
                tenant_id=TENANT,
                document_id=valid_revision.document_id,
                owner_subject_id=OWNER,
                expected_version=1,
                expected_revision=1,
                content_hash=_hash("content"),
                approval_case_id=str(uuid.uuid4()),
                approval_line_hash=_hash("line"),
            ),
            submitted_at=NOW,
        ),
        lambda: repository.apply_decision(
            ElectronicApprovalDocumentDecisionInput(
                tenant_id=TENANT,
                document_id=valid_revision.document_id,
                approval_case_id=str(uuid.uuid4()),
                decision="APPROVED",
                approval_receipt_hash=_hash("receipt"),
                decided_by_subject_id="approver-3003",
            ),
            decided_at=NOW,
        ),
        lambda: repository.cancel_draft(
            tenant_id=TENANT,
            document_id=valid_revision.document_id,
            owner_subject_id=OWNER,
            expected_version=1,
            cancelled_at=NOW,
        ),
    )
    for call in calls:
        with pytest.raises(EosElectronicApprovalDocumentError) as error:
            call()
        assert error.value.retryable is True


def test_document_migration_is_admitted_append_only_and_short_named() -> None:
    migrations = load_migrations("nex-eos")
    versions = tuple(item.version for item in migrations)
    assert versions.count("2554_eos_electronic_approval_document") == 1
    migration = next(
        item
        for item in migrations
        if item.version == "2554_eos_electronic_approval_document"
    )
    assert "eos_ea_document_revision" in migration.sql
    assert "Electronic approval document revisions are immutable" in migration.sql
    assert "Electronic approval document identity is immutable" in migration.sql
    assert "eos_electronic_approval_document_revision" not in migration.sql
