"""HR terminal-effect fault injection at component seams, not live fixtures."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import replace
from datetime import date, timedelta
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from nex_eos import (
    EOS_EA_DOCUMENT_TABLE,
    EOS_SCOPED_APPROVAL_CASE_TABLE,
    outbox_publication,
)
from nex_eos.electronic_approval_documents import EOS_EA_DOCUMENT_REVISION_TABLE
from nex_eos.hr_approval_effects import (
    EosHrEffectError,
    EosHrEffectSource,
    effect_requests,
    require_effect_template,
)
from nex_eos.hr_outbox_transport import HttpHrApprovalEffectTransport
from nex_eos.oa_outbox_transport import RoutingEosOutboxTransport
from nex_eos.outbox_publication import (
    EosOutboxPublicationError,
    EosOutboxPublishReceipt,
    SqlAlchemyEosOutboxPublisher,
    _record_failure,
)
from nex_runtime.hr_effect_contracts import (
    HR_EFFECT_EVENT_TYPE,
    HR_EFFECT_HANDLER,
    HrEffectAck,
)
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from test_nex_eos_mybee_document_signoff_finalization import NOW, TENANT
from test_nex_eos_mybee_w80_ca00za9c_terminal_effect import (
    approve,
    effect_rows,
    setup_product,
    submit_document,
)
from test_nex_eos_mybee_w80_ca00za9c_transport import event


def _definition(operation, **updates):
    return {
        "handler_key": HR_EFFECT_HANDLER,
        "document_type_code": operation,
        **updates,
    }


def test_hr_handler_requires_explicit_operation_and_complete_typed_template():
    assert effect_requests({"handler_key": "legacy"}, {}) == []
    with pytest.raises(ValueError, match="not admitted"):
        effect_requests(_definition("HR.UNKNOWN.REQUEST"), {})
    for fields in (
        [{"key": "employee_ref"}],
        [],
        [{"key": "policy_id", "control": "SELECT", "required": True}],
        [{"key": "policy_id", "control": "TEXT", "required": False}],
    ):
        with pytest.raises(ValueError):
            require_effect_template(
                _definition(
                    "HR.FLEXIBLE_SCHEDULE.REQUEST",
                    template_definition={"fields": fields},
                )
            )


@pytest.mark.parametrize(
    "start,end", [("2026-12-02", "2026-12-01"), ("2026-01-01", "2027-01-02")]
)
def test_leave_interval_rejects_reverse_or_unbounded_dates(start, end):
    with pytest.raises(ValueError, match="1 to 366"):
        effect_requests(
            _definition("HR.LEAVE.REQUEST"),
            {
                "leave_dates": {"start": start, "end": end},
                "leave_class": "ANNUAL_LEAVE",
                "quantity_minutes": 120,
            },
        )


def test_schedule_and_optional_exception_inputs_keep_operation_semantics():
    effects = effect_requests(
        _definition("HR.FLEXIBLE_SCHEDULE.REQUEST"),
        {"policy_id": str(uuid4()), "effective_from": "2026-12-01"},
    )
    assert len(effects) == 1 and effects[0].effective_until is None
    exception = {
        "exception_kind": "MISSING_IN",
        "effective_from": "2026-12-01T00:00:00Z",
        "effective_until": "2026-12-01T01:00:00Z",
    }
    effect = effect_requests(_definition("HR.ATTENDANCE.ADJUST"), exception)[0]
    assert effect.recognized_minutes is None
    with pytest.raises(ValueError, match="differs"):
        effect_requests(_definition("HR.DIRECT_ATTENDANCE.REQUEST"), exception)
    effect = effect_requests(
        _definition("HR.LEAVE.REQUEST"),
        {
            "leave_dates": {"start": "2026-12-01", "end": "2026-12-01"},
            "leave_class": "ANNUAL_LEAVE",
            "quantity_minutes": 120,
        },
        date(2026, 11, 20),
    )[0]
    assert effect.reserve_from == date(2026, 11, 20)


@pytest.fixture
def approved():
    runtime = setup_product()
    approve(runtime, submit_document(runtime))
    try:
        yield runtime
    finally:
        runtime.sessions.kw["bind"].dispose()


@pytest.mark.parametrize(
    "fault,code",
    [
        ("definition", "HR_EFFECT_DEFINITION_CHANGED"),
        ("missing_employee", "HR_EMPLOYEE_MAPPING_UNPROVEN"),
        ("inactive_employee", "HR_EMPLOYEE_MAPPING_UNPROVEN"),
        ("company", "HR_EMPLOYEE_COMPANY_MISMATCH"),
        ("decisions", "HR_EFFECT_DECISIONS_INCOMPLETE"),
    ],
)
def test_terminal_observer_fails_closed_without_complete_owner_proof(
    approved, monkeypatch, fault, code
):
    observer = approved.finalizer._electronic_terminal_observer
    with approved.sessions() as session:
        case = dict(
            session.execute(select(EOS_SCOPED_APPROVAL_CASE_TABLE)).mappings().one()
        )
        row = dict(session.execute(select(EOS_EA_DOCUMENT_TABLE)).mappings().one())
        revision = dict(
            session.execute(select(EOS_EA_DOCUMENT_REVISION_TABLE)).mappings().one()
        )
        document = {**row, "current_revision": revision}
        if fault == "definition":
            document["current_revision"]["definition_digest"] = "sha256:" + "0" * 64
        elif fault in {"missing_employee", "inactive_employee"}:
            monkeypatch.setattr(
                "nex_eos.hr_approval_effects.SqlAlchemyEosEmployeeDirectoryRepository.get_profile",
                lambda *args, **kwargs: (
                    None if fault == "missing_employee" else {"status": "SUSPENDED"}
                ),
            )
        elif fault == "company":
            monkeypatch.setattr(
                "nex_eos.hr_approval_effects.SqlAlchemyEosOrganizationRepository.resolve_subject_company_context",
                lambda *args, **kwargs: {"company_id": str(uuid4())},
            )
        else:
            case["stage_count"] += 1
        with pytest.raises(EosHrEffectError) as failure:
            observer.apply_in_session(
                session, case=case, document=document, admitted={"decided_at": NOW}
            )
        assert failure.value.error_code == code
    assert len(effect_rows(approved)) == 1


def test_observer_ignores_nonterminal_case(approved):
    with approved.sessions() as session:
        document = dict(session.execute(select(EOS_EA_DOCUMENT_TABLE)).mappings().one())
        approved.finalizer._electronic_terminal_observer.apply_in_session(
            session, case={"state": "PENDING"}, document=document, admitted={}
        )
    assert len(effect_rows(approved)) == 1


def test_observer_ignores_legacy_handler(approved):
    session = SimpleNamespace(
        execute=lambda statement: SimpleNamespace(
            mappings=lambda: SimpleNamespace(one=lambda: {"handler_key": "legacy"})
        )
    )
    approved.finalizer._electronic_terminal_observer.apply_in_session(
        session,
        case={},
        document={"tenant_id": TENANT, "definition_id": str(uuid4())},
        admitted={},
    )
    assert len(effect_rows(approved)) == 1


@pytest.mark.parametrize(
    "fault,code,status",
    [
        ("lineage", "HR_EFFECT_SOURCE_CONFLICT", 409),
        ("malformed", "HR_EFFECT_SOURCE_INVALID", 409),
        ("database", "HR_EFFECT_SOURCE_UNAVAILABLE", 503),
    ],
)
def test_effect_source_does_not_return_unproven_or_unavailable_authority(
    approved, monkeypatch, fault, code, status
):
    message = event(effect_rows(approved)[0])
    if fault == "database":

        def unavailable():
            raise SQLAlchemyError("component outage")

        source = EosHrEffectSource(unavailable)
    else:
        native = approved.sessions

        @contextmanager
        def sessions():
            with native() as session:
                original = session.execute

                def execute(statement, *args, **kwargs):
                    result = original(statement, *args, **kwargs)
                    if "eos_business_operation" in str(statement):
                        row = dict(result.mappings().one())
                        if fault == "malformed":
                            row["result_json"] = {}
                        else:
                            row["payload_hash"] = "sha256:" + "0" * 64
                        return SimpleNamespace(
                            mappings=lambda: SimpleNamespace(one_or_none=lambda: row)
                        )
                    return result

                monkeypatch.setattr(session, "execute", execute)
                yield session

        source = EosHrEffectSource(sessions)
    with pytest.raises(EosHrEffectError) as failure:
        source.get(tenant_id=TENANT, effect_id=message.business_operation_id)
    assert (failure.value.error_code, failure.value.status_code) == (code, status)


@pytest.mark.parametrize("base,token", [("", "token"), ("http://hr.test", "")])
def test_transport_requires_endpoint_and_service_trust(base, token):
    with pytest.raises(ValueError):
        HttpHrApprovalEffectTransport(base_url=base, service_token=token)


@pytest.mark.parametrize(
    "mode",
    [
        "network",
        "nonjson",
        "array",
        "safe_code",
        "unsafe_code",
        "malformed_ack",
        "wrong_type",
        "event_hash",
        "effect_id",
        "effect_hash",
    ],
)
def test_hr_transport_never_accepts_unconfirmed_ack_or_leaks_remote_error(
    approved, mode
):
    message = event(effect_rows(approved)[0])

    def reply(request):
        if mode == "network":
            raise httpx.ReadTimeout("private upstream detail", request=request)
        if mode == "nonjson":
            return httpx.Response(503, text="private upstream detail")
        if mode == "array":
            return httpx.Response(503, json=[])
        if mode in {"safe_code", "unsafe_code"}:
            return httpx.Response(
                403,
                json={
                    "title": "HR_AUTHORITY_DENIED"
                    if mode == "safe_code"
                    else "private upstream detail"
                },
            )
        if mode == "malformed_ack":
            return httpx.Response(200, json={})
        ack = HrEffectAck(
            event_id=message.event_id,
            event_payload_hash=message.event_payload_hash,
            effect_id=message.business_operation_id,
            effect_semantic_hash=message.event_payload["effect_semantic_hash"],
            effect_receipt_id=uuid4(),
        ).model_dump(mode="json")
        if mode in {"event_hash", "effect_hash"}:
            ack[
                "event_payload_hash" if mode == "event_hash" else "effect_semantic_hash"
            ] = "sha256:" + "0" * 64
        elif mode == "effect_id":
            ack["effect_id"] = str(uuid4())
        return httpx.Response(200, json=ack)

    if mode == "wrong_type":
        message = replace(message, event_type="OTHER")
    transport = HttpHrApprovalEffectTransport(
        base_url="http://hr.test",
        service_token="component-token",
        transport=httpx.MockTransport(reply),
    )
    with pytest.raises(EosOutboxPublicationError) as failure:
        transport.publish(message)
    assert "private upstream detail" not in str(failure.value)
    assert failure.value.retryable is (
        mode not in {"wrong_type", "safe_code", "unsafe_code"}
    )
    if mode == "safe_code":
        assert failure.value.error_code == "HR_AUTHORITY_DENIED"


@pytest.mark.parametrize("fault", ["exception", "receipt", "malformed"])
def test_hr_outbox_retains_durable_retry_or_blocked_state(approved, monkeypatch, fault):
    class Transport:
        def publish(self, message):
            if message.event_type != HR_EFFECT_EVENT_TYPE:
                return EosOutboxPublishReceipt(
                    message.event_id, message.event_payload_hash, "component:ack"
                )
            if fault == "exception":
                raise OSError("ACK lost")
            return None

    if fault == "malformed":
        from nex_eos import outbox_publication

        native = outbox_publication._event_from_row

        def invalid_hr(row):
            if row["event_type"] == HR_EFFECT_EVENT_TYPE:
                raise EosOutboxPublicationError(
                    "EOS_OUTBOX_PUBLICATION_INVALID",
                    "malformed source",
                    retryable=False,
                )
            return native(row)

        monkeypatch.setattr(outbox_publication, "_event_from_row", invalid_hr)
    publisher = SqlAlchemyEosOutboxPublisher(
        approved.sessions, clock=lambda: NOW + timedelta(days=1)
    )
    for _ in range(2):
        publisher.publish_next(Transport(), tenant_id=TENANT)
    row = effect_rows(approved)[0]
    assert row["attempt_count"] == 1
    assert row["delivery_state"] == ("BLOCKED" if fault == "malformed" else "PENDING")
    assert row["last_error_code"] is not None
    assert publisher.publish_next(Transport(), tenant_id=TENANT) is None


def test_failure_record_rejects_changed_claim(approved):
    message = event(effect_rows(approved)[0])
    session = SimpleNamespace(scalar=lambda statement: [], execute=lambda statement: SimpleNamespace(rowcount=0))
    with pytest.raises(EosOutboxPublicationError) as failure:
        _record_failure(session, message, 1, NOW, "HR_FAILURE", True)
    assert failure.value.error_code == "EOS_OUTBOX_CLAIM_CONFLICT"


def test_hr_explicit_routing_never_uses_other_destinations(approved):
    message = event(effect_rows(approved)[0])
    seen = []

    class Hr:
        def publish(self, value):
            seen.append(value)
            return EosOutboxPublishReceipt(
                value.event_id, value.event_payload_hash, "hr:receipt"
            )

    result = RoutingEosOutboxTransport(
        ae_transport=object(), oa_transport=object(), hr_transport=Hr()
    ).publish(message)
    assert seen == [message] and result.receipt_ref == "hr:receipt"


@pytest.mark.parametrize(
    "helper,value",
    [
        ("_attempt_count", True),
        ("_event_type", "not\nprintable"),
        ("_project_version", 0),
        ("_project_state", "DRAFT"),
        ("_aware_datetime", None),
    ],
)
def test_outbox_metadata_rejects_invalid_contract_values(helper, value):
    with pytest.raises(EosOutboxPublicationError) as failure:
        getattr(outbox_publication, helper)(value)
    assert failure.value.error_code == "EOS_OUTBOX_PUBLICATION_INVALID"
    assert failure.value.retryable is False


def test_outbox_claim_conflict_rolls_back_and_closes_session(approved, monkeypatch):
    native = approved.sessions
    closed = []

    def session_factory():
        session = native()
        execute = session.execute
        close = session.close

        def raced(statement, *args, **kwargs):
            if getattr(statement, "is_update", False):
                return SimpleNamespace(rowcount=0)
            return execute(statement, *args, **kwargs)

        def closing():
            closed.append(True)
            close()

        monkeypatch.setattr(session, "execute", raced)
        monkeypatch.setattr(session, "close", closing)
        return session

    publisher = SqlAlchemyEosOutboxPublisher(
        session_factory, clock=lambda: NOW + timedelta(days=1)
    )
    transport = SimpleNamespace(
        publish=lambda value: EosOutboxPublishReceipt(
            value.event_id, value.event_payload_hash, "component:ack"
        )
    )
    with pytest.raises(EosOutboxPublicationError) as failure:
        publisher.publish_next(transport, tenant_id=TENANT)
    assert failure.value.error_code == "EOS_OUTBOX_CLAIM_CONFLICT"
    assert closed == [True]
    assert effect_rows(approved)[0]["attempt_count"] == 0


def test_project_sync_rejects_malformed_or_stale_ack_binding(approved):
    message = replace(
        event(effect_rows(approved)[0]),
        event_type=outbox_publication.PROJECT_LIFECYCLE_EVENT_TYPE,
    )
    session = SimpleNamespace(execute=lambda statement: SimpleNamespace(rowcount=0))
    with pytest.raises(EosOutboxPublicationError) as malformed:
        outbox_publication._record_project_agent_sync(session, message)
    assert malformed.value.error_code == "EOS_OUTBOX_PUBLICATION_INVALID"
    with pytest.raises(EosOutboxPublicationError) as conflict:
        outbox_publication._record_project_agent_sync(
            session,
            replace(
                message,
                event_payload={
                    "project_id": str(uuid4()),
                    "project_version": 2,
                    "current_state": "ACTIVE",
                },
            ),
        )
    assert conflict.value.error_code == "EOS_PROJECT_AGENT_SYNC_CONFLICT"
