"""Actual OA/WC/EOS/HR DBs and public AE facade; in-process HTTP is not Compose E2E."""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_ae_api.attendance_facade import (
    HttpHrAttendanceClient,
    register_attendance_facade_routes,
)
from nex_eos import OrganizationMembershipInput, SqlAlchemyEosOrganizationRepository
from nex_eos.employee_directory import (
    EmployeeProfileInput,
    SqlAlchemyEosEmployeeDirectoryRepository,
)
from nex_eos.hr_workforce_authority import EosHrWorkforceAuthorityService
from nex_hr.leave_entitlements import (
    HrLeaveEntitlementService,
    ManualHrEntitlementAuthoritySource,
)
from nex_hr.owner_authority_client import HttpEosHrAuthorityClient
from nex_runtime import issue_mock_service_token, issue_mock_user_token
from nex_wc.approval_claims import (
    ApprovalClaimService,
    SqlAlchemyApprovalClaimRepository,
)
from nex_wc.approvals import (
    ApprovalDecisionAuthorizer,
    ApprovalDecisionService,
    SqlAlchemyApprovalWorkItemRepository,
)
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from test_nex_eos_mybee_document_signoff_finalization import (
    COMPANY_ID,
    NOW,
    TENANT,
    RepositoryWcClient,
)
from test_nex_eos_mybee_w80_ca00za9c_terminal_effect import (
    effect_rows,
    setup_product,
    submit_document,
)
from test_nex_hr_mybee_w80_ca00za9c_verified_effects import bridge, event, wire
from test_nex_hr_mybee_w80_ca00za9cb_entitlements import command
from test_nex_oa_eos_mybee_w80_ca00ya7_postgres import (
    OaAuthorizationAdapter,
    _oa_runtime,
)
from test_platform_mybee_w80_ca00za9c_postgres import (
    owner_schema,
    persisted_wc_delivery,
)

pytestmark = pytest.mark.skipif(
    os.getenv("NEX_MYBEE_W80_CA00ZA9CB_POSTGRES_SMOKE") != "1",
    reason="Four-owner entitlement PostgreSQL acceptance is opt-in",
)
SCOPES = ["workspace:use", "hr:leave-entitlement:issue", "hr:leave-entitlement:adjust"]
ISSUER = "hr-issuer"


@pytest.fixture
def owner_component(monkeypatch, record_testsuite_property):
    # Explicit input clock keeps organization history complete before observation.
    native = type(NOW)

    class Meta(type):
        def __instancecheck__(cls, value):
            return isinstance(value, native)

    class Clock(native, metaclass=Meta):
        @classmethod
        def now(cls, tz=None):
            return (NOW - timedelta(days=20)).astimezone(tz)

    monkeypatch.setattr("nex_eos.organization.datetime", Clock)
    now = NOW + timedelta(hours=1)
    with ExitStack() as stack:
        owners = {
            service: stack.enter_context(
                owner_schema(service, record_testsuite_property)
            )
            for service in ("nex-oa", "nex-wc", "nex-eos", "nex-hr")
        }
        _, memberships, oa = _oa_runtime(owners["nex-oa"][1])
        for subject, roles, scopes in (
            ("employee-1004", ["EMPLOYEE"], ["document:leave:submit"]),
            (ISSUER, ["hr_operator"], SCOPES),
            ("approver-2001", ["TEAM_LEAD"], ["approval:decide"]),
            ("hr-reviewer", ["hr_approver"], ["approval:decide", "approval:consent"]),
        ):
            memberships.ensure_membership(
                {
                    "tenant_id": TENANT,
                    "subject_id": subject,
                    "subject_display_name": subject,
                    "tenant_display_name": "Entitlement component",
                    "roles": roles,
                    "scopes": scopes,
                }
            )
        authorization = OaAuthorizationAdapter(oa)
        wc = SqlAlchemyApprovalWorkItemRepository(owners["nex-wc"][1])
        eos = setup_product(
            engine=owners["nex-eos"][0],
            auth=authorization,
            wc=RepositoryWcClient(wc),
            # Native input must cover November plus the adjacent-shift buffer.
            organization_effective_from=NOW - timedelta(days=20),
        )
        profiles = SqlAlchemyEosEmployeeDirectoryRepository(eos.sessions)
        team = profiles.get_profile(tenant_id=TENANT, subject_id="employee-1004")[
            "org_unit_id"
        ]
        SqlAlchemyEosOrganizationRepository(eos.sessions).assign_membership(
            OrganizationMembershipInput(
                TENANT,
                str(uuid4()),
                team,
                {"type": "oa.user", "id": ISSUER},
                NOW - timedelta(days=10),
            )
        )
        profiles.create_or_replay(
            EmployeeProfileInput(
                TENANT,
                ISSUER,
                "HR-ISSUER",
                "HR operator",
                team,
                "HR",
                "hr@example.test",
                "010-0000-0000",
            )
        )
        wired = wire(eos, owners["nex-hr"][1])
        wired.eos.state.eos_hr_workforce_authority = EosHrWorkforceAuthorityService(
            eos.sessions, authorization, clock=lambda: now
        )
        owner_client = HttpEosHrAuthorityClient(
            "http://eos.component",
            issue_mock_service_token(
                service_id="nex-hr",
                audience="nex-eos",
                scopes=("service:call", "organization:attendance:resolve"),
            ).access_token,
            transport=bridge(wired.eos),
            clock=lambda: now,
        )
        entitlements = HrLeaveEntitlementService(
            wired.store,
            ManualHrEntitlementAuthoritySource(owner_client),
            clock=lambda: now,
        )
        wired.app.state.hr_leave_entitlement_service = entitlements
        wired.service.clock = lambda: now
        ae = FastAPI()
        register_attendance_facade_routes(
            ae,
            hr_client=HttpHrAttendanceClient(
                "http://hr.component",
                issue_mock_service_token(
                    service_id="nex-ae-api",
                    audience="nex-hr",
                    scopes=(
                        "service:call",
                        "hr:leave-entitlement:issue",
                        "hr:leave-entitlement:adjust",
                    ),
                ).access_token,
                transport=bridge(wired.app),
            ),
        )
        claims = SqlAlchemyApprovalClaimRepository(owners["nex-wc"][1])
        claim_service = ApprovalClaimService(
            wc, claims, authorization_source=authorization, clock=lambda: now
        )
        decisions = ApprovalDecisionService(
            wc,
            authorizer=ApprovalDecisionAuthorizer(
                authorization, claims, clock=lambda: now
            ),
            clock=lambda: now,
        )
        yield SimpleNamespace(
            owners=owners,
            memberships=memberships,
            eos=eos,
            wc=wc,
            wired=wired,
            entitlements=entitlements,
            ae=ae,
            claims=claim_service,
            decisions=decisions,
        )


def public(runtime, payload, operation="issue", tenant=TENANT):
    token = issue_mock_user_token(
        tenant_id=tenant, user_id=ISSUER, audience="nex-ae-api", scopes=SCOPES
    ).access_token
    return TestClient(runtime.ae).post(
        "/api/v1/hr/leave-entitlements:" + operation,
        json=payload,
        headers={"Authorization": f"Bearer {token}"},
    )


def opening(**updates):
    return command(
        company_id=COMPANY_ID,
        employee_ref="employee-1004",
        effective_date=NOW.date().isoformat(),
        **updates,
    )


def approved_leave(runtime):
    submitted = submit_document(
        runtime.eos,
        "HR.LEAVE.REQUEST",
        {
            "leave_class": "ANNUAL_LEAVE",
            "leave_dates": {"start": "2026-11-12", "end": "2026-11-12"},
            "quantity_minutes": "300",
        },
    )
    first = runtime.eos.finalizer.ingest_wc_delivery(
        persisted_wc_delivery(
            runtime.wc,
            runtime.claims,
            runtime.decisions,
            submitted["approval_receipt"]["wc_publication"]["work_item"],
            "approver-2001",
        )
    )
    assert first["case_state"] == "PENDING"
    final = runtime.eos.finalizer.ingest_wc_delivery(
        persisted_wc_delivery(
            runtime.wc,
            runtime.claims,
            runtime.decisions,
            first["next_stage_publication"]["work_item"],
            "hr-reviewer",
        )
    )
    assert final["case_state"] == "APPROVED"
    return event(effect_rows(runtime.eos)[0])


def test_actual_issue_wc_approval_consume_adjust_revoke_replay_and_immutable_history(
    owner_component,
):
    runtime = owner_component
    payload = opening()
    issued = public(runtime, payload)
    assert issued.status_code == 200, issued.text
    grant = issued.json()
    message = approved_leave(runtime)
    first_ack = runtime.wired.transport.publish(message)
    assert runtime.wired.transport.publish(message) == first_ack
    correction = opening(
        source_kind="CORRECTION",
        prior_event_id=grant["leave_event_id"],
        source_reference="manual-correction",
        quantity_minutes=-200,
    )
    adjusted = public(runtime, correction, "adjust")
    assert adjusted.status_code == 200, adjusted.text
    excessive = public(
        runtime,
        {
            **correction,
            "command_id": str(uuid4()),
            "source_reference": "too-much",
            "quantity_minutes": -101,
        },
        "adjust",
    )
    assert excessive.status_code == 409
    balance = runtime.entitlements.get_balance(
        tenant_id=TENANT,
        company_id=COMPANY_ID,
        employee_ref="employee-1004",
        leave_class="ANNUAL_LEAVE",
    )
    assert balance["usable_minutes"] == 100
    from nex_hr.attendance_projection import SqlAlchemyAttendanceProjectionSource

    projected = SqlAlchemyAttendanceProjectionSource(
        runtime.owners["nex-hr"][1],
        clock=runtime.entitlements.clock,
    ).leave_balances(
        tenant_id=TENANT, company_id=COMPANY_ID, employee_ref="employee-1004"
    )
    assert len(projected) == 1 and projected[0]["usable_minutes"] == 100
    assert public(runtime, payload, tenant="another-tenant").status_code == 403
    assert (
        public(
            runtime, {**payload, "company_id": str(uuid4()), "command_id": str(uuid4())}
        ).status_code
        == 403
    )
    current = runtime.memberships.get_membership(tenant_id=TENANT, subject_id=ISSUER)
    runtime.memberships.replace_authority(
        tenant_id=TENANT,
        subject_id=ISSUER,
        payload={
            "expected_revision": current["membership"]["revision"],
            "roles": ["EMPLOYEE"],
            "scopes": ["workspace:use"],
        },
    )
    assert public(runtime, payload).status_code == 403
    current = runtime.memberships.get_membership(tenant_id=TENANT, subject_id=ISSUER)
    runtime.memberships.replace_authority(
        tenant_id=TENANT,
        subject_id=ISSUER,
        payload={
            "expected_revision": current["membership"]["revision"],
            "roles": ["hr_operator"],
            "scopes": SCOPES,
        },
    )
    runtime.owners["nex-hr"][0].dispose()
    replay = public(runtime, payload)
    assert replay.status_code == 200 and replay.json() == {**grant, "replayed": True}
    sessions = runtime.owners["nex-hr"][1]
    for sql in (
        "UPDATE hr_leave_balance_event SET quantity_minutes=1",
        "DELETE FROM hr_approval_effect_receipt",
    ):
        with pytest.raises(DBAPIError), sessions.begin() as session:
            session.execute(text(sql))
    with sessions() as session:
        assert (
            session.scalar(text("SELECT count(*) FROM hr_approval_effect_receipt")) == 3
        )
        assert session.scalar(text("SELECT count(*) FROM hr_leave_balance_event")) == 4


def test_actual_concurrent_issue_debit_and_source_uniqueness(owner_component):
    runtime = owner_component
    payload = opening()
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: public(runtime, payload), range(8)))
    assert all(row.status_code == 200 for row in results), [row.text for row in results]
    assert len({row.json()["effect_receipt_id"] for row in results}) == 1
    grant = results[0].json()
    corrections = [
        opening(
            source_kind="CORRECTION",
            prior_event_id=grant["leave_event_id"],
            source_reference=f"correction-{index}",
            quantity_minutes=-400,
        )
        for index in range(2)
    ]
    with ThreadPoolExecutor(max_workers=2) as pool:
        debits = list(pool.map(lambda row: public(runtime, row, "adjust"), corrections))
    assert sorted(row.status_code for row in debits) == [200, 409]
    successful = corrections[
        next(index for index, row in enumerate(debits) if row.status_code == 200)
    ]
    duplicate_source = {**successful, "command_id": str(uuid4())}
    assert public(runtime, duplicate_source, "adjust").status_code == 409
    sessions = runtime.owners["nex-hr"][1]
    with sessions() as session:
        assert (
            session.scalar(text("SELECT count(*) FROM hr_approval_effect_receipt")) == 2
        )
        assert (
            session.scalar(
                text("SELECT sum(quantity_minutes) FROM hr_leave_balance_event")
            )
            == 200
        )


def test_actual_consumption_and_competing_debit_share_one_conservation_lock(
    owner_component,
):
    runtime = owner_component
    issued = public(runtime, opening())
    assert issued.status_code == 200, issued.text
    message = approved_leave(runtime)
    correction = opening(
        source_kind="CORRECTION",
        prior_event_id=issued.json()["leave_event_id"],
        source_reference="competing-debit",
        quantity_minutes=-400,
    )

    def consume():
        from nex_eos.outbox_publication import EosOutboxPublicationError

        try:
            runtime.wired.transport.publish(message)
            return 200
        except EosOutboxPublicationError as exc:
            assert exc.error_code == "LEAVE_BALANCE_INSUFFICIENT"
            return 409

    with ThreadPoolExecutor(max_workers=2) as pool:
        consumed = pool.submit(consume)
        debited = pool.submit(lambda: public(runtime, correction, "adjust").status_code)
        assert sorted([consumed.result(), debited.result()]) == [200, 409]
    sessions = runtime.owners["nex-hr"][1]
    with sessions() as session:
        assert (
            session.scalar(text("SELECT count(*) FROM hr_approval_effect_receipt")) == 2
        )
