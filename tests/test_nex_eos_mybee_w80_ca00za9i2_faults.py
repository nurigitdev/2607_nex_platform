"""Dependency-fault unit probes only; these never issue product authority."""

from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from nex_eos import hr_leave_cancellation as module
from nex_eos.hr_leave_cancellation_basis import EosHrLeaveBasisError
from nex_runtime.hr_leave_cancellation_contracts import HrLeaveCancellationRequest
from test_nex_runtime_mybee_w80_ca00za9i1_cancellation_contracts import (
    HASH,
    NOW,
    authority_body,
    original_effect,
    policy,
    preview_body,
)


@pytest.mark.parametrize(
    "mode",
    [
        "missing",
        "handler",
        "no-policy",
        "inactive",
        "no-approval",
        "no-consent",
        "self-allowed",
        "retired",
    ],
)
def test_reject_invalid_definition_or_independent_policy(monkeypatch, mode):
    definition = {
        "handler_key": module.CANCELLATION_HANDLER,
        "activation": {"state": "ADMITTED_INACTIVE"},
        "template_definition": {"handler_policy": policy().model_dump(mode="json")},
    }
    stages = [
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
    ]
    approval = {"status": "ACTIVE", "stages": stages}
    if mode == "missing":
        definition = None
    elif mode == "handler":
        definition["handler_key"] = "unknown.handler"
    elif mode == "no-policy":
        approval = None
    elif mode == "inactive":
        approval["status"] = "INACTIVE"
    elif mode == "no-approval":
        stages.pop(0)
        stages[0]["stage_order"] = 1
    elif mode == "no-consent":
        stages.pop()
    elif mode == "self-allowed":
        stages[0]["separation_policy"] = "ALLOW_REQUESTER"
    else:
        definition["activation"]["state"] = "RETIRED"
    monkeypatch.setattr(
        module,
        "SqlAlchemyEosElectronicApprovalCatalogRepository",
        lambda _: SimpleNamespace(get_definition=lambda **_: definition),
    )
    monkeypatch.setattr(
        module,
        "SqlAlchemyEosApprovalPolicyRepository",
        lambda _: SimpleNamespace(get_policy=lambda **_: approval),
    )
    with pytest.raises(EosHrLeaveBasisError):
        module.require_cancellation_definition(None, "scope", "definition")


@pytest.mark.parametrize("mode", ["missing-original", "lookup-limit", "foreign-source"])
def test_quota_query_fails_closed_on_missing_excessive_or_foreign_facts(
    monkeypatch, mode
):
    request = HrLeaveCancellationRequest.model_validate(preview_body()["request"])
    session = Mock()
    source = authority_body(originals=[original_effect(tenant="foreign")])
    # A malformed/fabricated row is rejected, never accepted as quota authority.
    session.scalars.side_effect = [
        SimpleNamespace(
            all=lambda: (
                []
                if mode == "missing-original"
                else [str(request.targets[0].original_effect_id)]
            )
        ),
        SimpleNamespace(all=lambda: [{"hr_effect_authority": source}]),
    ]
    if mode == "lookup-limit":
        monkeypatch.setattr(module, "MAX_CANCELLATIONS_PER_ORIGINAL_DOCUMENT", 0)
    with pytest.raises(ValueError):
        module.committed_quantities(
            session, tenant="contract-tenant", request=request, lock=True
        )


@pytest.mark.parametrize("mode", ["expired", "company-changed", "expires-during-oa"])
def test_facts_cannot_survive_expiry_or_current_company_change(monkeypatch, mode):
    now = SimpleNamespace(value=NOW)
    facts = SimpleNamespace(
        checked_at=NOW - timedelta(seconds=1),
        expires_at=NOW + timedelta(seconds=30),
        query=SimpleNamespace(company_id="company"),
    )
    if mode == "expired":
        facts.expires_at = NOW
    context = {"company_id": "other" if mode == "company-changed" else "company"}
    monkeypatch.setattr(
        module,
        "SqlAlchemyEosOrganizationRepository",
        lambda _: SimpleNamespace(resolve_subject_company_context=lambda **_: context),
    )

    def authorization(*_):
        now.value += timedelta(seconds=31)
        return HASH

    service = module.EosHrLeaveCancellationService(
        None,
        SimpleNamespace(_authorize=authorization),
        None,
        None,
        clock=lambda: now.value,
    )
    with pytest.raises(EosHrLeaveBasisError):
        service._facts_preview(
            None,
            {
                "tenant_id": "tenant",
                "owner_subject_id": "actor",
                "company_id": "company",
            },
            facts,
            None,
            None,
            None,
            None,
            None,
        )


@pytest.mark.parametrize("changed", [False, True])
def test_existing_terminal_child_replay_never_executes_again(changed):
    body = authority_body()
    session = Mock()
    session.scalar.return_value = {"hr_effect_authority": body}
    service = module.EosHrLeaveCancellationService(None, None, None, None)
    document = {
        "document_id": body["document_id"],
        "submitted_revision_no": body["document_revision"],
        "submitted_content_hash": HASH if not changed else "sha256:" + "0" * 64,
    }
    case = {"tenant_id": body["tenant_id"], "case_id": body["case_id"]}
    coordinator = Mock()
    if changed:
        with pytest.raises(EosHrLeaveBasisError):
            service.finalize_in_session(
                session,
                coordinator=coordinator,
                case=case,
                document=document,
                admitted=None,
            )
    else:
        service.finalize_in_session(
            session,
            coordinator=coordinator,
            case=case,
            document=document,
            admitted=None,
        )
    coordinator.execute_in_session.assert_not_called()


def test_closed_month_projection_is_blocked_and_cannot_create_authority(monkeypatch):
    from nex_runtime.hr_leave_basis_contracts import HrLeaveBasisResult
    from test_nex_runtime_mybee_w80_ca00za9i2a_leave_basis_contracts import (
        facts_body,
        seal,
    )

    body = facts_body()
    body["months"][0].update(
        state="CLOSED",
        close_id="00000000-0000-0000-0000-000000000001",
        revision=1,
        semantic_hash=HASH,
    )
    facts = HrLeaveBasisResult.model_validate(seal(body))
    request = HrLeaveCancellationRequest.model_validate(preview_body()["request"])
    company = str(facts.query.company_id)
    monkeypatch.setattr(
        module,
        "SqlAlchemyEosOrganizationRepository",
        lambda _: SimpleNamespace(
            resolve_subject_company_context=lambda **_: {
                "company_id": company,
                "authority_hash": HASH,
            }
        ),
    )
    service = module.EosHrLeaveCancellationService(
        None, SimpleNamespace(_authorize=lambda *_: HASH), None, None, clock=lambda: NOW
    )
    result = service._facts_preview(
        None,
        {
            "tenant_id": facts.query.tenant_id,
            "owner_subject_id": facts.query.employee_ref,
            "company_id": company,
        },
        facts,
        request,
        policy(),
        {"version": 1, "policy_hash": HASH},
        HASH,
        {str(request.targets[0].original_effect_id): 0},
    )
    assert not result.ready_to_submit and result.blocking_codes == ("PERIOD_CLOSED",)


@pytest.mark.parametrize("raw", [None, [], "untyped", {"schema_version": "unknown"}])
def test_event_dispatch_rejects_untyped_or_unknown_authority(raw):
    from nex_eos.business_transactions import (
        EosBusinessOperationRequest,
        _event_payload,
    )
    from nex_runtime.hr_effect_contracts import HR_EFFECT_EVENT_TYPE

    with pytest.raises(ValueError):
        _event_payload(
            EosBusinessOperationRequest(
                tenant_id="tenant",
                business_operation_id="00000000-0000-0000-0000-000000000001",
                idempotency_key="unit-negative",
                operation="HR.LEAVE.CANCEL",
                payload_hash=HASH,
                event_type=HR_EFFECT_EVENT_TYPE,
            ),
            {"hr_effect_authority": raw},
        )
