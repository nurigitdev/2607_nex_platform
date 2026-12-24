"""Approved source validation and append-only correction math, component evidence."""

import json
from copy import deepcopy
from datetime import timedelta
from uuid import uuid4, uuid5

import pytest
from nex_eos.hr_approval_effects import EosHrEffectSource
from nex_hr.approval_effects import _exception, _leave_event
from nex_hr.attendance_effect_evidence import validate_event
from nex_hr.daily_attendance import DailyAttendanceError, _derive
from test_nex_eos_mybee_w80_ca00za9c_terminal_effect import (
    TENANT,
    approve,
    effect_rows,
    setup_product,
    submit_document,
)
from test_nex_hr_mybee_w80_ca00za9d1_authority_composition import invoke, wire_runtime
from test_nex_hr_mybee_w80_ca00za9d3_daily_math import access, evidence


@pytest.fixture(params=["LEAVE", "EXCEPTION"])
def stored_effect(request):
    runtime = setup_product()
    if request.param == "LEAVE":
        submitted = submit_document(
            runtime,
            "HR.LEAVE.REQUEST",
            {
                "leave_class": "ANNUAL_LEAVE",
                "leave_dates": {"start": "2026-11-12", "end": "2026-11-12"},
                "quantity_minutes": "480",
            },
        )
    else:
        submitted = submit_document(runtime)
    approve(runtime, submitted)
    source = EosHrEffectSource(runtime.sessions).get(
        tenant_id=TENANT, effect_id=effect_rows(runtime)[0]["business_operation_id"]
    )
    authority = source.authority
    scope = {
        "tenant_id": authority.tenant_id,
        "company_id": str(authority.company_id),
        "employee_ref": authority.employee_ref,
    }
    receipt = {
        **scope,
        "approval_case_ref": str(authority.case_id),
        "effect_receipt_id": str(uuid4()),
        "materialized_at": authority.decided_at,
    }
    data = authority.effect.model_dump(exclude={"kind"})
    if request.param == "LEAVE":
        row = _leave_event({**data, "event_kind": "USE"}, receipt)
        row["leave_event_id"] = str(uuid5(authority.effect_id, "USE"))
    else:
        row = _exception(data, receipt)
        row["exception_id"] = str(uuid5(authority.effect_id, "EXCEPTION"))
    row.update(
        approved_effect_id=str(authority.effect_id),
        authority_receipt_json=authority.model_dump(mode="json"),
        effect_semantic_hash=authority.effect_semantic_hash,
    )
    return row, scope, request.param


def test_read_evidence_is_bound_to_full_immutable_approved_source(stored_effect):
    row, scope, kind = stored_effect
    first = validate_event(row, scope, kind)
    encoded = {
        **row,
        "authority_receipt_json": json.dumps(row["authority_receipt_json"]),
    }
    assert validate_event(encoded, scope, kind) == first
    assert "authority_receipt_json" not in first
    assert first["proven_authority_hash"] == row["effect_semantic_hash"]


@pytest.mark.parametrize(
    "mutation", ["scope", "source", "kind", "hash", "quantity", "event-id"]
)
def test_tampered_or_cross_scope_event_is_not_attendance_authority(
    stored_effect, mutation
):
    original, scope, kind = stored_effect
    row = deepcopy(original)
    if mutation == "scope":
        scope = {**scope, "tenant_id": "other"}
    elif mutation == "source":
        row["authority_receipt_json"] = "bad-json"
    elif mutation == "kind":
        kind = "EXCEPTION" if kind == "LEAVE" else "LEAVE"
    elif mutation == "hash":
        row["semantic_hash"] = "sha256:" + "0" * 64
    elif mutation == "quantity":
        row["quantity_minutes" if kind == "LEAVE" else "recognized_minutes"] += 1
    else:
        row["leave_event_id" if kind == "LEAVE" else "exception_id"] = str(uuid4())
    with pytest.raises(DailyAttendanceError, match="invalid"):
        validate_event(row, scope, kind)


def correction(value, minutes=480, **changes):
    window = value["schedule"]["window"]
    return {
        "exception_kind": "ATTENDANCE_CORRECTION",
        "recognized_minutes": minutes,
        "effective_from": window["scheduled_start"],
        "effective_until": window["scheduled_end"],
        "decided_at": window["scheduled_end"] + timedelta(days=1),
        **changes,
    }


def test_full_day_approved_correction_resolves_missing_punch_as_new_revision():
    commands, _ = wire_runtime()
    source = commands.daily.source
    key = next(iter(source.values))
    source.values[key] = access(evidence())
    first = invoke(commands)
    assert first["review_state"] == "UNRESOLVED"
    source.values[key]["exceptions"] = [correction(source.values[key])]
    latest = invoke(commands)
    assert latest["review_state"] == "HR_CONFIRMED"
    assert latest["project_claimable_minutes"] == 480
    assert latest["supersedes_revision_id"] == first["day_revision_id"]
    assert invoke(commands)["day_revision_id"] == latest["day_revision_id"]
    assert commands.daily.store.values[0]["review_state"] == "UNRESOLVED"


@pytest.mark.parametrize(
    "mode,code",
    [
        ("partial", "PARTIAL_CORRECTION_REVIEW"),
        ("conflict", "APPROVED_CORRECTION_CONFLICT"),
        ("missing", "EXCEPTION_MINUTES_MISSING"),
        ("short", "WORK_MINUTES_SHORTFALL"),
    ],
)
def test_ambiguous_correction_cannot_silently_close_month(mode, code):
    value = access(evidence())
    item = correction(value)
    if mode == "partial":
        item["effective_from"] += timedelta(hours=1)
    elif mode == "missing":
        item["recognized_minutes"] = None
    elif mode == "short":
        item["recognized_minutes"] = 420
    value["exceptions"] = [item]
    if mode == "conflict":
        value["exceptions"].append({**item, "recognized_minutes": 420})
    result = _derive(value)
    assert code in result["unresolved_codes"]
    assert result["review_state"] == "UNRESOLVED"


def test_latest_approved_correction_wins_but_does_not_rewrite_prior_effect():
    value = access(evidence(), (0, 540))
    first = correction(value, 420)
    second = correction(
        value, 480, decided_at=first["decided_at"] + timedelta(seconds=1)
    )
    value["exceptions"] = [first, second]
    assert _derive(value)["review_state"] == "HR_CONFIRMED"
    assert first["recognized_minutes"] == 420


def test_approved_nonworkday_work_is_separate_from_regular_capacity():
    value = access(evidence())
    value["schedule"]["window"]["required_minutes"] = 0
    value["exceptions"] = [correction(value, 180)]
    result = _derive(value)
    assert result["capacity_class"] == "OVERTIME_SEPARATE"
    assert result["recognized_minutes"] == 180
    assert result["project_claimable_minutes"] == 0


def test_offsite_and_onsite_are_not_blindly_added():
    value = access(evidence(), (0, 540))
    value["exceptions"] = [
        {"exception_kind": "DIRECT_TO_SITE", "recognized_minutes": 480}
    ]
    result = _derive(value)
    assert result["recognized_minutes"] == 480
    assert "OVERLAPPING_WORK_EVIDENCE" in result["unresolved_codes"]
