"""Mandatory component probes, not installed authority or concurrency proofs."""

from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import httpx
import pytest
from nex_eos import hr_approval_effects as effects
from nex_eos import hr_leave_cancellation as kernel
from nex_eos import hr_leave_cancellation_entry as entry
from nex_eos.hr_leave_cancellation_basis import EosHrLeaveBasisError
from nex_runtime.hr_leave_basis_contracts import HrLeaveBasisResult
from nex_runtime.hr_leave_cancellation_contracts import (
    HrLeaveCancellationAuthority,
    HrLeaveCancellationRequest,
)
from nex_runtime.hr_leave_cancellation_entry_contracts import (
    HrCancellationEffectInspection,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from test_nex_hr_mybee_w80_ca00za9i3_cancellation import source_for
from test_nex_runtime_mybee_w80_ca00za9i1_cancellation_contracts import (
    HASH,
    NOW,
    authority_body,
    original_effect,
    policy,
    preview_body,
    reseal,
    uid,
)
from test_nex_runtime_mybee_w80_ca00za9i2a_leave_basis_contracts import facts_body


def _policy_record():
    return {
        "status": "ACTIVE",
        "version": 1,
        "policy_hash": HASH,
        "stages": [
            {
                "stage_order": 1,
                "line_type": "APPROVAL",
                "line_order": 1,
                "position_type": "TEAM_LEAD",
                "routing_mode": "ORGANIZATION_LADDER",
                "authority_role": None,
                "quorum_count": 1,
                "separation_policy": "REQUESTER_EXCLUDED",
            },
            {
                "stage_order": 2,
                "line_type": "CONSENT",
                "line_order": 1,
                "position_type": None,
                "routing_mode": "AUTHORITY_ROLE",
                "authority_role": "hr_approver",
                "quorum_count": 1,
                "separation_policy": "REQUESTER_EXCLUDED",
            },
        ],
    }


@pytest.fixture
def component(monkeypatch):
    w = SimpleNamespace()
    w.facts = HrLeaveBasisResult.model_validate(facts_body())
    w.request = HrLeaveCancellationRequest.model_validate(preview_body()["request"])
    w.approval, w.rules = _policy_record(), policy()
    w.definition = {
        "handler_key": kernel.CANCELLATION_HANDLER,
        "activation": {"state": "ACTIVE"},
        "definition_digest": HASH,
        "template_definition": {"handler_policy": w.rules.model_dump(mode="json")},
    }
    w.doc = {
        "tenant_id": w.facts.query.tenant_id,
        "owner_subject_id": w.facts.query.employee_ref,
        "company_id": str(w.facts.query.company_id),
        "document_id": str(uid(30)),
        "definition_id": str(uid(31)),
        "document_type_code": "HR.LEAVE.CANCEL",
        "state": "DRAFT",
        "current_revision_no": 1,
        "submitted_revision_no": 1,
        "submitted_content_hash": HASH,
        "approval_line_hash": HASH,
        "approval_case_id": str(uid(32)),
        "current_revision": {
            "definition_digest": HASH,
            "payload": w.request.model_dump(mode="json"),
        },
    }
    w.repository = Mock()
    w.repository.get_owner.side_effect = lambda **_: w.doc
    monkeypatch.setattr(
        kernel,
        "SqlAlchemyEosElectronicApprovalDocumentRepository",
        lambda _: w.repository,
    )
    monkeypatch.setattr(
        kernel,
        "SqlAlchemyEosElectronicApprovalCatalogRepository",
        lambda _: SimpleNamespace(get_definition=lambda **_: w.definition),
    )
    monkeypatch.setattr(
        kernel,
        "SqlAlchemyEosApprovalPolicyRepository",
        lambda _: SimpleNamespace(get_policy=lambda **_: w.approval),
    )
    monkeypatch.setattr(
        kernel,
        "SqlAlchemyEosOrganizationRepository",
        lambda _: SimpleNamespace(
            resolve_subject_company_context=lambda **_: {
                "company_id": w.doc["company_id"]
            }
        ),
    )
    w.sessions, w.session = MagicMock(), MagicMock()
    w.sessions.begin.return_value.__enter__.return_value = w.session
    w.sessions.return_value.__enter__.return_value = w.session
    w.basis = Mock()
    w.basis.resolve.side_effect = lambda **_: w.facts
    w.basis._authorize.return_value = HASH
    w.scoped = Mock()
    w.service = kernel.EosHrLeaveCancellationService(
        w.sessions, w.basis, None, w.scoped, clock=lambda: NOW
    )
    w.workflow = Mock()
    w.workflow.preview.return_value = {
        "preview_hash": HASH,
        "effective_at": NOW.isoformat(),
    }
    w.workflow.select_line.return_value = {
        "preview_hash": HASH,
        "approval_line_hash": HASH,
        "selected_approvers": [],
    }
    w.workflow.submit.side_effect = lambda **_: {**w.doc, "state": "SUBMITTED"}
    w.service._workflow = Mock(return_value=w.workflow)
    monkeypatch.setattr(
        kernel,
        "committed_quantities",
        lambda *_a, **_kw: {str(w.request.targets[0].original_effect_id): 0},
    )
    w.identity = {
        "tenant_id": w.doc["tenant_id"],
        "actor_subject_id": w.doc["owner_subject_id"],
        "document_id": w.doc["document_id"],
    }
    return w


def test_draft_and_revision_keep_typed_owner_inputs(component):
    w = component
    w.service.create_draft(
        **w.identity,
        revision_id=str(uid(70)),
        definition_id=w.doc["definition_id"],
        title="Review cancellation",
        request=w.request,
    )
    supplied = w.repository.prepare_leave_cancellation.call_args.args[0]
    assert supplied.company_id == w.doc["company_id"]
    assert supplied.payload == w.request.model_dump(mode="json")
    w.service.revise_draft(
        **w.identity,
        revision_id=str(uid(71)),
        title="Corrected cancellation",
        request=w.request,
        expected_version=2,
        expected_revision=1,
    )
    kwargs = w.repository.revise_draft.call_args.kwargs
    assert kwargs["expected_version"] == 2 and kwargs["expected_revision"] == 1
    assert kwargs["_cancellation"] is True
    assert w.basis.resolve.call_count == 2


@pytest.mark.parametrize("missing", [True, False])
def test_owner_kernel_never_resolves_another_document_kind(component, missing):
    w = component
    if missing:
        w.doc = None
    else:
        w.doc["document_type_code"] = "HR.LEAVE.REQUEST"
    with pytest.raises(EosHrLeaveBasisError) as caught:
        w.service._document(w.sessions, "tenant", "document", "owner")
    assert caught.value.status_code == 404
    w.workflow.submit.assert_not_called()


@pytest.mark.parametrize("mode", ["ready", "pending", "definition-changed"])
def test_preview_binds_current_definition_and_proven_original(component, mode):
    w = component
    if mode == "pending":
        w.facts = HrLeaveBasisResult.model_validate(facts_body(applied=False))
    if mode == "definition-changed":
        w.doc["current_revision"]["definition_digest"] = "sha256:" + "b" * 64
    if mode != "ready":
        with pytest.raises(EosHrLeaveBasisError) as caught:
            w.service.preview(**w.identity, selected_approvers=[])
        assert caught.value.error_code == (
            "ORIGINAL_EFFECT_PENDING"
            if mode == "pending"
            else "HR_CANCELLATION_DEFINITION_CHANGED"
        )
        w.workflow.select_line.assert_not_called()
    else:
        result = w.service.preview(**w.identity, selected_approvers=[])
        assert result["preview"].ready_to_submit
        assert result["approval_preview"]["preview_hash"] == HASH
        assert result["preview"].authorization.revision_hash == HASH


@pytest.mark.parametrize(
    "mode",
    [
        "ready",
        "blocked",
        "hash-changed",
        "exact-replay",
        "revision-changed",
        "content-changed",
        "nomination-changed",
    ],
)
def test_submit_and_replay_enforce_preview_revision_and_nominations(component, mode):
    w = component
    selected = [{"stage_order": 1, "subject_id": "team-reviewer"}]
    preview = SimpleNamespace(ready_to_submit=mode != "blocked", preview_hash=HASH)
    w.service._preview = Mock(return_value=(preview, w.workflow.preview.return_value))
    if mode not in {"ready", "blocked", "hash-changed"}:
        w.doc["state"] = "SUBMITTED"
    if mode == "revision-changed":
        w.doc["submitted_revision_no"] = 2
    if mode == "content-changed":
        w.doc["submitted_content_hash"] = "sha256:" + "b" * 64
    case = {
        "stage_nominations": selected
        if mode != "nomination-changed"
        else [{"stage_order": 1, "subject_id": "other"}]
    }
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(
            kernel,
            "SqlAlchemyEosScopedApprovalRepository",
            lambda _: SimpleNamespace(get_case=lambda **_: case),
        )
        arguments = dict(
            **w.identity,
            selected_approvers=selected,
            preview_hash=HASH if mode != "hash-changed" else "sha256:" + "b" * 64,
            expected_version=1,
            expected_revision=1,
            content_hash=HASH,
        )
        if mode in {"ready", "exact-replay"}:
            result = w.service.submit(**arguments)
            assert "approval_receipt" in result
            assert w.workflow.submit.call_count == (1 if mode == "ready" else 0)
            w.basis._authorize.assert_called_once_with(
                w.doc["tenant_id"], w.doc["owner_subject_id"]
            )
        else:
            with pytest.raises(EosHrLeaveBasisError):
                w.service.submit(**arguments)
            w.workflow.submit.assert_not_called()
            w.scoped.publish_document_case.assert_not_called()


@pytest.mark.parametrize(
    "mode",
    [
        "ready",
        "pending",
        "definition-changed",
        "policy-changed",
        "blocked",
        "decisions-missing",
    ],
)
def test_terminal_assembly_checks_every_blocking_basis_before_execution(
    component, mode
):
    w = component
    w.session.scalar.return_value = None
    decisions = authority_body()["decisions"]
    w.session.execute.return_value.mappings.return_value.all.return_value = (
        decisions if mode != "decisions-missing" else decisions[:1]
    )
    case = {
        "tenant_id": w.doc["tenant_id"],
        "case_id": w.doc["approval_case_id"],
        "approval_policy_hash": HASH,
        "approval_policy_version": 1,
    }
    if mode == "pending":
        w.facts = HrLeaveBasisResult.model_validate(facts_body(applied=False))
    if mode == "definition-changed":
        w.doc["current_revision"]["definition_digest"] = "sha256:" + "b" * 64
    if mode == "policy-changed":
        case["approval_policy_version"] = 2
    if mode == "blocked":
        w.service._facts_preview = Mock(
            return_value=SimpleNamespace(ready_to_submit=False)
        )
    coordinator = Mock()
    if mode == "ready":
        w.service.finalize_in_session(
            w.session,
            coordinator=coordinator,
            case=case,
            document=w.doc,
            admitted={"decided_at": NOW},
        )
        call = coordinator.execute_in_session.call_args
        operation, mutate = call.args[1:]
        result = HrLeaveCancellationAuthority.model_validate(
            mutate(w.session)["hr_effect_authority"]
        )
        assert result.effect_semantic_hash == operation.payload_hash
        assert len(result.decisions) == 2 and result.targets[0].quantity_minutes == 240
        assert result.reason_hash == semantic_sha256_hash_ref(
            {"reason": w.request.reason}
        )
    else:
        with pytest.raises(EosHrLeaveBasisError):
            w.service.finalize_in_session(
                w.session,
                coordinator=coordinator,
                case=case,
                document=w.doc,
                admitted={"decided_at": NOW},
            )
        coordinator.execute_in_session.assert_not_called()


@pytest.mark.parametrize("foreign_target", [False, True])
def test_committed_quantity_includes_only_selected_originals(foreign_target):
    request = HrLeaveCancellationRequest.model_validate(preview_body()["request"])
    session = MagicMock()
    session.get_bind.return_value.dialect.name = "postgresql"
    session.scalar.return_value = "read committed"
    body = authority_body(originals=[original_effect(index=1 if foreign_target else 0)])
    session.scalars.side_effect = [
        SimpleNamespace(all=lambda: [str(request.targets[0].original_effect_id)]),
        SimpleNamespace(all=lambda: [{"hr_effect_authority": body}]),
    ]
    result = kernel.committed_quantities(
        session, tenant=body["tenant_id"], request=request, lock=False
    )
    assert result[str(request.targets[0].original_effect_id)] == (
        0 if foreign_target else 240
    )


def test_unsupported_isolation_refuses_before_original_reads():
    session = MagicMock()
    session.get_bind.return_value.dialect.name = "postgresql"
    session.scalar.return_value = "repeatable read"
    with pytest.raises(EosHrLeaveBasisError) as caught:
        kernel.committed_quantities(session, tenant="tenant", request=None, lock=True)
    assert caught.value.status_code == 503
    session.scalars.assert_not_called()


@pytest.mark.parametrize(
    "mode", ["create", "revise", "preview", "submit", "approval-preview", "cancel"]
)
def test_public_owner_bridge_passes_only_typed_commands(component, mode):
    w = component
    product = Mock()
    owner = entry.EosHrCancellationEntry(
        w.sessions, None, product, None, clock=lambda: NOW
    )
    owner.current = Mock(return_value=(w.doc["company_id"], HASH))
    owner._document = Mock(return_value=(w.doc, HASH))
    owner._active = Mock()
    payload = {
        "revision_id": str(uid(71)),
        "title": "Owner correction",
        "payload": w.request.model_dump(mode="json"),
    }
    if mode == "create":
        payload.update(
            document_id=w.doc["document_id"], definition_id=w.doc["definition_id"]
        )
        owner.create(
            tenant_id=w.doc["tenant_id"],
            actor_subject_id=w.doc["owner_subject_id"],
            payload=payload,
        )
        assert product.create_draft.call_args.kwargs["request"] == w.request
        owner.current.assert_called_once_with(
            w.doc["tenant_id"], w.doc["owner_subject_id"], "hr:leave:cancel"
        )
    elif mode == "revise":
        payload.update(expected_version=2, expected_revision=1)
        owner.revise(**w.identity, payload=payload)
        assert product.revise_draft.call_args.kwargs["expected_version"] == 2
    elif mode == "approval-preview":
        owner.approval_preview(
            **w.identity, payload={"effective_at": "untrusted browser instant"}
        )
        assert (
            product._workflow.return_value.preview.call_args.kwargs["effective_at"]
            == NOW
        )
    elif mode == "cancel":
        repository = Mock()
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(
                entry,
                "SqlAlchemyEosElectronicApprovalDocumentRepository",
                lambda _: repository,
            )
            owner.cancel(**w.identity, payload={"expected_version": 2})
        assert repository.cancel_draft.call_args.kwargs["expected_version"] == 2
    else:
        payload = {"selected_approvers": [{"stage_order": 1, "subject_id": "reviewer"}]}
        if mode == "submit":
            payload.update(
                expected_version=2,
                expected_revision=1,
                content_hash=HASH,
                preview_hash=HASH,
            )
        getattr(owner, mode)(**w.identity, payload=payload)
        downstream = getattr(product, mode).call_args.kwargs
        assert downstream["selected_approvers"] == payload["selected_approvers"]


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"expected_version": True},
        {"expected_version": 0},
        {"expected_version": 1, "authority_hash": HASH},
    ],
)
def test_draft_cancel_rejects_untyped_or_authority_shaped_versions(payload):
    owner = entry.EosHrCancellationEntry(None, None, None, None)
    owner._document = Mock()
    with pytest.raises(ValueError):
        owner.cancel(
            tenant_id="tenant",
            actor_subject_id="actor",
            document_id=uid(30),
            payload=payload,
        )
    owner._document.assert_not_called()


@pytest.mark.parametrize("count", [0, 50, 51])
@pytest.mark.parametrize("cursor", [None, uid(99)])
def test_original_selector_pagination_keeps_owner_company_and_cursor(
    monkeypatch, count, cursor
):
    sessions, session = MagicMock(), MagicMock()
    sessions.return_value.__enter__.return_value = session
    values = [str(uid(n + 100)) for n in range(count)]
    session.scalars.return_value.all.return_value = values
    repository = Mock()
    repository.get_owner.side_effect = lambda **kw: {
        "current_revision": {"title": kw["document_id"]}
    }
    monkeypatch.setattr(
        entry, "SqlAlchemyEosElectronicApprovalDocumentRepository", lambda _: repository
    )
    owner = entry.EosHrCancellationEntry(sessions, None, None, None)
    owner.current = Mock(return_value=(str(uid(2)), HASH))
    result = owner.list_originals(
        tenant_id="scope", actor_subject_id="employee", cursor=cursor
    )
    assert len(result["items"]) == min(count, 50)
    assert result["next_cursor"] == (values[49] if count == 51 else None)
    parameters = session.scalars.call_args.args[0].compile().params
    assert "scope" in parameters.values() and "employee" in parameters.values()
    assert str(uid(2)) in parameters.values()
    assert (str(uid(99)) in parameters.values()) == (cursor is not None)


@pytest.mark.parametrize("mode", ["rejected", "missing-handler", "approved"])
def test_effect_observer_requires_explicit_cancellation_handler(mode):
    session = MagicMock()
    session.execute.return_value.mappings.return_value.one.return_value = {
        "handler_key": kernel.CANCELLATION_HANDLER
    }
    handler, coordinator = Mock(), Mock()
    observer = effects.EosHrApprovalEffectObserver(
        coordinator, cancellation=None if mode == "missing-handler" else handler
    )
    case = {"state": "REJECTED" if mode == "rejected" else "APPROVED"}
    document = {"tenant_id": "scope", "definition_id": str(uid(31))}
    if mode == "missing-handler":
        with pytest.raises(effects.EosHrEffectError) as caught:
            observer.apply_in_session(
                session, case=case, document=document, admitted={}
            )
        assert caught.value.status_code == 503
    else:
        observer.apply_in_session(session, case=case, document=document, admitted={})
        assert handler.finalize_in_session.call_count == (
            1 if mode == "approved" else 0
        )
    coordinator.execute_in_session.assert_not_called()


def test_default_workflow_reuses_scoped_approval_composition(component):
    w = component
    workflow = kernel.EosHrLeaveCancellationService._workflow(w.service, w.sessions)
    assert workflow._documents is w.repository
    assert workflow._scoped_approvals is w.scoped


@pytest.mark.parametrize("retroactive", [False, True])
def test_preview_cannot_overcancel_or_evade_retroactive_policy(component, retroactive):
    w = component
    quantities = {
        str(w.request.targets[0].original_effect_id): 241 if not retroactive else 0
    }
    clock = NOW + timedelta(days=11) if retroactive else NOW
    body = facts_body()
    body.update(checked_at=clock, expires_at=clock + timedelta(seconds=60))
    from test_nex_runtime_mybee_w80_ca00za9i2a_leave_basis_contracts import seal

    facts = HrLeaveBasisResult.model_validate(seal(body))
    w.service._clock = lambda: clock
    arguments = (
        w.sessions,
        w.doc,
        facts,
        w.request,
        w.rules,
        w.approval,
        HASH,
        quantities,
    )
    if retroactive:
        result = w.service._facts_preview(*arguments)
        assert not result.ready_to_submit
        assert result.blocking_codes == ("RETROACTIVE_DISABLED",)
    else:
        with pytest.raises(EosHrLeaveBasisError) as caught:
            w.service._facts_preview(*arguments)
        assert caught.value.error_code == "HR_CANCELLATION_QUANTITY_EXCEEDED"


@pytest.mark.parametrize("string_dates", [False, True])
def test_active_definition_requires_current_reviewed_interval(
    monkeypatch, string_dates
):
    begin, end = NOW - timedelta(seconds=1), NOW + timedelta(seconds=1)
    definition = {
        "document_type_code": "HR.LEAVE.CANCEL",
        "renderer_compatibility_version": 2,
        "activation": {
            "state": "ACTIVE",
            "effective_from": begin.isoformat() if string_dates else begin,
            "effective_until": end.isoformat() if string_dates else end,
        },
    }
    repository = Mock()
    repository.get_definition.return_value = definition
    monkeypatch.setattr(
        entry, "SqlAlchemyEosElectronicApprovalCatalogRepository", lambda _: repository
    )
    entry.EosHrCancellationEntry(None, None, None, None, clock=lambda: NOW)._active(
        "tenant", uid(31)
    )
    assert repository.get_definition.call_args.kwargs == {
        "tenant_id": "tenant",
        "definition_id": str(uid(31)),
    }


def test_current_authority_returns_only_owner_company_and_normalized_revision(
    monkeypatch,
):
    auth = Mock()
    auth.effective_authorization.return_value = {
        "tenant_id": "tenant",
        "subject_id": "employee",
        "active": True,
        "scopes": ["hr:leave:cancel"],
        "revision_hash": HASH,
    }
    monkeypatch.setattr(
        entry,
        "SqlAlchemyEosEmployeeDirectoryRepository",
        lambda _: SimpleNamespace(get_profile=lambda **_: {"status": "ACTIVE"}),
    )
    context = Mock(return_value={"company_id": str(uid(2))})
    monkeypatch.setattr(
        entry,
        "SqlAlchemyEosOrganizationRepository",
        lambda _: SimpleNamespace(resolve_subject_company_context=context),
    )
    owner = entry.EosHrCancellationEntry(None, auth, None, None, clock=lambda: NOW)
    assert owner.current("tenant", "employee", "hr:leave:cancel") == (str(uid(2)), HASH)
    assert context.call_args.kwargs["effective_at"] == NOW


@pytest.mark.parametrize("mode", ["fresh", "other-delivery", "expired"])
def test_inspection_requires_exact_delivery_and_fresh_typed_observation(mode):
    source = source_for()
    delivery = source.delivery if mode != "other-delivery" else source_for().delivery
    checked = NOW - timedelta(seconds=120) if mode == "expired" else NOW
    body = {
        "schema_version": "hr.leave-cancellation-effect-inspection.v1",
        "delivery": delivery.model_dump(mode="json"),
        "application_state": "PENDING",
        "effect_receipt_id": None,
        "original_application_state": "APPLIED",
        "months": facts_body()["months"],
        "retry_ready": True,
        "checked_at": checked,
        "expires_at": checked + timedelta(seconds=60),
    }
    provisional = HrCancellationEffectInspection.model_construct(**body)
    wire = provisional.model_dump(mode="json", exclude={"source_hash"}, warnings=False)
    body["source_hash"] = semantic_sha256_hash_ref(
        {"domain": provisional.schema_version, "inspection": wire}
    )
    inspection = HrCancellationEffectInspection.model_validate(body)
    client = entry.HttpHrCancellationInspectionClient(
        "https://hr.unit",
        "unit-token",
        transport=httpx.MockTransport(
            lambda _: httpx.Response(200, json=inspection.model_dump(mode="json"))
        ),
        clock=lambda: NOW,
    )
    if mode == "fresh":
        assert client.resolve(source.delivery) == inspection
    else:
        with pytest.raises(EosHrLeaveBasisError) as caught:
            client.resolve(source.delivery)
        assert caught.value.error_code == "HR_CANCELLATION_INSPECTION_INVALID"


@pytest.mark.parametrize("mode", ["applied", "pending", "untyped", "overcommitted"])
def test_original_review_uses_committed_quantity_and_actual_delivery_projection(
    monkeypatch, mode
):
    original = original_effect()
    doc = {
        "document_id": str(original.document_id),
        "document_type_code": "HR.LEAVE.REQUEST",
        "state": "APPROVED",
        "company_id": str(original.company_id),
        "definition_id": str(original.definition_id),
        "submitted_revision_no": 1,
        "submitted_content_hash": HASH,
        "current_revision": {
            "title": "Reviewed original",
            "payload": {
                "leave_dates": {
                    "start": original.effect.effective_date.isoformat(),
                    "end": original.effect.effective_date.isoformat(),
                },
                "leave_class": "ANNUAL_LEAVE",
                "quantity_minutes": 480,
            },
        },
    }
    monkeypatch.setattr(
        entry,
        "SqlAlchemyEosElectronicApprovalDocumentRepository",
        lambda _: SimpleNamespace(get_owner=lambda **_: doc),
    )
    monkeypatch.setattr(
        entry,
        "SqlAlchemyEosElectronicApprovalCatalogRepository",
        lambda _: SimpleNamespace(
            get_definition=lambda **_: {
                "handler_key": "untyped"
                if mode == "untyped"
                else effects.HR_EFFECT_HANDLER,
                "document_type_code": "HR.LEAVE.REQUEST",
            }
        ),
    )
    monkeypatch.setattr(
        entry,
        "EosHrEffectSource",
        lambda _: SimpleNamespace(get=lambda **_: SimpleNamespace(authority=original)),
    )
    monkeypatch.setattr(
        entry,
        "committed_quantities",
        lambda *_a, **_kw: {
            str(original.effect_id): 481 if mode == "overcommitted" else 120
        },
    )
    sessions = MagicMock()
    owner = entry.EosHrCancellationEntry(sessions, None, None, None)
    owner.current = Mock(return_value=(str(original.company_id), HASH))
    owner._outbox = Mock(
        return_value={"delivery_state": "PUBLISHED" if mode == "applied" else "PENDING"}
    )
    arguments = {
        "tenant_id": original.tenant_id,
        "actor_subject_id": original.employee_ref,
        "document_id": original.document_id,
    }
    if mode in {"untyped", "overcommitted"}:
        with pytest.raises(ValueError):
            owner.original(**arguments)
        if mode == "untyped":
            owner._outbox.assert_not_called()
    else:
        result = owner.original(**arguments)
        assert result.days[0].remaining_minutes == 360
        assert result.days[0].application_state == (
            "APPLIED" if mode == "applied" else "PENDING"
        )


@pytest.mark.parametrize("prior_history", [False, True])
def test_retry_receipt_chain_and_exact_replay_do_not_redrive_twice(
    monkeypatch, prior_history
):
    source = source_for(identity=uid(30))
    sessions, session = MagicMock(), MagicMock()
    sessions.begin.return_value.__enter__.return_value = session
    session.execute.return_value.rowcount = 1
    owner = entry.EosHrCancellationEntry(
        sessions,
        None,
        None,
        SimpleNamespace(
            resolve=Mock(
                return_value=SimpleNamespace(retry_ready=True, source_hash=HASH)
            )
        ),
        clock=lambda: NOW,
    )
    owner._document = Mock(
        return_value=(
            {
                "state": "APPROVED",
                "document_id": str(uid(30)),
                "company_id": str(uid(2)),
                "submitted_revision_no": 1,
            },
            HASH,
        )
    )
    history = (
        [{"request_id": str(uid(80)), "receipt": {"recovery_hash": HASH}}]
        if prior_history
        else []
    )
    row = {
        "outbox_id": str(uid(81)),
        "recovery_history": history,
        "delivery_state": "BLOCKED",
        "attempt_count": 5,
        "last_error_code": "EOS_OUTBOX_ACK_UNCONFIRMED",
        "blocked_at": NOW if prior_history else None,
    }
    owner._outbox = Mock(return_value=row)
    monkeypatch.setattr(
        entry,
        "EosHrCancellationSource",
        lambda _: SimpleNamespace(get=lambda **_: source),
    )
    payload = {
        "request_id": str(uid(82)),
        "event_id": str(source.delivery.event_id),
        "event_payload_hash": source.delivery.event_payload_hash,
        "expected_attempt_count": 5,
        "reason": "Owner delivery rechecked",
    }
    kwargs = {
        "tenant_id": source.authority.tenant_id,
        "actor_subject_id": "operator",
        "document_id": uid(30),
        "payload": payload,
    }
    first = owner.retry(**kwargs)
    update_parameters = session.execute.call_args.args[0].compile().params
    record = update_parameters["recovery_history"][-1]
    assert record["previous_recovery_hash"] == (HASH if prior_history else None)
    assert first.event_id == source.delivery.event_id and not first.replayed
    assert "Owner delivery rechecked" not in str(record)
    row["recovery_history"], row["delivery_state"] = [*history, record], "PENDING"
    session.execute.reset_mock()
    replay = owner.retry(**kwargs)
    assert replay.replayed and replay.recovery_hash == first.recovery_hash
    session.execute.assert_not_called()
    with pytest.raises(EosHrLeaveBasisError):
        owner.retry(**{**kwargs, "payload": {**payload, "reason": "Changed command"}})
    session.execute.assert_not_called()


def _read_result(value):
    result = MagicMock()
    result.mappings.return_value.one_or_none.return_value = value
    result.mappings.return_value.one.return_value = value
    result.mappings.return_value.all.return_value = value
    return result


@pytest.mark.parametrize(
    "mode",
    [
        "exact",
        "missing-policy",
        "missing-decision",
        "case-policy",
        "reason",
        "targets",
        "original-document",
        "definition-policy",
        "malformed",
    ],
)
def test_cancellation_source_checks_stored_decisions_request_and_policy(
    monkeypatch, mode
):
    import nex_eos.approval_policies as policies

    request = HrLeaveCancellationRequest.model_validate(preview_body()["request"])
    body = authority_body()
    body["reason_hash"] = semantic_sha256_hash_ref({"reason": request.reason})
    source = source_for(reseal(body), identity=uid(30))
    authority = source.authority
    row = {
        **source.delivery.model_dump(mode="json"),
        "result_json": {"hr_effect_authority": authority.model_dump(mode="json")},
        "payload_hash": authority.effect_semantic_hash,
        "operation": "HR.LEAVE.CANCEL",
    }
    case = {
        "state": "APPROVED",
        "approval_policy_id": str(authority.policy.approval_policy_id),
        "approval_policy_version": authority.approval_policy_version,
        "approval_policy_hash": authority.approval_policy_hash,
        "stage_count": len(authority.decisions),
    }
    document = {
        "state": "APPROVED",
        "submitted_content_hash": authority.document_content_hash,
        "approval_case_id": str(authority.case_id),
        "submitted_revision_no": authority.document_revision,
        "approval_line_hash": authority.approval_line_hash,
        "owner_subject_id": authority.employee_ref,
        "company_id": str(authority.company_id),
        "definition_id": str(authority.definition_id),
    }
    decisions = [decision.model_dump(mode="json") for decision in authority.decisions]
    revision = {
        "definition_digest": authority.definition_digest,
        "payload": request.model_dump(mode="json"),
    }
    rules = authority.policy.model_dump(mode="json")
    approval = _policy_record()
    if mode == "missing-policy":
        approval = None
    elif mode == "missing-decision":
        decisions.pop()
    elif mode == "case-policy":
        case["approval_policy_hash"] = "sha256:" + "b" * 64
    elif mode == "reason":
        revision["payload"]["reason"] = "Different reviewed request"
    elif mode == "targets":
        revision["payload"]["targets"][0]["quantity_minutes"] += 1
    elif mode == "original-document":
        revision["payload"]["original_document_id"] = str(uid(999))
    elif mode == "definition-policy":
        rules["allow_retroactive"] = not rules["allow_retroactive"]
    elif mode == "malformed":
        row["result_json"]["hr_effect_authority"] = {}
    definition = {"template_definition": {"handler_policy": rules}}
    sessions, session = MagicMock(), MagicMock()
    sessions.return_value.__enter__.return_value = session
    session.execute.side_effect = [
        _read_result(value)
        for value in (row, case, document, decisions, revision, definition)
    ]
    monkeypatch.setattr(
        policies,
        "SqlAlchemyEosApprovalPolicyRepository",
        lambda _: SimpleNamespace(get_policy=lambda **_: approval),
    )
    reader = effects.EosHrCancellationSource(sessions)
    if mode == "exact":
        assert (
            reader.get(tenant_id=authority.tenant_id, effect_id=authority.effect_id)
            == source
        )
    else:
        with pytest.raises(effects.EosHrEffectError) as caught:
            reader.get(tenant_id=authority.tenant_id, effect_id=authority.effect_id)
        assert caught.value.error_code == (
            "HR_EFFECT_SOURCE_INVALID"
            if mode == "malformed"
            else "HR_EFFECT_SOURCE_CONFLICT"
        )
    assert all(call.args[0].is_select for call in session.execute.call_args_list)


@pytest.mark.parametrize("cancellation", [False, True])
def test_effect_dispatch_does_not_fallback_after_cancellation_denial(
    monkeypatch, cancellation
):
    sessions, session = MagicMock(), MagicMock()
    sessions.return_value.__enter__.return_value = session
    session.scalar.return_value = (
        "HR.LEAVE.CANCEL" if cancellation else "HR.LEAVE.REQUEST"
    )
    original = Mock(
        side_effect=effects.EosHrEffectError("HR_EFFECT_NOT_FOUND", "missing", 404)
    )
    cancel = Mock(
        side_effect=effects.EosHrEffectError("HR_EFFECT_SOURCE_CONFLICT", "invalid")
    )
    monkeypatch.setattr(effects.EosHrEffectSource, "get", original)
    monkeypatch.setattr(
        effects, "EosHrCancellationSource", lambda _: SimpleNamespace(get=cancel)
    )
    with pytest.raises(effects.EosHrEffectError) as caught:
        effects.EosHrApprovalEffectSource(sessions).get(
            tenant_id="tenant", effect_id=uid(30)
        )
    assert caught.value.error_code == (
        "HR_EFFECT_SOURCE_CONFLICT" if cancellation else "HR_EFFECT_NOT_FOUND"
    )
    assert cancel.call_count == int(cancellation)
    assert original.call_count == int(not cancellation)


@pytest.mark.parametrize("operator", [False, True])
def test_document_projection_requires_the_correct_current_action(operator):
    sessions, session = MagicMock(), MagicMock()
    sessions.return_value.__enter__.return_value = session
    document = {
        "document_type_code": "HR.LEAVE.CANCEL",
        "company_id": str(uid(2)),
        "owner_subject_id": "employee",
    }
    session.execute.return_value.mappings.return_value.one_or_none.return_value = (
        document
    )
    owner = entry.EosHrCancellationEntry(sessions, None, None, None)
    owner.current = Mock(return_value=(str(uid(2)), HASH))
    subject = "operator" if operator else "employee"
    assert owner._document("scope", subject, uid(30), operator=operator) == (
        document,
        HASH,
    )
    owner.current.assert_called_once_with(
        "scope",
        subject,
        entry.CANCELLATION_RETRY_SCOPE if operator else entry.CANCELLATION_SCOPE,
    )
    assert session.execute.call_args.args[0].is_select


@pytest.mark.parametrize(
    "mode", ["applied", "recoverable", "budget-exhausted", "closed-month"]
)
def test_status_does_not_confuse_approval_delivery_and_restoration(monkeypatch, mode):
    source = source_for(identity=uid(30))
    inspection = SimpleNamespace(
        application_state="APPLIED" if mode == "applied" else "PENDING",
        retry_ready=mode != "closed-month",
        months=[SimpleNamespace(state="CLOSED" if mode == "closed-month" else "OPEN")],
    )
    owner = entry.EosHrCancellationEntry(
        MagicMock(), None, None, SimpleNamespace(resolve=lambda _: inspection)
    )
    document = {
        "document_id": str(uid(30)),
        "company_id": str(uid(2)),
        "current_revision_no": 1,
        "submitted_revision_no": 1,
        "state": "APPROVED",
    }
    owner._document = Mock(return_value=(document, HASH))
    row = {
        "delivery_state": "PUBLISHED" if mode == "applied" else "BLOCKED",
        "event_id": source.delivery.event_id,
        "event_payload_hash": source.delivery.event_payload_hash,
        "attempt_count": 5,
        "last_error_code": "EOS_OUTBOX_ACK_UNCONFIRMED",
        "recovery_history": [{}] * 32 if mode == "budget-exhausted" else [],
    }
    owner._outbox = Mock(return_value=row)
    monkeypatch.setattr(
        entry,
        "EosHrCancellationSource",
        lambda _: SimpleNamespace(get=lambda **_: source),
    )
    result = owner.status(
        tenant_id=source.authority.tenant_id,
        actor_subject_id="operator",
        document_id=uid(30),
        operator=True,
    )
    assert result.effect_state == ("APPLIED" if mode == "applied" else "BLOCKED")
    assert result.can_retry == (mode == "recoverable")
    assert result.reopen_required == (mode == "closed-month")


@pytest.mark.parametrize("locked", [False, True])
def test_outbox_read_retains_exact_row_and_requested_lock(locked):
    session = MagicMock()
    row = {"outbox_id": str(uid(81)), "delivery_state": "BLOCKED"}
    session.execute.return_value.mappings.return_value.one_or_none.return_value = row
    assert (
        entry.EosHrCancellationEntry._outbox(
            session, "scope", str(uid(30)), lock=locked
        )
        is row
    )
    statement = session.execute.call_args.args[0]
    assert ("FOR UPDATE" in str(statement)) == locked
    assert "scope" in statement.compile().params.values()


@pytest.mark.parametrize(
    "state,expected",
    [
        ("DRAFT", "NOT_REQUESTED"),
        ("CANCELLED", "NOT_REQUESTED"),
        ("SUBMITTED", "AWAITING_APPROVAL"),
        ("REJECTED", "REJECTED"),
    ],
)
def test_nonterminal_and_rejected_status_never_reads_or_claims_hr_restoration(
    state, expected
):
    inspection = Mock()
    owner = entry.EosHrCancellationEntry(None, None, None, inspection)
    owner._document = Mock(
        return_value=(
            {
                "document_id": str(uid(30)),
                "company_id": str(uid(2)),
                "current_revision_no": 1,
                "state": state,
            },
            HASH,
        )
    )
    result = owner.status(
        tenant_id="scope", actor_subject_id="employee", document_id=uid(30)
    )
    assert result.effect_state == expected and not result.can_retry
    inspection.resolve.assert_not_called()
