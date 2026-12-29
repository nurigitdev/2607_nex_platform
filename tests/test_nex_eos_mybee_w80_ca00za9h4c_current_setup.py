"""Real current OA/EOS and HR components; transport bridge, not installed proof."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx
import pytest
from nex_eos import OrganizationMembershipInput, OrgUnitInput
from nex_eos.employee_directory import (
    EmployeeProfileInput,
    SqlAlchemyEosEmployeeDirectoryRepository,
)
from nex_eos.legal_entities import LegalEntityInput, SqlAlchemyEosLegalEntityRepository
from nex_hr.attendance_events import (
    AttendanceEventService,
    InMemoryAttendanceEventStore,
)
from nex_hr.owner_authority_client import (
    HrOwnerAuthorityError,
    HttpEosHrAuthorityClient,
)
from nex_hr.setup_authority import AuthenticatedHrSetupCommands, HrSetupError
from nex_hr.work_authority import InMemoryWorkAuthorityStore, WorkAuthorityService
from nex_runtime import issue_mock_service_token
from nex_runtime.hr_authority_contracts import (
    HR_WORKFORCE_SERVICE_SCOPE,
    HrWorkforceQuery,
)
from test_nex_eos_mybee_w80_ca00za9h3_history_resolution import (
    approve_source,
    historical_input,
    history_runtime,
)


@pytest.fixture
def current_owner():
    runtime = history_runtime()
    runtime.point = datetime.now(UTC)
    runtime.workforce._clock = lambda: runtime.point
    token = issue_mock_service_token(
        service_id="nex-hr",
        audience="nex-eos",
        scopes=("service:call", HR_WORKFORCE_SERVICE_SCOPE),
    )

    def send(request):
        response = runtime.eos.request(
            request.method,
            request.url.path,
            content=request.content,
            headers=dict(request.headers),
        )
        return httpx.Response(response.status_code, json=response.json())

    runtime.hr_client = HttpEosHrAuthorityClient(
        "http://eos.component",
        token.access_token,
        transport=httpx.MockTransport(send),
        clock=lambda: runtime.point,
    )
    runtime.setup = AuthenticatedHrSetupCommands(
        runtime.hr_client,
        WorkAuthorityService(InMemoryWorkAuthorityStore()),
        AttendanceEventService(InMemoryAttendanceEventStore()),
        clock=lambda: runtime.point,
    )
    try:
        yield runtime
    finally:
        runtime.engine.dispose()


def target(runtime, *, status="ACTIVE", ended=False, moved=False):
    subject = "target-" + uuid4().hex[:8]
    SqlAlchemyEosEmployeeDirectoryRepository(runtime.sessions).create_or_replay(
        EmployeeProfileInput(
            runtime.tenant,
            subject,
            "E-" + subject,
            "New employee",
            runtime.root,
            "EMPLOYEE",
            subject + "@example.test",
            "010-0000-0000",
            status=status,
        )
    )
    start = runtime.point - timedelta(days=1)
    membership = runtime.org.assign_membership(
        OrganizationMembershipInput(
            runtime.tenant,
            str(uuid4()),
            runtime.root,
            {"type": "oa.user", "id": subject},
            start,
        )
    )
    if ended or moved:
        runtime.org.transition_membership(
            tenant_id=runtime.tenant,
            org_membership_id=membership["org_membership_id"],
            expected_version=membership["version"],
            status="INACTIVE",
        )
    if moved:
        root, company = str(uuid4()), str(uuid4())
        code = "ALT-" + subject
        runtime.org.create_org_unit(
            OrgUnitInput(
                runtime.tenant,
                root,
                code,
                "Other company",
                "COMPANY",
                start,
            )
        )
        SqlAlchemyEosLegalEntityRepository(runtime.sessions).create_legal_entity(
            LegalEntityInput(
                runtime.tenant,
                company,
                code,
                "Other company",
                "KRW",
                "KRW",
                "Asia/Seoul",
                start.date(),
            )
        )
        runtime.org.assign_membership(
            OrganizationMembershipInput(
                runtime.tenant,
                str(uuid4()),
                root,
                {"type": "oa.user", "id": subject},
                datetime.now(UTC),
            )
        )
    runtime.point = datetime.now(UTC)
    return subject


def query(runtime, subject, *, action="hr:work-schedule:write", date=None):
    return HrWorkforceQuery(
        company_id=runtime.company,
        scope_kind="COMPANY",
        action=action,
        business_date=date or runtime.point.astimezone(ZoneInfo("Asia/Seoul")).date(),
        employee_ref=subject,
    )


def read(runtime, selector, **kwargs):
    return runtime.hr_client.resolve_workforce(
        tenant_id=runtime.tenant,
        actor_subject_id="custodian",
        query=selector,
        **kwargs,
    )


def assign(runtime, subject):
    common = {"company_id": runtime.company, "effective_from": "2026-01-01"}
    policy = runtime.setup.execute(
        "HR.WORK_SCHEDULE.RELEASE",
        tenant_id=runtime.tenant,
        actor_subject_id="custodian",
        payload={
            **common,
            "operation_id": str(uuid4()),
            "policy_code": "FLEX-A",
            "revision": 1,
            "schedule_kind": "STANDARD",
            "required_minutes": 480,
            "start_time": "09:00",
            "end_time": "18:00",
            "break_minutes": 60,
        },
    )
    payload = {
        **common,
        "operation_id": str(uuid4()),
        "employee_ref": subject,
        "policy_id": policy["entity_id"],
    }
    return payload, runtime.setup.execute(
        "HR.WORK_SCHEDULE.ASSIGN",
        tenant_id=runtime.tenant,
        actor_subject_id="custodian",
        payload=payload,
    )


def test_new_employee_setup_uses_real_current_point_not_whole_day(current_owner):
    runtime = current_owner
    subject = target(runtime)
    receipt = read(runtime, query(runtime, subject), require_complete=False)
    assert receipt.history_complete is False and receipt.period_complete is False
    assert receipt.observed_until == receipt.authorization.checked_at == runtime.point
    assert receipt.items[0].intervals[-1].interval_end == runtime.point
    payload, result = assign(runtime, subject)
    restarted = AuthenticatedHrSetupCommands(
        runtime.hr_client,
        runtime.setup.work,
        runtime.setup.events,
        clock=lambda: runtime.point,
    )
    replay = restarted.execute(
        "HR.WORK_SCHEDULE.ASSIGN",
        tenant_id=runtime.tenant,
        actor_subject_id="custodian",
        payload=payload,
    )
    assert replay["entity_id"] == result["entity_id"] and replay["replayed"]
    assert len(runtime.setup.work.store.assignments) == 1
    with pytest.raises(HrOwnerAuthorityError) as incomplete:
        read(runtime, query(runtime, subject, action="hr:attendance-period:close"))
    assert incomplete.value.code == "HR_AUTHORITY_INCOMPLETE"


@pytest.mark.parametrize(
    "action", ["hr:work-schedule:write", "hr:attendance-source:write",
               "hr:leave-entitlement:issue", "hr:leave-entitlement:adjust"]
)
@pytest.mark.parametrize("state", ["ended", "moved", "suspended"])
def test_old_membership_never_authorizes_current_setup(current_owner, action, state):
    runtime = current_owner
    subject = target(
        runtime,
        ended=state == "ended",
        moved=state == "moved",
        status="SUSPENDED" if state == "suspended" else "ACTIVE",
    )
    historical = read(
        runtime,
        query(runtime, subject, action="hr:attendance:review"),
        require_complete=False,
    )
    assert historical.items[0].employee_ref == subject
    with pytest.raises(HrOwnerAuthorityError) as denied:
        read(runtime, query(runtime, subject, action=action), require_complete=False)
    assert denied.value.status_code in {403, 409}
    assert not runtime.setup.work.store.assignments


def test_approved_past_source_does_not_revive_native_current_membership(current_owner):
    runtime = current_owner
    subject = target(runtime, ended=True)
    source, selector = historical_input(runtime, population=(subject,))
    approve_source(runtime, source)
    runtime.point = datetime.now(UTC)
    historical = read(
        runtime,
        query(
            runtime,
            subject,
            action="hr:attendance:review",
            date=selector.period_start,
        ),
    )
    assert historical.schema_version == "eos.hr-workforce-authority.v2"
    assert historical.history_complete and historical.period_complete
    with pytest.raises(HrOwnerAuthorityError):
        read(
            runtime,
            query(
                runtime,
                subject,
                date=selector.period_start,
            ),
            require_complete=False,
        )


def test_current_oa_revocation_and_other_tenant_refuse_setup_replay(current_owner):
    runtime = current_owner
    subject = target(runtime)
    payload, _ = assign(runtime, subject)
    membership = runtime.memberships.get_membership(
        tenant_id=runtime.tenant,
        subject_id="custodian",
    )["membership"]
    runtime.memberships.replace_authority(
        tenant_id=runtime.tenant,
        subject_id="custodian",
        payload={
            "expected_revision": membership["revision"],
            "roles": membership["roles"],
            "scopes": [
                s for s in membership["scopes"] if s != "hr:work-schedule:write"
            ],
        },
    )
    for tenant in (runtime.tenant, "OTHER"):
        with pytest.raises(HrSetupError) as denied:
            runtime.setup.execute(
                "HR.WORK_SCHEDULE.ASSIGN",
                tenant_id=tenant,
                actor_subject_id="custodian",
                payload=payload,
            )
        assert denied.value.status_code == 403
    assert len(runtime.setup.work.store.assignments) == 1
