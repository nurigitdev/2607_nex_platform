"""Typed contract vectors only; input samples do not confer OA/EOS authority."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid5

import pytest
from nex_runtime.hr_authority_contracts import CurrentHrAuthorization
from nex_runtime.hr_effect_contracts import (
    ApprovedHrDecision,
    HrEffectAuthority,
    HrEffectDelivery,
    HrEffectReference,
    HrEffectSource,
    LeaveEffect,
    hr_effect_identity,
)
from nex_runtime.hr_leave_cancellation_contracts import (
    CANCELLATION_SCHEMA,
    HrLeaveCancellationAuthority,
    HrLeaveCancellationCompensation,
    HrLeaveCancellationDecision,
    HrLeaveCancellationPolicy,
    HrLeaveCancellationPreview,
    HrLeaveCancellationRequest,
    HrLeaveCancellationSource,
    HrLeaveCancellationTarget,
    hr_leave_cancellation_event_identity,
    hr_leave_cancellation_identity,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from pydantic import ValidationError

HASH = "sha256:" + "a" * 64
NOW = datetime(2026, 11, 10, 3, tzinfo=UTC)


def uid(number):
    return UUID(int=number)


def original_effect(*, index=0, tenant="contract-tenant", quantity=480):
    document = uid(10)
    effect_id = hr_effect_identity(tenant, document, 1, "HR.LEAVE.REQUEST", index)
    value = HrEffectAuthority.model_construct(
        tenant_id=tenant,
        company_id=uid(2),
        employee_ref="employee-alpha",
        employee_profile_version=1,
        employee_company_hash=HASH,
        effect_id=effect_id,
        effect_index=index,
        canonical_operation_id="HR.LEAVE.REQUEST",
        document_id=document,
        document_revision=1,
        document_content_hash=HASH,
        definition_id=uid(11),
        definition_digest=HASH,
        case_id=uid(12),
        approval_policy_id=uid(13),
        approval_policy_version=1,
        approval_policy_hash=HASH,
        approval_line_hash=HASH,
        decided_at=NOW - timedelta(days=9),
        decisions=[
            ApprovedHrDecision(
                stage_order=1,
                decision="APPROVE",
                decided_by="original-reviewer",
                decision_hash=HASH,
                wc_event_id=uid(14),
                wc_outbox_id=uid(15),
                wc_decision_id=uid(16),
                authorization_revision_hash=HASH,
            )
        ],
        effect=LeaveEffect(
            kind="LEAVE",
            leave_class="ANNUAL_LEAVE",
            effective_date=(NOW + timedelta(days=10 + index)).date(),
            reserve_from=(NOW - timedelta(days=9)).date(),
            quantity_minutes=quantity,
        ),
    )
    body = value.model_dump(mode="json", exclude={"effect_semantic_hash"})
    body["effect_semantic_hash"] = semantic_sha256_hash_ref(body)
    return HrEffectAuthority.model_validate(body)


def policy(**updates):
    return HrLeaveCancellationPolicy.model_validate(
        {
            "policy_id": uid(20),
            "version": 1,
            "approval_policy_id": uid(21),
            "effective_from": "2026-01-01T00:00:00Z",
            **updates,
        }
    )


def target(original=None, *, quantity=240, cancelled=0):
    original = original or original_effect()
    return HrLeaveCancellationTarget(
        original=original,
        original_reserve_event_id=uuid5(original.effect_id, "RESERVE"),
        original_use_event_id=uuid5(original.effect_id, "USE"),
        quantity_minutes=quantity,
        committed_cancelled_minutes=cancelled,
    )


def basis(first, rules=None):
    rules = rules or policy()
    original = first.original
    return {
        "tenant_id": original.tenant_id,
        "company_id": original.company_id,
        "employee_ref": original.employee_ref,
        "original_document_id": original.document_id,
        "original_document_revision": original.document_revision,
        "original_document_content_hash": original.document_content_hash,
        "leave_class": original.effect.leave_class,
        "entitlement_period_start": "2026-01-01",
        "entitlement_period_end": "2026-12-31",
        "business_timezone": "Asia/Seoul",
        "policy": rules,
        "policy_hash": rules.semantic_hash,
        "approval_policy_version": 1,
        "approval_policy_hash": HASH,
        "approval_line_hash": HASH,
    }


def authority_body(*, originals=None, rules=None, decided_at=NOW):
    inputs = [target(row) for row in (originals or [original_effect()])]
    effect_id = hr_leave_cancellation_identity(inputs[0].original.tenant_id, uid(30), 1)
    targets = [
        HrLeaveCancellationCompensation(
            **row.model_dump(),
            release_event_id=hr_leave_cancellation_event_identity(
                effect_id, row.original.effect_id, "RELEASE"
            ),
            use_reversal_event_id=hr_leave_cancellation_event_identity(
                effect_id, row.original.effect_id, "USE_REVERSAL"
            ),
            release_effective_date=max(
                row.original.effect.reserve_from,
                min(decided_at.date(), row.original.effect.effective_date),
            ),
            use_reversal_effective_date=row.original.effect.effective_date,
        )
        for row in inputs
    ]
    value = HrLeaveCancellationAuthority.model_construct(
        **basis(inputs[0], rules),
        effect_id=effect_id,
        document_id=uid(30),
        document_revision=1,
        document_content_hash=HASH,
        definition_id=uid(31),
        definition_digest=HASH,
        case_id=uid(32),
        reason_hash=HASH,
        decided_at=decided_at,
        targets=tuple(targets),
        decisions=tuple(
            HrLeaveCancellationDecision(
                stage_order=i,
                decision="APPROVE",
                decided_by=name,
                decision_hash=HASH,
                wc_event_id=uid(40 + i),
                wc_outbox_id=uid(50 + i),
                wc_decision_id=uid(60 + i),
                authorization_revision_hash=HASH,
                line_type=line,
                authority_role=role,
            )
            for i, (name, line, role) in enumerate(
                [
                    ("team-reviewer", "APPROVAL", None),
                    ("hr-reviewer", "CONSENT", "hr_approver"),
                ],
                1,
            )
        ),
    )
    # Construct is issuer/test assembly only; consumers must validate the final DTO.
    body = value.model_dump(
        mode="json", exclude={"effect_semantic_hash"}, warnings=False
    )
    return reseal(body)


def reseal(body):
    body = deepcopy(body)
    body.pop("effect_semantic_hash", None)
    body["targets"].sort(key=lambda item: item["original"]["effect_id"])
    body["effect_semantic_hash"] = semantic_sha256_hash_ref(
        {"domain": CANCELLATION_SCHEMA, "authority": body}
    )
    return body


def preview_body():
    row = target()
    request = HrLeaveCancellationRequest(
        original_document_id=row.original.document_id,
        original_document_revision=row.original.document_revision,
        original_document_content_hash=row.original.document_content_hash,
        targets=(
            {
                "original_effect_id": row.original.effect_id,
                "quantity_minutes": row.quantity_minutes,
            },
        ),
        reason="Not-taken leave review",
    )
    value = HrLeaveCancellationPreview.model_construct(
        **basis(row),
        actor_subject_id="employee-alpha",
        request=request,
        targets=(row,),
        authorization=CurrentHrAuthorization(
            revision_hash=HASH,
            checked_at=NOW,
            expires_at=NOW + timedelta(seconds=60),
            company_authority_hash=HASH,
        ),
        blocking_codes=(),
        ready_to_submit=True,
    )
    body = value.model_dump(mode="json", exclude={"preview_hash"}, warnings=False)
    return seal_preview(body)


def seal_preview(body):
    body = deepcopy(body)
    body.pop("preview_hash", None)
    hashed = deepcopy(body)
    hashed["authorization"].pop("checked_at")
    hashed["authorization"].pop("expires_at")
    body["preview_hash"] = semantic_sha256_hash_ref(
        {"domain": body["schema_version"], "preview": hashed}
    )
    return body


def test_roundtrip_is_deterministic_and_v2_models_are_not_widened():
    body = authority_body(
        originals=[original_effect(index=0), original_effect(index=1)]
    )
    value = HrLeaveCancellationAuthority.model_validate(body)
    assert value.model_dump(mode="json") == body
    assert (
        HrLeaveCancellationAuthority.model_validate_json(value.model_dump_json())
        == value
    )
    reversed_body = deepcopy(body)
    reversed_body["targets"].reverse()
    assert HrLeaveCancellationAuthority.model_validate(reversed_body) == value
    assert value.effect_id != value.targets[0].original.effect_id
    assert (
        hr_leave_cancellation_identity("another-tenant", uid(30), 1) != value.effect_id
    )
    assert (
        hr_leave_cancellation_identity(value.tenant_id, uid(30), 2) != value.effect_id
    )
    with pytest.raises(ValidationError):
        HrEffectAuthority.model_validate(body)
    with pytest.raises(ValueError):
        hr_leave_cancellation_event_identity(value.effect_id, uid(2), "CREDIT")
    original = value.targets[0].original
    ref = HrEffectReference(
        tenant_id=original.tenant_id,
        business_operation_id=original.effect_id,
        effect_id=original.effect_id,
        effect_semantic_hash=original.effect_semantic_hash,
    )
    delivery = HrEffectDelivery(
        event_id=uid(80),
        tenant_id=original.tenant_id,
        business_operation_id=original.effect_id,
        event_type="HR.APPROVAL_EFFECT_APPROVED.v1",
        event_payload=ref,
        event_payload_hash=semantic_sha256_hash_ref(ref.model_dump(mode="json")),
    )
    source = HrEffectSource(delivery=delivery, authority=original)
    assert HrEffectSource.model_validate_json(source.model_dump_json()) == source
    assert original.model_dump(mode="json")[
        "effect_semantic_hash"
    ] == semantic_sha256_hash_ref(
        original.model_dump(mode="json", exclude={"effect_semantic_hash"})
    )


def test_fixed_identity_and_authority_vectors():
    assert (
        str(hr_leave_cancellation_identity("contract-tenant", uid(30), 1))
        == "dc707cf7-2b7c-5e15-b332-168112cc2661"
    )
    assert (
        str(hr_effect_identity("contract-tenant", uid(10), 1, "HR.LEAVE.REQUEST", 0))
        == "da4d394c-e2f4-50e5-a054-b6dc24195d7d"
    )
    assert (
        authority_body()["effect_semantic_hash"]
        == "sha256:41f38562c502989efc7bb245799b01a65b2415f087fe862026ff752f3a2bb8e5"
    )


def test_exception_authority_cannot_be_used_as_original_leave():
    body = original_effect().model_dump(mode="json")
    body["canonical_operation_id"] = "HR.ATTENDANCE.ADJUST"
    body["effect_id"] = str(
        hr_effect_identity(
            body["tenant_id"], body["document_id"], 1, "HR.ATTENDANCE.ADJUST", 0
        )
    )
    body["effect"] = {
        "kind": "EXCEPTION",
        "exception_kind": "ATTENDANCE_CORRECTION",
        "effective_from": "2026-11-20T09:00:00+09:00",
        "effective_until": "2026-11-20T18:00:00+09:00",
        "recognized_minutes": 480,
    }
    body.pop("effect_semantic_hash")
    body["effect_semantic_hash"] = semantic_sha256_hash_ref(body)
    original = HrEffectAuthority.model_validate(body)
    with pytest.raises(ValidationError, match="v2 leave effect"):
        target(original)


@pytest.mark.parametrize("changed", [None, "tenant", "effect", "hash"])
def test_cancellation_source_reuses_common_delivery_without_widening_v2(changed):
    authority = HrLeaveCancellationAuthority.model_validate(authority_body())
    reference = HrEffectReference(
        tenant_id="other" if changed == "tenant" else authority.tenant_id,
        business_operation_id=uid(99) if changed == "effect" else authority.effect_id,
        effect_id=uid(99) if changed == "effect" else authority.effect_id,
        effect_semantic_hash=HASH
        if changed == "hash"
        else authority.effect_semantic_hash,
    )
    delivery = HrEffectDelivery(
        event_id=uid(80),
        tenant_id=reference.tenant_id,
        business_operation_id=reference.effect_id,
        event_type="HR.APPROVAL_EFFECT_APPROVED.v1",
        event_payload=reference,
        event_payload_hash=semantic_sha256_hash_ref(reference.model_dump(mode="json")),
    )
    payload = {"delivery": delivery, "authority": authority}
    if changed:
        with pytest.raises(ValidationError, match="source and delivery"):
            HrLeaveCancellationSource.model_validate(payload)
    else:
        source = HrLeaveCancellationSource.model_validate(payload)
        assert (
            HrLeaveCancellationSource.model_validate_json(source.model_dump_json())
            == source
        )
        with pytest.raises(ValidationError):
            HrEffectSource.model_validate(source.model_dump(mode="json"))


@pytest.mark.parametrize(
    "key,value",
    [
        ("version", True),
        ("allow_retroactive", "true"),
        ("require_hr_consent", False),
        ("require_hr_consent", 1),
        ("requester_mode", "ANY_EMPLOYEE"),
        ("closed_period_mode", "AUTO_REOPEN"),
        ("effective_from", "2026-01-01"),
        ("effective_until", "2025-12-31T00:00:00Z"),
        ("authority", {}),
    ],
)
def test_policy_rejects_coercion_and_privilege_or_time_widening(key, value):
    with pytest.raises(ValidationError):
        policy(**{key: value})


def test_policy_normalizes_timezone_and_keeps_safe_defaults():
    first = policy(effective_from="2026-01-01T09:00:00+09:00")
    assert first == policy()
    assert first.semantic_hash == policy().semantic_hash
    assert not first.allow_retroactive and first.require_hr_consent
    assert policy(allow_retroactive=True).semantic_hash != first.semantic_hash


@pytest.mark.parametrize(
    "update",
    [
        {"employee_ref": "another"},
        {"policy": {}},
        {"targets": []},
        {"reason": " "},
        {"original_document_revision": True},
        {"reason": "x" * 1001},
    ],
)
def test_public_request_has_selectors_not_owner_authority(update):
    body = preview_body()["request"]
    with pytest.raises(ValidationError):
        HrLeaveCancellationRequest.model_validate({**body, **update})


@pytest.mark.parametrize("quantity", [0, -1, True, 1.5, "60", 1441])
def test_quantity_is_strict_positive_bounded_minutes(quantity):
    body = preview_body()["request"]
    body["targets"][0]["quantity_minutes"] = quantity
    with pytest.raises(ValidationError):
        HrLeaveCancellationRequest.model_validate(body)


def test_request_deduplicates_by_identity_without_silently_merging():
    body = preview_body()["request"]
    body["targets"] += deepcopy(body["targets"])
    with pytest.raises(ValidationError, match="Duplicate"):
        HrLeaveCancellationRequest.model_validate(body)
    body["targets"][1]["original_effect_id"] = str(uid(90))
    body["targets"].reverse()
    result = HrLeaveCancellationRequest.model_validate(body)
    assert [str(row.original_effect_id) for row in result.targets] == sorted(
        row["original_effect_id"] for row in body["targets"]
    )
    with pytest.raises(ValidationError):
        result.reason = "edited"


@pytest.mark.parametrize(
    "path,value",
    [
        (("company_id",), str(uid(99))),
        (("tenant_id",), "another"),
        (("employee_ref",), "another"),
        (("leave_class",), "HOURLY_LEAVE"),
        (("original_document_id",), str(uid(99))),
        (("original_document_revision",), 2),
        (("original_document_content_hash",), "sha256:" + "b" * 64),
        (("entitlement_period_start",), "2026-12-01"),
        (("entitlement_period_end",), "2027-12-31"),
        (("business_timezone",), "no/such-zone"),
        (("business_timezone",), "../unsafe"),
        (("policy_hash",), "sha256:" + "b" * 64),
        (("effect_id",), str(uid(99))),
        (("document_id",), str(uid(10))),
        (("decisions", 0, "stage_order"), 2),
        (("decisions", 0, "decided_by"), "employee-alpha"),
        (("decisions", 0, "line_type"), "CONSENT"),
        (("decisions", 1, "authority_role"), None),
        (("targets", 0, "original_reserve_event_id"), str(uid(99))),
        (("targets", 0, "original_use_event_id"), str(uid(99))),
        (("targets", 0, "committed_cancelled_minutes"), 241),
        (("targets", 0, "release_event_id"), str(uid(99))),
        (("targets", 0, "use_reversal_event_id"), str(uid(99))),
        (("targets", 0, "release_effective_date"), "2026-11-09"),
        (("targets", 0, "use_reversal_effective_date"), "2026-11-19"),
        (("policy", "effective_from"), "2026-12-01T00:00:00Z"),
        (("policy", "effective_until"), "2026-11-10T03:00:00Z"),
    ],
)
def test_authority_rejects_changed_lineage_scope_quantity_or_dates(path, value):
    body = authority_body()
    selected = body
    for key in path[:-1]:
        selected = selected[key]
    selected[path[-1]] = value
    with pytest.raises(ValidationError):
        HrLeaveCancellationAuthority.model_validate(reseal(body))


def test_authority_hash_duplicate_and_original_hash_tampering_fail_closed():
    body = authority_body()
    body["effect_semantic_hash"] = HASH
    with pytest.raises(ValidationError, match="authority hash"):
        HrLeaveCancellationAuthority.model_validate(body)
    body = authority_body()
    body["targets"] *= 2
    with pytest.raises(ValidationError):
        HrLeaveCancellationAuthority.model_validate(reseal(body))
    item = target()
    item.original.decisions.clear()
    with pytest.raises(ValidationError):
        HrLeaveCancellationTarget.model_validate(item.model_dump())


@pytest.mark.parametrize(
    "days,allowed", [(10, False), (11, False), (10, True), (11, True)]
)
def test_today_and_elapsed_leave_need_explicit_retroactive_policy(days, allowed):
    rules = policy(allow_retroactive=allowed)
    body = authority_body(rules=rules, decided_at=NOW + timedelta(days=days))
    if allowed:
        result = HrLeaveCancellationAuthority.model_validate(body)
        assert (
            result.targets[0].release_effective_date
            == result.targets[0].original.effect.effective_date
        )
    else:
        with pytest.raises(ValidationError):
            HrLeaveCancellationAuthority.model_validate(body)


def test_preview_roundtrip_auth_refresh_and_changed_current_authority():
    body = preview_body()
    first = HrLeaveCancellationPreview.model_validate(body)
    body["authorization"]["checked_at"] = (NOW + timedelta(seconds=1)).isoformat()
    body["authorization"]["expires_at"] = (NOW + timedelta(seconds=61)).isoformat()
    assert (
        HrLeaveCancellationPreview.model_validate(body).preview_hash
        == first.preview_hash
    )
    body["authorization"]["revision_hash"] = "sha256:" + "b" * 64
    with pytest.raises(ValidationError, match="Preview hash"):
        HrLeaveCancellationPreview.model_validate(body)


@pytest.mark.parametrize(
    "path,value",
    [
        (("actor_subject_id",), "other"),
        (("request", "original_document_id"), str(uid(99))),
        (("request", "original_document_revision"), 2),
        (("request", "original_document_content_hash"), HASH.replace("a", "b")),
        (("request", "targets", 0, "quantity_minutes"), 60),
        (("authorization", "expires_at"), (NOW + timedelta(seconds=61)).isoformat()),
        (("ready_to_submit",), False),
        (("blocking_codes",), ["PERIOD_CLOSED"]),
    ],
)
def test_preview_requires_exact_request_and_bounded_owner_snapshot(path, value):
    body = preview_body()
    selected = body
    for key in path[:-1]:
        selected = selected[key]
    selected[path[-1]] = value
    with pytest.raises(ValidationError):
        HrLeaveCancellationPreview.model_validate(seal_preview(body))


def test_preview_can_explain_blockers_but_cannot_hide_same_day_policy():
    body = preview_body()
    body["authorization"]["checked_at"] = (NOW + timedelta(days=10)).isoformat()
    body["authorization"]["expires_at"] = (
        NOW + timedelta(days=10, seconds=60)
    ).isoformat()
    with pytest.raises(ValidationError, match="explicit policy"):
        HrLeaveCancellationPreview.model_validate(seal_preview(body))
    body.update(
        blocking_codes=["RETROACTIVE_DISABLED", "PERIOD_CLOSED"], ready_to_submit=False
    )
    body["blocking_codes"].sort()
    result = HrLeaveCancellationPreview.model_validate(seal_preview(body))
    assert not result.ready_to_submit
    body["blocking_codes"].append("PERIOD_CLOSED")
    with pytest.raises(ValidationError):
        HrLeaveCancellationPreview.model_validate(seal_preview(body))


def test_company_date_boundary_and_utc_serialization_are_deterministic():
    body = authority_body()
    original = HrLeaveCancellationAuthority.model_validate(body)
    body["decided_at"] = "2026-11-10T12:00:00+09:00"
    assert HrLeaveCancellationAuthority.model_validate(body) == original
    at = datetime(2026, 11, 19, 23, tzinfo=UTC)
    body = authority_body(rules=policy(allow_retroactive=True), decided_at=at)
    with pytest.raises(ValidationError, match="compensation dates"):
        HrLeaveCancellationAuthority.model_validate(body)
    body["targets"][0]["release_effective_date"] = "2026-11-20"
    assert (
        HrLeaveCancellationAuthority.model_validate(reseal(body))
        .targets[0]
        .release_effective_date.isoformat()
        == "2026-11-20"
    )


def test_expired_period_correction_never_changes_the_original_period():
    at = datetime(2027, 1, 10, tzinfo=UTC)
    body = authority_body(rules=policy(allow_retroactive=True), decided_at=at)
    result = HrLeaveCancellationAuthority.model_validate(body)
    assert (
        result.entitlement_period_start.year
        == result.entitlement_period_end.year
        == 2026
    )
    body["entitlement_period_start"] = "2027-01-01"
    body["entitlement_period_end"] = "2027-12-31"
    with pytest.raises(ValidationError, match="outside cancellation authority"):
        HrLeaveCancellationAuthority.model_validate(reseal(body))
