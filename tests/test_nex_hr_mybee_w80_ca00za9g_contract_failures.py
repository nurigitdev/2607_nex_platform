"""Pure contract/retry rejection tests; no installed authority is invented."""

from copy import deepcopy
from uuid import uuid4

import pytest
from nex_hr.attendance_events import (
    AttendanceEventError,
    AttendanceEventService,
    InMemoryAttendanceEventStore,
)
from nex_runtime.hr_effect_contracts import (
    ExceptionEffect,
    HrEffectSource,
    LeaveEffect,
    ScheduleEffect,
)
from nex_runtime.hr_setup_contracts import HrCatalogTransition
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from pydantic import ValidationError
from test_nex_hr_mybee_w80_ca00za4_attendance_events import NOW, _event, _service
from test_nex_hr_mybee_w80_ca00za9ca_effect_failures import (
    approved_source,  # noqa: F401
)


@pytest.mark.parametrize(
    "state,dates",
    [
        ("ACTIVE", {}),
        (
            "ACTIVE",
            {
                "effective_from": "2027-01-02T00:00:00Z",
                "effective_until": "2027-01-01T00:00:00Z",
            },
        ),
        ("RETIRED", {}),
        ("REVIEWED", {"effective_from": "2027-01-01T00:00:00Z"}),
    ],
)
def test_catalog_activation_dates_are_explicit_ordered_and_stage_scoped(state, dates):
    with pytest.raises(ValidationError):
        HrCatalogTransition.model_validate(
            {
                "company_id": str(uuid4()),
                "expected_version": 1,
                "target_state": state,
                **dates,
            }
        )


@pytest.mark.parametrize(
    "model,payload",
    [
        (
            LeaveEffect,
            {
                "kind": "LEAVE",
                "leave_class": "ANNUAL_LEAVE",
                "effective_date": "2027-01-01",
                "reserve_from": "2027-01-02",
                "quantity_minutes": 480,
            },
        ),
        (
            ExceptionEffect,
            {
                "kind": "EXCEPTION",
                "exception_kind": "DIRECT_TO_SITE",
                "effective_from": "2027-01-01T09:00:00",
                "effective_until": "2027-01-01T18:00:00",
            },
        ),
        (
            ScheduleEffect,
            {
                "kind": "SCHEDULE",
                "policy_id": "unit-policy",
                "effective_from": "2027-01-02",
                "effective_until": "2027-01-01",
            },
        ),
    ],
)
def test_effect_interval_contract_rejects_reversal_and_naive_time(model, payload):
    with pytest.raises(ValidationError):
        model.model_validate(payload)


@pytest.mark.parametrize(
    "field", ["time", "order", "kind", "identity", "semantics", "delivery", "source"]
)
def test_effect_authority_and_delivery_binding_cannot_be_reused_with_changed_semantics(
    approved_source, field
):
    value = approved_source.model_dump(mode="json")
    authority = value["authority"]
    if field == "time":
        authority["decided_at"] = "2027-01-01T12:00:00"
    elif field == "order":
        authority["decisions"][0]["stage_order"] = 2
    elif field == "kind":
        authority["canonical_operation_id"] = "HR.LEAVE.REQUEST"
    elif field == "identity":
        authority["effect_id"] = str(uuid4())
    elif field == "semantics":
        authority["effect_semantic_hash"] = "sha256:" + "0" * 64
    elif field == "delivery":
        value["delivery"]["business_operation_id"] = str(uuid4())
    else:
        reference = value["delivery"]["event_payload"]
        reference["effect_semantic_hash"] = "sha256:" + "f" * 64
        value["delivery"]["event_payload_hash"] = semantic_sha256_hash_ref(reference)
    with pytest.raises(ValidationError):
        HrEffectSource.model_validate(value)


@pytest.mark.parametrize("kind", ["source", "mapping"])
@pytest.mark.parametrize("outcome", ["identical", "conflict", "missing"])
def test_source_and_mapping_insert_race_is_bounded_and_never_masks_different_semantics(
    kind, outcome
):
    _, existing, _ = _service()
    method = "put_source" if kind == "source" else "put_mapping"

    class RacingStore(InMemoryAttendanceEventStore):
        attempts = 0

    def conflict(store, value):
        store.attempts += 1
        if outcome != "missing":
            winner = deepcopy(value)
            if outcome == "conflict":
                winner["semantic_hash"] = "sha256:" + "f" * 64
            getattr(super(RacingStore, store), method)(winner)
        raise AttendanceEventError("UNIT_INSERT_CONFLICT", "Unit concurrent write", 409)

    setattr(RacingStore, method, conflict)
    store = RacingStore()
    payload = deepcopy(
        existing.sources[0] if kind == "source" else existing.mappings[0]
    )
    if kind == "mapping":
        store.sources = deepcopy(existing.sources)
    service = AttendanceEventService(store, clock=lambda: NOW)
    invoke = service.register_source if kind == "source" else service.map_identity
    if outcome == "identical":
        assert invoke(payload)["replayed"]
    else:
        with pytest.raises(AttendanceEventError) as denied:
            invoke(payload)
        assert denied.value.status_code == 409
    assert store.attempts == 1


@pytest.mark.parametrize("reason", ["SOURCE_UNAVAILABLE", "ATTENDANCE_ENUM_INVALID"])
def test_unavailable_source_and_invalid_event_are_explicitly_quarantined(reason):
    service, _, source = _service()
    payload = _event(
        "unknown" if reason == "SOURCE_UNAVAILABLE" else source,
        "unit-rejected",
        "2027-03-01T09:00:00+09:00",
        **({"event_type": "invalid"} if reason != "SOURCE_UNAVAILABLE" else {}),
    )
    result = service.ingest(payload, caller_service_id="nex-hr-attendance-collector")
    assert result["admission_state"] == "QUARANTINED"
    assert result["reason_code"] == reason
