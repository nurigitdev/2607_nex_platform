"""Unit owner inputs only; installed acceptance must use real signed services."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from nex_hr.app import create_hr_app
from nex_hr.attendance_events import (
    AttendanceEventService,
    InMemoryAttendanceEventStore,
)
from nex_hr.owner_authority_client import HrOwnerAuthorityError
from nex_hr.setup_authority import AuthenticatedHrSetupCommands, HrSetupError
from nex_hr.work_authority import (
    HrWorkAuthorityError,
    InMemoryWorkAuthorityStore,
    WorkAuthorityService,
)
from nex_runtime import issue_mock_service_token
from nex_runtime.hr_authority_contracts import (
    HrAttendanceContext,
    HrRosterAuthority,
    hr_authority_query_hash,
)
from nex_runtime.hr_setup_contracts import HR_SETUP_ACTIONS
from sqlalchemy.exc import SQLAlchemyError

NOW = datetime(2026, 12, 27, 9, tzinfo=UTC)


def setup_commands(tenant="T100"):
    company = str(uuid4())
    owner = SimpleNamespace(
        denied=False, changed=False, history_complete=True, calls=[]
    )

    def context(**kwargs):
        owner.calls.append(kwargs)
        if owner.denied:
            raise HrOwnerAuthorityError("HR_CURRENT_SCOPE_DENIED", "denied", 403)
        return HrAttendanceContext(
            schema_version="eos.hr-attendance-context.v1",
            tenant_id=kwargs["tenant_id"],
            actor_subject_id=kwargs["actor_subject_id"],
            scope_kind="COMPANY",
            action=kwargs["query"].action,
            company_id=company,
            company_code="COMP",
            company_name="Unit company",
            business_timezone="Asia/Seoul",
            employee_id="HR001",
            display_name="Operator",
            authorization={
                "revision_hash": "sha256:" + "a" * 64,
                "company_authority_hash": "sha256:" + "b" * 64,
                "checked_at": NOW,
                "expires_at": NOW + timedelta(seconds=60),
            },
        )

    def workforce(**kwargs):
        value = context(**kwargs)
        query = kwargs["query"].roster_query()
        return HrRosterAuthority(
            schema_version="eos.hr-workforce-authority.v1",
            tenant_id=kwargs["tenant_id"],
            actor_subject_id=kwargs["actor_subject_id"],
            company_id=company,
            scope_kind=query.scope_kind,
            action=query.action,
            period_start=query.period_start,
            period_end=query.period_end,
            query_hash=hr_authority_query_hash(
                kwargs["tenant_id"], kwargs["actor_subject_id"], query
            ),
            source_hash="sha256:" + "e" * 64,
            business_timezone=value.business_timezone,
            observed_until=NOW,
            history_complete=owner.history_complete,
            period_complete=False,
            authorization=value.authorization.model_copy(
                update={"revision_hash": "sha256:" + "c" * 64}
            )
            if owner.changed
            else value.authorization,
            page=1,
            page_size=50,
            total_count=1,
            has_next=False,
            items=[
                {
                    "employee_ref": query.employee_ref,
                    "employee_id": "EMP001",
                    "profile_version": 1,
                    "intervals": [
                        {
                            "org_unit_id": str(uuid4()),
                            "membership_id": str(uuid4()),
                            "source_version": 1,
                            "interval_start": NOW - timedelta(seconds=10),
                            "interval_end": NOW,
                            "source_event_hash": "sha256:" + "f" * 64,
                        }
                    ],
                }
            ],
        )

    owner.resolve_context, owner.resolve_workforce = context, workforce
    work = WorkAuthorityService(InMemoryWorkAuthorityStore())
    events = AttendanceEventService(InMemoryAttendanceEventStore(), clock=lambda: NOW)
    commands = AuthenticatedHrSetupCommands(owner, work, events, clock=lambda: NOW)
    return commands, owner, company


def command_payloads(company):
    common = {"operation_id": str(uuid4()), "company_id": company}
    return {
        "HR.WORK_CALENDAR.RELEASE": {
            **common,
            "calendar_year": 2026,
            "revision": 1,
            "effective_from": "2026-12-01",
            "effective_until": "2026-12-31",
            "days": [
                {
                    "calendar_date": "2026-12-26",
                    "day_kind": "WORKDAY",
                    "required_minutes": 480,
                },
                {
                    "calendar_date": "2026-12-25",
                    "day_kind": "PUBLIC_HOLIDAY",
                    "required_minutes": 0,
                },
            ],
        },
        "HR.WORK_SCHEDULE.RELEASE": {
            **common,
            "policy_code": "STANDARD",
            "revision": 1,
            "schedule_kind": "STANDARD",
            "required_minutes": 480,
            "start_time": "09:00",
            "end_time": "18:00",
            "break_minutes": 60,
            "effective_from": "2026-12-01",
        },
        "HR.ATTENDANCE_SOURCE.REGISTER": {
            **common,
            "source_system": "ACCESS_GATE",
            "caller_service_id": "nex-ae-api",
        },
    }


def execute(commands, operation, payload, tenant="T100", actor="operator"):
    return commands.execute(
        operation, tenant_id=tenant, actor_subject_id=actor, payload=payload
    )


def seeded_commands(tenant="T100"):
    commands, owner, company = setup_commands(tenant)
    payloads = command_payloads(company)
    policy = execute(
        commands,
        "HR.WORK_SCHEDULE.RELEASE",
        payloads["HR.WORK_SCHEDULE.RELEASE"],
        tenant,
    )
    source = execute(
        commands,
        "HR.ATTENDANCE_SOURCE.REGISTER",
        payloads["HR.ATTENDANCE_SOURCE.REGISTER"],
        tenant,
    )
    payloads.update(
        {
            "HR.WORK_SCHEDULE.ASSIGN": {
                "operation_id": str(uuid4()),
                "company_id": company,
                "employee_ref": "employee",
                "policy_id": policy["entity_id"],
                "effective_from": "2026-12-01",
            },
            "HR.ATTENDANCE_SOURCE.MAP_IDENTITY": {
                "operation_id": str(uuid4()),
                "company_id": company,
                "employee_ref": "employee",
                "source_id": source["entity_id"],
                "external_subject_ref": "badge",
                "effective_from": "2026-12-01T00:00:00Z",
            },
            "HR.ATTENDANCE_EVENT.INGEST": {
                "operation_id": str(uuid4()),
                "company_id": company,
                "source_id": source["entity_id"],
                "source_event_id": "access-1",
                "external_subject_ref": "badge",
                "event_type": "ACCESS_IN",
                "occurred_at": (NOW - timedelta(hours=1)).isoformat(),
                "source_digest": "sha256:" + "d" * 64,
            },
        }
    )
    execute(
        commands,
        "HR.ATTENDANCE_SOURCE.MAP_IDENTITY",
        payloads["HR.ATTENDANCE_SOURCE.MAP_IDENTITY"],
        tenant,
    )
    return commands, owner, payloads


@pytest.mark.parametrize("tenant", ["T100", "T200"])
@pytest.mark.parametrize("operation", list(HR_SETUP_ACTIONS))
def test_all_setup_commands_are_owner_bound_replayable_and_not_approval_proofs(
    tenant, operation
):
    commands, owner, payloads = seeded_commands(tenant)
    result = execute(commands, operation, payloads[operation], tenant)
    replay = execute(commands, operation, payloads[operation], tenant)
    assert result["entity_id"] == replay["entity_id"] and replay["replayed"]
    assert result["tenant_id"] == tenant and result["actor_subject_id"] == "operator"
    assert result["admission_state"] == "APPLIED"
    assert result["canonical_operation_id"] == operation
    assert owner.calls[-1]["query"].action == HR_SETUP_ACTIONS[operation]
    for row in commands.work.store.policies:
        assert row["approval_proof_ref"].startswith("hr-admin-command:sha256:")
    owner.denied = True
    with pytest.raises(HrSetupError) as error:
        execute(commands, operation, payloads[operation], tenant)
    assert error.value.status_code == 403


@pytest.mark.parametrize(
    "field,value",
    [
        ("tenant_id", "other"),
        ("actor_subject_id", "forged"),
        ("approval_proof_ref", "fake"),
        ("authority_receipt", {}),
        ("policy_hash", "sha256:" + "0" * 64),
    ],
)
def test_authority_injection_is_rejected_before_owner_call(field, value):
    commands, owner, company = setup_commands()
    payload = command_payloads(company)["HR.WORK_CALENDAR.RELEASE"]
    with pytest.raises(HrSetupError) as error:
        execute(commands, "HR.WORK_CALENDAR.RELEASE", {**payload, field: value})
    assert (
        error.value.status_code == 422
        and not owner.calls
        and not commands.work.store.calendars
    )


@pytest.mark.parametrize("operation", list(HR_SETUP_ACTIONS))
def test_other_company_is_denied_for_every_operation(operation):
    commands, _owner, payloads = seeded_commands()
    with pytest.raises(HrSetupError) as error:
        execute(
            commands, operation, {**payloads[operation], "company_id": str(uuid4())}
        )
    assert error.value.code == "HR_SETUP_COMPANY_DENIED"


@pytest.mark.parametrize(
    "actor,tenant",
    [(None, "T100"), ("operator", None), (" ", "T100"), ("operator", " T100")],
)
def test_missing_actor_context_is_not_component_authority(actor, tenant):
    commands, owner, company = setup_commands()
    with pytest.raises(HrSetupError) as error:
        execute(
            commands,
            "HR.WORK_CALENDAR.RELEASE",
            command_payloads(company)["HR.WORK_CALENDAR.RELEASE"],
            tenant,
            actor,
        )
    assert error.value.status_code == 403 and not owner.calls


def test_employee_authority_must_have_same_current_oa_revision():
    commands, owner, payloads = seeded_commands()
    owner.changed = True
    with pytest.raises(HrSetupError) as error:
        execute(
            commands, "HR.WORK_SCHEDULE.ASSIGN", payloads["HR.WORK_SCHEDULE.ASSIGN"]
        )
    assert (
        error.value.code == "HR_SETUP_EMPLOYEE_DENIED"
        and not commands.work.store.assignments
    )


@pytest.mark.parametrize("complete", [False, True])
def test_current_point_allows_setup_without_certifying_full_day_history(complete):
    commands, owner, payloads = seeded_commands()
    owner.history_complete = complete
    payload = payloads["HR.WORK_SCHEDULE.ASSIGN"]
    first = execute(commands, "HR.WORK_SCHEDULE.ASSIGN", payload)
    replay = execute(commands, "HR.WORK_SCHEDULE.ASSIGN", payload)
    assert replay["replayed"] and replay["entity_id"] == first["entity_id"]
    query = owner.calls[-1]
    receipt = owner.resolve_workforce(**query)
    assert receipt.history_complete is complete and not receipt.period_complete


@pytest.mark.parametrize(
    "change",
    [
        "different_check",
        "future",
        "old",
        "expired",
        "long",
        "empty",
        "wrong_employee",
        "ended",
        "no_intervals",
        "starts_at_point",
    ],
)
def test_employee_setup_rejects_invalid_point_evidence_before_mutation(change):
    commands, owner, payloads = seeded_commands()
    native = owner.resolve_workforce

    def resolve(**kwargs):
        value = native(**kwargs)
        point = value.observed_until
        auth = value.authorization
        item = value.items[0]
        if change == "different_check":
            return value.model_copy(
                update={"observed_until": point - timedelta(seconds=1)}
            )
        if change in {"future", "old"}:
            point += timedelta(seconds=6 if change == "future" else -60)
            return value.model_copy(
                update={
                    "observed_until": point,
                    "authorization": auth.model_copy(update={"checked_at": point}),
                }
            )
        if change in {"expired", "long"}:
            return value.model_copy(
                update={
                    "authorization": auth.model_copy(
                        update={
                            "expires_at": NOW
                            if change == "expired"
                            else NOW + timedelta(seconds=61)
                        }
                    )
                }
            )
        if change == "empty":
            return value.model_copy(update={"items": []})
        if change == "wrong_employee":
            item = item.model_copy(update={"employee_ref": "someone-else"})
        else:
            interval = item.intervals[0].model_copy(
                update={
                    "ended": {"interval_end": point - timedelta(seconds=1)},
                    "no_intervals": {},
                    "starts_at_point": {"interval_start": point},
                }[change]
            )
            item = item.model_copy(
                update={"intervals": [] if change == "no_intervals" else [interval]}
            )
        return value.model_copy(update={"items": [item]})

    owner.resolve_workforce = resolve
    with pytest.raises(HrSetupError) as error:
        execute(
            commands, "HR.WORK_SCHEDULE.ASSIGN", payloads["HR.WORK_SCHEDULE.ASSIGN"]
        )
    assert error.value.code == "HR_SETUP_EMPLOYEE_DENIED"
    assert not commands.work.store.assignments


def test_employee_setup_does_not_cross_company_local_midnight(monkeypatch):
    monkeypatch.setitem(
        globals(), "NOW", datetime(2026, 12, 27, 14, 59, 59, tzinfo=UTC)
    )
    commands, owner, payloads = seeded_commands()
    native = owner.resolve_workforce

    def resolve(**kwargs):
        value = native(**kwargs)
        point = NOW + timedelta(seconds=2)
        return value.model_copy(
            update={
                "observed_until": point,
                "authorization": value.authorization.model_copy(
                    update={"checked_at": point}
                ),
            }
        )

    owner.resolve_workforce = resolve
    with pytest.raises(HrSetupError) as error:
        execute(
            commands, "HR.WORK_SCHEDULE.ASSIGN", payloads["HR.WORK_SCHEDULE.ASSIGN"]
        )
    assert error.value.code == "HR_SETUP_EMPLOYEE_DENIED"
    assert not commands.work.store.assignments


@pytest.mark.parametrize(
    "change", ["stale", "future", "long", "actor", "action", "scope", "tenant"]
)
def test_current_context_is_fresh_and_exactly_bound(change):
    commands, owner, company = setup_commands()
    native = owner.resolve_context

    def resolve(**kwargs):
        value = native(**kwargs)
        if change in {"stale", "future", "long"}:
            auth = value.authorization.model_copy(
                update={
                    "stale": {"expires_at": NOW},
                    "future": {"checked_at": NOW + timedelta(seconds=6)},
                    "long": {"expires_at": NOW + timedelta(seconds=61)},
                }[change]
            )
            return value.model_copy(update={"authorization": auth})
        return value.model_copy(
            update={
                "actor": {"actor_subject_id": "other"},
                "action": {"action": "other"},
                "scope": {"scope_kind": "SELF"},
                "tenant": {"tenant_id": "other"},
            }[change]
        )

    owner.resolve_context = resolve
    with pytest.raises(HrSetupError):
        execute(
            commands,
            "HR.WORK_CALENDAR.RELEASE",
            command_payloads(company)["HR.WORK_CALENDAR.RELEASE"],
        )
    assert not commands.work.store.calendars


def test_expiry_before_commit_and_unavailable_persistence_fail_closed():
    commands, _, company = setup_commands()
    payload = command_payloads(company)["HR.WORK_CALENDAR.RELEASE"]
    times = iter((NOW, NOW + timedelta(seconds=60)))
    commands.clock = lambda: next(times)
    with pytest.raises(HrSetupError, match="expired"):
        execute(commands, "HR.WORK_CALENDAR.RELEASE", payload)
    commands.clock = lambda: NOW

    def unavailable(*args):
        raise SQLAlchemyError("private database details")

    commands.work.store.put_calendar = unavailable
    with pytest.raises(HrSetupError) as error:
        execute(commands, "HR.WORK_CALENDAR.RELEASE", payload)
    assert error.value.status_code == 503 and "private" not in str(error.value)


def test_source_identity_and_quarantine_are_not_silently_admitted():
    commands, _, payloads = seeded_commands()
    register = payloads["HR.ATTENDANCE_SOURCE.REGISTER"]
    with pytest.raises(HrSetupError, match="registered"):
        execute(
            commands,
            "HR.ATTENDANCE_SOURCE.REGISTER",
            {**register, "caller_service_id": "unregistered"},
        )
    event = payloads["HR.ATTENDANCE_EVENT.INGEST"]
    with pytest.raises(HrSetupError) as error:
        execute(
            commands, "HR.ATTENDANCE_EVENT.INGEST", {**event, "source_id": str(uuid4())}
        )
    assert error.value.status_code == 403
    result = execute(
        commands,
        "HR.ATTENDANCE_EVENT.INGEST",
        {**event, "external_subject_ref": "unmapped"},
    )
    assert (
        result["admission_state"] == "QUARANTINED" and not commands.events.store.events
    )


def test_changed_payload_or_requester_replay_does_not_overwrite_history():
    commands, _, company = setup_commands()
    payload = command_payloads(company)["HR.WORK_CALENDAR.RELEASE"]
    first = execute(commands, "HR.WORK_CALENDAR.RELEASE", payload)
    assert (
        execute(
            commands,
            "HR.WORK_CALENDAR.RELEASE",
            {**payload, "days": payload["days"][::-1]},
        )["entity_id"]
        == first["entity_id"]
    )
    for changed, actor in (
        ({**payload, "revision": 2}, "operator"),
        (payload, "other-operator"),
    ):
        with pytest.raises(HrWorkAuthorityError) as error:
            execute(commands, "HR.WORK_CALENDAR.RELEASE", changed, actor=actor)
        assert error.value.status_code == 409
    assert len(commands.work.store.calendars) == 1


def test_internal_api_requires_actor_and_installed_setup_dependency():
    commands, _, company = setup_commands()
    app = create_hr_app(environ={})
    app.state.hr_work_authority_service = commands.work
    app.state.hr_attendance_event_service = commands.events
    token = issue_mock_service_token(
        service_id="nex-ae-api",
        audience="nex-hr",
        scopes=("service:call", *set(HR_SETUP_ACTIONS.values())),
    ).access_token
    headers = {
        "Authorization": "Bearer " + token,
        "X-NeX-Tenant-Id": "T100",
        "X-NeX-Subject-Id": "operator",
    }
    api = TestClient(app)
    payload = command_payloads(company)["HR.WORK_CALENDAR.RELEASE"]
    assert (
        api.post(
            "/internal/v1/work-calendars/releases", headers=headers, json=payload
        ).status_code
        == 503
    )
    app.state.hr_authenticated_setup_commands = commands
    response = api.post(
        "/internal/v1/work-calendars/releases", headers=headers, json=payload
    )
    assert (
        response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    )
    assert (
        api.post(
            "/internal/v1/work-calendars/releases",
            headers={"Authorization": headers["Authorization"]},
            json=payload,
        ).status_code
        == 403
    )
