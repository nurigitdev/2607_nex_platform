"""Lock-boundary unit tests; SQLite is compatibility, not concurrency evidence."""

from dataclasses import replace
from types import SimpleNamespace
from uuid import uuid4

import pytest
from nex_eos import electronic_approval_documents as module
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from test_nex_eos_mybee_w80_ca00j3_non_financial_document import (
    NOW,
    OTHER_OWNER,
    _activate,
    _revision,
)
from test_nex_eos_mybee_w80_ca00j3_non_financial_document import (
    documents as _documents,
)

documents = _documents


@pytest.mark.parametrize("dialect", [None, "sqlite", "postgresql"])
def test_existing_eos_transaction_lock_pattern_is_tenant_document_scoped(dialect):
    calls = []
    session = SimpleNamespace(
        bind=SimpleNamespace(dialect=SimpleNamespace(name=dialect))
        if dialect
        else None,
        execute=lambda *args: calls.append(args),
    )
    identity = str(uuid4())
    module._lock_document_identity(session, tenant_id="tenant-a", document_id=identity)
    module._lock_document_identity(session, tenant_id="tenant-b", document_id=identity)
    if dialect == "postgresql":
        assert len(calls) == 2
        assert (
            str(calls[0][0])
            == "SELECT pg_advisory_xact_lock(hashtextextended(:scope, 0))"
        )
        assert calls[0][1] == {
            "scope": f"electronic-approval-document:tenant-a:{identity}"
        }
        assert calls[1][1] == {
            "scope": f"electronic-approval-document:tenant-b:{identity}"
        }
    else:
        assert not calls


def test_normalized_identity_is_locked_before_absent_row_lookup_and_replay(
    documents, monkeypatch
):
    repository, catalog, sessions = documents
    command = _revision(_activate(catalog), document_id=str(uuid4()).upper())
    calls = []
    lock, lookup = module._lock_document_identity, module._document

    def locked(session, **identity):
        calls.append(("lock", identity))
        return lock(session, **identity)

    def looked(session, **identity):
        calls.append(("lookup", identity))
        return lookup(session, **identity)

    monkeypatch.setattr(module, "_lock_document_identity", locked)
    monkeypatch.setattr(module, "_document", looked)
    first = repository.create_draft(command, created_at=NOW)
    assert repository.create_draft(command, created_at=NOW) == first
    assert [kind for kind, _ in calls] == ["lock", "lookup", "lock", "lookup"]
    assert calls[0][1] == {
        "tenant_id": command.tenant_id,
        "document_id": command.document_id.lower(),
    }
    assert (
        repository.create_draft(
            replace(command, revision_id=str(uuid4())), created_at=NOW
        )
        == first
    )
    for changed in (
        replace(command, title="Different request"),
        replace(command, owner_subject_id=OTHER_OWNER),
    ):
        with pytest.raises(module.EosElectronicApprovalDocumentError) as failure:
            repository.create_draft(changed, created_at=NOW)
        assert failure.value.error_code == "EA_DOCUMENT_CONFLICT"
    with sessions() as session:
        assert (
            session.scalar(
                select(func.count()).select_from(module.EOS_EA_DOCUMENT_TABLE)
            )
            == 1
        )
        assert (
            session.scalar(
                select(func.count()).select_from(module.EOS_EA_DOCUMENT_REVISION_TABLE)
            )
            == 1
        )


@pytest.mark.parametrize(
    "change", [{"tenant_id": " bad"}, {"document_id": "not-a-uuid"}]
)
def test_invalid_identity_cannot_acquire_a_lock(documents, monkeypatch, change):
    repository, catalog, _ = documents
    monkeypatch.setattr(
        module,
        "_lock_document_identity",
        lambda *a, **k: pytest.fail("invalid lock identity"),
    )
    with pytest.raises(module.EosElectronicApprovalDocumentError) as failure:
        repository.create_draft(
            replace(_revision(_activate(catalog)), **change), created_at=NOW
        )
    assert failure.value.error_code == "EA_DOCUMENT_INVALID"


@pytest.mark.parametrize("prepared", [False, True])
def test_both_creation_entries_fail_closed_on_lock_failure(
    documents, monkeypatch, prepared
):
    repository, catalog, sessions = documents
    command = _revision(_activate(catalog))
    calls = []

    def unavailable(session, **identity):
        calls.append(identity)
        raise SQLAlchemyError("test-only lock dependency failure")

    monkeypatch.setattr(module, "_lock_document_identity", unavailable)
    operation = (
        repository.prepare_leave_cancellation if prepared else repository.create_draft
    )
    with pytest.raises(module.EosElectronicApprovalDocumentError) as failure:
        operation(command, created_at=NOW)
    assert failure.value.status_code == 503 and failure.value.retryable
    assert calls == [
        {"tenant_id": command.tenant_id, "document_id": command.document_id}
    ]
    with sessions() as session:
        assert (
            session.scalar(
                select(func.count()).select_from(module.EOS_EA_DOCUMENT_TABLE)
            )
            == 0
        )
        assert (
            session.scalar(
                select(func.count()).select_from(module.EOS_EA_DOCUMENT_REVISION_TABLE)
            )
            == 0
        )
