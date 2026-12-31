"""Unit/component evidence only; authored contexts are not installed authority."""

from copy import deepcopy
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from nex_hr.app import create_hr_app
from nex_hr.monthly_attendance import (
    TOTAL_FIELDS,
    _jsonable,
    closed_month_semantic_hash,
    monthly_snapshot_semantic_hash,
)
from nex_hr.owner_authority_client import HrOwnerAuthorityError
from nex_hr.payroll_attendance import (
    AuthenticatedPayrollAttendanceReader,
    PayrollAttendanceError,
)
from nex_runtime.hr_authority_contracts import (
    HR_PAYROLL_ATTENDANCE_SCOPE,
    HrAttendanceContext,
    HrAttendanceContextQuery,
    HrRosterQuery,
    HrWorkforceQuery,
)
from nex_runtime.hr_payroll_attendance_contracts import (
    HrPayrollAttendanceQuery,
    HrPayrollAttendanceSummary,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from test_nex_hr_mybee_w80_ca00za9d1_authority_composition import (
    COMPANY,
    EMPLOYEE,
    NOW,
    TENANT,
    invoke,
    month_payload,
    wire_runtime,
)


def context(**updates):
    value = {
        "schema_version": "eos.hr-attendance-context.v1",
        "tenant_id": TENANT,
        "actor_subject_id": "payroll-reader",
        "scope_kind": "COMPANY",
        "action": HR_PAYROLL_ATTENDANCE_SCOPE,
        "company_id": COMPANY,
        "company_code": "UNIT",
        "company_name": "Unit company",
        "business_timezone": "Asia/Seoul",
        "employee_id": "PAYROLL",
        "display_name": "Unit payroll reader",
        "authorization": {
            "revision_hash": "sha256:" + "a" * 64,
            "company_authority_hash": "sha256:" + "b" * 64,
            "checked_at": NOW,
            "expires_at": NOW + timedelta(seconds=60),
        },
    }
    return HrAttendanceContext.model_validate({**value, **updates})


def query(**updates):
    return {
        **{k: v for k, v in month_payload().items() if k != "operation_id"},
        "employee_ref": EMPLOYEE,
        **updates,
    }


def closed_unit(row_updates=None):
    commands, _ = wire_runtime()
    commands.monthly.source.rows[0].update(row_updates or {})
    closed = invoke(commands, "month")
    store = commands.monthly.store
    calls = []

    def resolve(**values):
        calls.append(values)
        return context()

    reader = AuthenticatedPayrollAttendanceReader(
        SimpleNamespace(resolve_context=resolve), store, clock=lambda: NOW
    )
    return commands, closed, reader, calls


def prepare(reader, **updates):
    return reader.prepare(
        tenant_id=TENANT, actor_subject_id="payroll-reader", payload=query(**updates)
    )


def test_summary_is_minimal_deterministic_and_not_signed_delivery():
    commands, closed, reader, calls = closed_unit()
    source_before = deepcopy((reader.store.closes, reader.store.snapshots))
    first = prepare(reader)
    reader.owner_client.resolve_context = lambda **_: context(
        authorization={
            **context().authorization.model_dump(),
            "revision_hash": "sha256:" + "c" * 64,
        }
    )
    replay = prepare(reader, expected_snapshot_hash=first.summary.snapshot_hash)
    assert first.summary == replay.summary
    assert first.context.authorization != replay.context.authorization
    assert first.summary.close_id == closed["close_id"]
    assert first.summary.scheduled_regular_minutes == 480
    assert first.summary.recognized_regular_work_minutes == 480
    assert len(calls) == 1 and calls[0]["query"] == HrAttendanceContextQuery(
        scope_kind="COMPANY", action=HR_PAYROLL_ATTENDANCE_SCOPE
    )
    value = first.summary.model_dump(mode="json")
    assert HrPayrollAttendanceSummary.model_validate(value) == first.summary
    assert not {
        "project_claimable_minutes",
        "events",
        "authority_receipt",
        "signature",
        "attestation_jws",
        "display_name",
    }.intersection(value)
    assert source_before == (reader.store.closes, reader.store.snapshots)
    assert commands.monthly.store is reader.store


def test_frozen_legacy_close_and_snapshot_hashes_do_not_change():
    _, closed, reader, _ = closed_unit()
    snapshot = reader.store.snapshots[0]
    preview = {
        k: snapshot[k]
        for k in (
            "tenant_id",
            "company_id",
            "employee_ref",
            "period_start",
            "period_end",
            *TOTAL_FIELDS,
            "day_revision_set_hash",
            "completeness_state",
        )
    }
    legacy_preview = semantic_sha256_hash_ref(
        {"domain": "nex.hr.monthly-capacity-preview.v1", **_jsonable(preview)}
    )
    legacy_snapshot = semantic_sha256_hash_ref(
        {
            "domain": "nex.hr.monthly-capacity-snapshot.v1",
            **_jsonable(preview),
            "semantic_hash": legacy_preview,
            "close_id": closed["close_id"],
            "close_revision": closed["revision"],
        }
    )
    assert (
        legacy_snapshot
        == monthly_snapshot_semantic_hash(snapshot)
        == snapshot["semantic_hash"]
    )
    body = {
        k: v
        for k, v in closed.items()
        if k
        not in {
            "close_id",
            "operation_id",
            "recorded_at",
            "semantic_hash",
            "snapshots",
            "replayed",
        }
    }
    assert (
        semantic_sha256_hash_ref(
            {"domain": "nex.hr.attendance-period-close.v1", **_jsonable(body)}
        )
        == closed_month_semantic_hash(closed)
        == closed["semantic_hash"]
    )


def test_unpaid_is_classified_fact_not_payroll_money_or_disciplinary_absence():
    commands, _, reader, _ = closed_unit(
        {
            "unpaid_minutes": 30,
            "paid_leave_minutes": 60,
            "non_project_paid_minutes": 60,
            "project_claimable_minutes": 390,
        }
    )
    assert prepare(reader).summary.unpaid_classified_minutes == 30
    assert prepare(reader).summary.paid_leave_minutes == 60
    assert "salary" not in prepare(reader).summary.model_dump()
    assert commands.monthly.store is reader.store


@pytest.mark.parametrize(
    "field,value",
    [
        ("employee_ref", ""),
        ("employee_ref", " spaced "),
        ("employee_ref", 3),
        ("company_id", "not-uuid"),
        ("period_start", "2026-11-02"),
        ("period_end", "2026-11-29"),
        ("period_end", "2026-12-31"),
        ("expected_snapshot_hash", "sha256:invalid"),
        ("tenant_id", TENANT),
        ("authority_receipt", {}),
        ("scope_kind", "COMPANY"),
        ("action", HR_PAYROLL_ATTENDANCE_SCOPE),
        ("summary_hash", "sha256:" + "a" * 64),
        ("signature", "untrusted"),
    ],
)
def test_invalid_query_is_rejected_before_authority_or_storage(field, value):
    _, _, reader, calls = closed_unit()
    with pytest.raises(PayrollAttendanceError) as error:
        prepare(reader, **{field: value})
    assert error.value.status_code == 422 and not calls


@pytest.mark.parametrize(
    "actor,tenant",
    [
        (None, TENANT),
        ("", TENANT),
        (" x ", TENANT),
        ("x" * 129, TENANT),
        ("payroll-reader", None),
        ("payroll-reader", ""),
    ],
)
def test_authenticated_actor_is_never_inferred_from_input(actor, tenant):
    _, _, reader, calls = closed_unit()
    with pytest.raises(PayrollAttendanceError) as error:
        reader.prepare(tenant_id=tenant, actor_subject_id=actor, payload=query())
    assert error.value.status_code == 403 and not calls


@pytest.mark.parametrize(
    "changes",
    [
        {"tenant_id": "foreign"},
        {"actor_subject_id": "other"},
        {"company_id": uuid4()},
        {"scope_kind": "TEAM"},
        {"action": "hr:attendance:review"},
    ],
)
def test_current_context_cannot_be_substituted_by_company_history_or_role(changes):
    _, _, reader, _ = closed_unit()
    reader.owner_client.resolve_context = lambda **_: context(**changes)
    reader.store = SimpleNamespace(
        get_snapshot_basis=lambda *_: pytest.fail("Unauthorized storage read")
    )
    with pytest.raises(PayrollAttendanceError) as error:
        prepare(reader)
    assert error.value.status_code == 403


@pytest.mark.parametrize(
    "case", ["expired", "future", "long", "naive_clock", "invalid_clock", "during_read"]
)
def test_current_authority_is_fresh_before_and_after_storage(case):
    _, _, reader, _ = closed_unit()
    auth = context().authorization.model_dump()
    if case == "expired":
        auth.update(checked_at=NOW - timedelta(seconds=60), expires_at=NOW)
    elif case == "future":
        auth.update(
            checked_at=NOW + timedelta(seconds=6),
            expires_at=NOW + timedelta(seconds=60),
        )
    elif case == "long":
        auth["expires_at"] = NOW + timedelta(seconds=61)
    elif case == "naive_clock":
        reader.clock = lambda: NOW.replace(tzinfo=None)
    elif case == "invalid_clock":
        reader.clock = lambda: None
    else:
        store = reader.store

        def read(*args):
            reader.clock = lambda: NOW + timedelta(seconds=60)
            return store.get_snapshot_basis(*args)

        reader.store = SimpleNamespace(get_snapshot_basis=read)
    reader.owner_client.resolve_context = lambda **_: context(authorization=auth)
    with pytest.raises(PayrollAttendanceError) as error:
        prepare(reader)
    assert error.value.status_code == (503 if case.endswith("clock") else 403)


@pytest.mark.parametrize("status", [403, 404, 409, 502, 503])
def test_owner_denial_is_not_cached_success_or_unavailability(status):
    _, _, reader, _ = closed_unit()
    prepare(reader)

    def fail(**_):
        raise HrOwnerAuthorityError("owner.denied", "sensitive owner detail", status)

    reader.owner_client.resolve_context = fail
    with pytest.raises(PayrollAttendanceError) as error:
        prepare(reader)
    assert error.value.status_code == (403 if status == 403 else 503)
    assert "sensitive" not in str(error.value)


def test_malformed_owner_and_storage_failure_are_unavailable_not_empty_results():
    _, _, reader, _ = closed_unit()
    owner = reader.owner_client
    reader.owner_client = SimpleNamespace(resolve_context=lambda **_: {})
    with pytest.raises(PayrollAttendanceError) as error:
        prepare(reader)
    assert error.value.code == "HR_PAYROLL_AUTHORITY_INVALID"
    reader.owner_client = owner

    def fail(*_):
        raise SQLAlchemyError("private storage configuration")

    reader.store = SimpleNamespace(get_snapshot_basis=fail)
    with pytest.raises(PayrollAttendanceError) as error:
        prepare(reader)
    assert error.value.status_code == 503 and "private storage" not in str(error.value)


@pytest.mark.parametrize(
    "where,field,value",
    [
        ("close", "tenant_id", "foreign"),
        ("close", "company_id", str(uuid4())),
        ("snapshot", "period_start", "2026-10-01"),
        ("snapshot", "employee_ref", "other"),
        ("snapshot", "close_id", "other"),
        ("snapshot", "close_revision", True),
        ("snapshot", "close_revision", 3),
        ("close", "revision", 0),
        ("close", "revision", True),
        ("close", "unresolved_count", True),
        ("close", "unresolved_count", 1),
        ("close", "employee_count", 0),
        ("close", "employee_count", True),
        ("snapshot", "completeness_state", "UNRESOLVED"),
        ("snapshot", "unresolved_minutes", 1),
        ("close", "unresolved_minutes", 1),
        ("snapshot", "recognized_regular_work_minutes", -1),
        ("snapshot", "paid_leave_minutes", True),
        ("close", "paid_leave_minutes", 1.5),
        ("close", "roster_hash", "invalid"),
        ("snapshot", "semantic_hash", "sha256:" + "f" * 64),
        ("close", "semantic_hash", "sha256:" + "f" * 64),
        ("snapshot", "snapshot_id", ""),
    ],
)
def test_corrupt_or_mismatched_storage_cannot_become_payroll_facts(where, field, value):
    _, _, reader, _ = closed_unit()
    basis = reader.store.get_snapshot_basis(
        TENANT,
        str(COMPANY),
        EMPLOYEE,
        **{
            k: HrPayrollAttendanceQuery.model_validate(query()).model_dump()[k]
            for k in ("period_start", "period_end")
        },
    )
    basis[where][field] = value
    reader.store = SimpleNamespace(get_snapshot_basis=lambda *_: deepcopy(basis))
    with pytest.raises(PayrollAttendanceError) as error:
        prepare(reader)
    assert error.value.status_code == 409


def test_missing_reopened_and_expected_source_mismatch_have_distinct_failures():
    commands, closed, reader, _ = closed_unit()
    with pytest.raises(PayrollAttendanceError) as error:
        prepare(reader, employee_ref="missing")
    assert error.value.status_code == 404
    with pytest.raises(PayrollAttendanceError) as error:
        prepare(reader, expected_snapshot_hash="sha256:" + "f" * 64)
    assert error.value.code == "HR_PAYROLL_SNAPSHOT_CHANGED"
    commands.month(
        "reopen",
        tenant_id=TENANT,
        actor_subject_id="actor",
        payload={
            **month_payload(),
            "operation_id": "reopen-unit-payroll",
            "reason": "Correction",
            "expected_close_id": closed["close_id"],
        },
    )
    with pytest.raises(PayrollAttendanceError) as error:
        prepare(reader)
    assert error.value.code == "HR_PAYROLL_PERIOD_NOT_CLOSED"
    reader.store.closes.clear()
    assert (
        reader.store.get_snapshot_basis(
            TENANT, str(COMPANY), EMPLOYEE, NOW.date(), NOW.date()
        )
        is None
    )
    with pytest.raises(PayrollAttendanceError) as error:
        prepare(reader)
    assert error.value.status_code == 404
    reader.store = SimpleNamespace(get_snapshot_basis=lambda *_: {})
    with pytest.raises(PayrollAttendanceError) as error:
        prepare(reader)
    assert error.value.status_code == 409


@pytest.mark.parametrize(
    "field,value",
    [
        ("paid_leave_minutes", True),
        ("paid_leave_minutes", -1),
        ("paid_leave_minutes", 1.0),
        ("close_revision", True),
        ("unresolved_minutes", True),
        ("unresolved_minutes", 1),
        ("completeness_state", "UNRESOLVED"),
        ("recognized_regular_work_minutes", 123),
        ("project_claimable_minutes", 480),
        ("summary_hash", "sha256:" + "f" * 64),
    ],
)
def test_typed_summary_rejects_tampering_unknown_fields_and_numeric_coercion(
    field, value
):
    _, _, reader, _ = closed_unit()
    original = prepare(reader).summary.model_dump(mode="json")
    with pytest.raises(ValidationError):
        HrPayrollAttendanceSummary.model_validate({**original, field: value})


def test_payroll_context_action_does_not_grant_roster_or_workforce_access():
    assert HrAttendanceContextQuery(
        scope_kind="COMPANY", action=HR_PAYROLL_ATTENDANCE_SCOPE
    )
    for scope in ("SELF", "TEAM"):
        with pytest.raises(ValidationError):
            HrAttendanceContextQuery(
                scope_kind=scope, action=HR_PAYROLL_ATTENDANCE_SCOPE
            )
    for model, dates in (
        (HrRosterQuery, {"period_start": "2026-11-01", "period_end": "2026-11-30"}),
        (HrWorkforceQuery, {"business_date": "2026-11-01"}),
    ):
        with pytest.raises(ValidationError):
            model(
                company_id=COMPANY,
                employee_ref=EMPLOYEE,
                scope_kind="COMPANY",
                action=HR_PAYROLL_ATTENDANCE_SCOPE,
                **dates,
            )


@pytest.mark.parametrize(
    "field,value",
    [
        ("period_start", 0),
        ("period_start", "20261101"),
        ("period_end", NOW),
        ("period_start", "invalid"),
    ],
)
def test_calendar_dates_do_not_coerce_timestamps_or_non_iso_values(field, value):
    with pytest.raises(ValidationError):
        HrPayrollAttendanceQuery.model_validate(query(**{field: value}))


def test_full_calendar_month_includes_leap_year_and_date_object_roundtrip():
    leap = HrPayrollAttendanceQuery.model_validate(
        query(period_start="2024-02-01", period_end="2024-02-29")
    )
    assert HrPayrollAttendanceQuery.model_validate(leap.model_dump()) == leap
    with pytest.raises(ValidationError):
        HrPayrollAttendanceQuery.model_validate(
            query(period_start="2024-02-01", period_end="2024-02-28")
        )


def test_no_unsigned_payroll_http_success_is_registered():
    app = create_hr_app(environ={})
    assert app.state.hr_payroll_attendance_reader is None
    # P.2 admits the route but never an unsigned success when trust is absent.
    from nex_runtime import issue_mock_service_token
    token = issue_mock_service_token(service_id="nex-ae-api", audience="nex-hr",
        scopes=("service:call", HR_PAYROLL_ATTENDANCE_SCOPE)).access_token
    assert TestClient(app).post("/internal/v1/payroll-attendance:resolve", json=query(), headers={
        "Authorization": "Bearer " + token, "X-NeX-Payroll-Nonce": "n" * 32,
    }).status_code == 503
