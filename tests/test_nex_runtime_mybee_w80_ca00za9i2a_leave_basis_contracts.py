"""Serialization vectors only; these samples are not owner-issued authority."""

from copy import deepcopy
from datetime import timedelta
from uuid import NAMESPACE_URL, uuid5

import pytest
from nex_runtime.hr_leave_basis_contracts import (
    HrLeaveBasisEvent,
    HrLeaveBasisQuery,
    HrLeaveBasisResult,
    leave_basis_source_hash,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from pydantic import ValidationError
from test_nex_runtime_mybee_w80_ca00za9i1_cancellation_contracts import (
    HASH,
    NOW,
    original_effect,
    uid,
)


def query_for(*originals):
    originals = originals or (original_effect(),)
    first = originals[0]
    return HrLeaveBasisQuery(
        tenant_id=first.tenant_id,
        company_id=first.company_id,
        employee_ref=first.employee_ref,
        original_document_id=first.document_id,
        original_document_revision=first.document_revision,
        original_document_content_hash=first.document_content_hash,
        leave_class=first.effect.leave_class,
        business_timezone="Asia/Seoul",
        targets=[
            {
                "effect_id": item.effect_id,
                "effect_semantic_hash": item.effect_semantic_hash,
            }
            for item in originals
        ],
    )


def ledger_event(original, kind):
    day = (
        original.effect.reserve_from
        if kind == "RESERVE"
        else original.effect.effective_date
    )
    quantity = original.effect.quantity_minutes
    if kind == "CREDIT":
        day, quantity = NOW.date().replace(month=1, day=1), 2880
    body = {
        "tenant_id": original.tenant_id,
        "company_id": str(original.company_id),
        "employee_ref": original.employee_ref,
        "leave_class": original.effect.leave_class,
        "event_kind": kind,
        "quantity_minutes": quantity,
        "effective_date": day.isoformat(),
        "prior_event_ref": None,
    }
    return {
        "leave_event_id": str(uuid5(original.effect_id, kind)),
        "event_kind": kind,
        "quantity_minutes": quantity,
        "effective_date": day.isoformat(),
        "semantic_hash": semantic_sha256_hash_ref(
            {"domain": "nex.hr.leave-balance-event.v1", **body}
        ),
    }


def facts_body(*, applied=True):
    original = original_effect()
    query = query_for(original)
    target = {
        "selector": query.targets[0].model_dump(mode="json"),
        "application_state": "PENDING",
        "original": None,
        "effect_receipt_id": None,
        "materialized_at": None,
        "reserve": None,
        "use": None,
    }
    if applied:
        target.update(
            application_state="APPLIED",
            original=original.model_dump(mode="json"),
            effect_receipt_id=str(
                uuid5(
                    NAMESPACE_URL,
                    f"nex:hr:effect-receipt:{original.tenant_id}:{original.effect_id}",
                )
            ),
            materialized_at=(NOW - timedelta(days=8))
            .isoformat()
            .replace("+00:00", "Z"),
            reserve=ledger_event(original, "RESERVE"),
            use=ledger_event(original, "USE"),
        )
    body = {
        "schema_version": "hr.leave-cancellation-basis.v1",
        "query": query.model_dump(mode="json"),
        "query_hash": query.semantic_hash,
        "checked_at": NOW.isoformat(),
        "expires_at": (NOW + timedelta(seconds=60)).isoformat(),
        "targets": [target],
        "entitlement": {
            "period_start": "2026-01-01",
            "period_end": "2026-12-31",
            "opening_receipt_id": str(uid(300)),
            "opening_authority_hash": HASH,
            "opening_effect_hash": HASH,
            "source_reference": "unit-input-opening",
            "source_revision": 1,
            "credit": ledger_event(original, "CREDIT"),
        }
        if applied
        else None,
        "months": [
            {
                "period_start": "2026-11-01",
                "period_end": "2026-11-30",
                "state": "OPEN",
                "close_id": None,
                "revision": None,
                "semantic_hash": None,
            }
        ]
        if applied
        else [],
    }
    return seal(body)


def seal(body):
    # Hash normalized wire bytes, including optional defaults and UTC rendering.
    provisional = HrLeaveBasisResult.model_construct(**body)
    normalized = provisional.model_dump(mode="json", warnings=False)
    normalized["source_hash"] = leave_basis_source_hash(normalized)
    return normalized


@pytest.mark.parametrize("applied", [False, True])
def test_pending_and_applied_wire_roundtrip_never_claims_permission(applied):
    result = HrLeaveBasisResult.model_validate(facts_body(applied=applied))
    assert HrLeaveBasisResult.model_validate_json(result.model_dump_json()) == result
    assert "ready_to_submit" not in result.model_dump()
    assert "reason" not in result.model_dump_json()
    body = result.model_dump(mode="json")
    body["checked_at"] = (NOW + timedelta(seconds=1)).isoformat()
    body["expires_at"] = (NOW + timedelta(seconds=61)).isoformat()
    assert HrLeaveBasisResult.model_validate(body).source_hash == result.source_hash


def test_query_target_order_is_semantic_and_duplicates_are_denied():
    one, two = original_effect(), original_effect(index=1)
    assert query_for(one, two).semantic_hash == query_for(two, one).semantic_hash
    with pytest.raises(ValidationError):
        query_for(one, one)


@pytest.mark.parametrize(
    "change",
    [
        ("business_timezone", "Missing/Timezone"),
        ("original_document_revision", True),
        ("targets", []),
        ("targets", [{"effect_id": str(uid(1)), "effect_semantic_hash": HASH}] * 367),
        ("company_id", "invalid"),
        ("employee_ref", ""),
        ("unexpected_authority", True),
    ],
)
def test_query_is_strict_and_bounded(change):
    body = query_for().model_dump(mode="json")
    body[change[0]] = change[1]
    with pytest.raises(ValidationError):
        HrLeaveBasisQuery.model_validate(body)


@pytest.mark.parametrize(
    "path,value",
    [
        (("query_hash",), "sha256:" + "b" * 64),
        (("expires_at",), NOW.isoformat()),
        (("expires_at",), (NOW + timedelta(seconds=61)).isoformat()),
        (("checked_at",), "2026-11-10T03:00:00"),
        (("targets",), []),
        (("targets", 0, "application_state"), "PENDING"),
        (("targets", 0, "effect_receipt_id"), str(uid(999))),
        (("targets", 0, "materialized_at"), (NOW + timedelta(seconds=1)).isoformat()),
        (("targets", 0, "original"), None),
        (("targets", 0, "reserve", "event_kind"), "USE"),
        (("targets", 0, "reserve", "leave_event_id"), str(uid(999))),
        (("targets", 0, "use", "quantity_minutes"), 1),
        (("targets", 0, "use", "effective_date"), "2026-11-21"),
        (("targets", 0, "use", "semantic_hash"), "sha256:" + "b" * 64),
        (("targets", 0, "selector", "effect_semantic_hash"), "sha256:" + "b" * 64),
        (("entitlement",), None),
        (("entitlement", "period_end"), "2027-12-31"),
        (("entitlement", "period_end"), "2026-01-02"),
        (("entitlement", "credit", "event_kind"), "USE"),
        (("months",), []),
        (("months", 0, "period_start"), "2026-11-02"),
        (("months", 0, "period_end"), "2026-11-29"),
        (("months", 0, "state"), "CLOSED"),
        (("months", 0, "close_id"), "not-open"),
        (("source_hash",), "sha256:" + "b" * 64),
    ],
)
def test_altered_or_incomplete_basis_is_rejected(path, value):
    body = deepcopy(facts_body())
    selected = body
    for key in path[:-1]:
        selected = selected[key]
    selected[path[-1]] = value
    if path != ("source_hash",):
        body = seal(body)
    with pytest.raises(ValidationError):
        HrLeaveBasisResult.model_validate(body)


@pytest.mark.parametrize("state", ["CLOSED", "REOPENED"])
def test_latest_closed_or_reopened_month_binds_immutable_revision(state):
    body = facts_body()
    body["months"][0].update(
        state=state, close_id="close-input", revision=2, semantic_hash=HASH
    )
    result = HrLeaveBasisResult.model_validate(seal(body))
    assert result.months[0].state == state and result.months[0].revision == 2


def test_pending_does_not_allow_entitlement_or_injected_ready_flag():
    body = facts_body(applied=False)
    body["entitlement"] = facts_body()["entitlement"]
    with pytest.raises(ValidationError):
        HrLeaveBasisResult.model_validate(seal(body))
    body = facts_body(applied=False)
    body["ready_to_submit"] = True
    with pytest.raises(ValidationError):
        HrLeaveBasisResult.model_validate(body)


def test_ledger_scope_hash_is_not_a_browser_supplied_balance():
    event = HrLeaveBasisEvent.model_validate(ledger_event(original_effect(), "USE"))
    event.require_binding(query_for(), "ANNUAL_LEAVE")
    with pytest.raises(ValueError):
        event.require_binding(query_for(), "UNPAID_LEAVE")
