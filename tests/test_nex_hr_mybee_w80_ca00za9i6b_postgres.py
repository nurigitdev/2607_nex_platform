"""Public AE commands and real OA/WC/EOS/HR DBs; component, not Compose proof."""

import os
from datetime import timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from nex_eos import OrganizationMembershipInput, SqlAlchemyEosOrganizationRepository
from nex_eos.employee_directory import (
    EmployeeProfileInput,
    SqlAlchemyEosEmployeeDirectoryRepository,
)
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from test_nex_eos_mybee_document_signoff_finalization import TENANT
from test_nex_hr_mybee_w80_ca00za9cb_postgres import (
    ISSUER,
    SCOPES,
    opening,
    public,
)
from test_nex_hr_mybee_w80_ca00za9cb_postgres import (
    owner_component as _owner_component,
)

owner_component = _owner_component

pytestmark = pytest.mark.skipif(
    os.getenv("NEX_MYBEE_W80_CA00ZA9I6B_POSTGRES") != "1",
    reason="Explicit isolated entitlement point-authority PostgreSQL gate is disabled",
)


def test_actual_new_employee_issue_adjust_replay_revoke_and_immutable_receipts(
    owner_component,
):
    runtime = owner_component
    now = runtime.entitlements.clock()
    day = now.astimezone(ZoneInfo("Asia/Seoul")).date()
    profiles = SqlAlchemyEosEmployeeDirectoryRepository(runtime.eos.sessions)
    company_member = profiles.get_profile(tenant_id=TENANT, subject_id=ISSUER)
    subject = "new-employee-" + uuid4().hex[:8]
    runtime.memberships.ensure_membership(
        {
            "tenant_id": TENANT,
            "subject_id": subject,
            "subject_display_name": "New HR employee",
            "tenant_display_name": "Point authority input",
            "roles": ["EMPLOYEE"],
            "scopes": ["workspace:use"],
        }
    )
    profiles.create_or_replay(
        EmployeeProfileInput(
            TENANT,
            subject,
            subject,
            "New HR employee",
            company_member["org_unit_id"],
            "EMPLOYEE",
            subject + "@example.test",
            "010-0000-0000",
        )
    )
    SqlAlchemyEosOrganizationRepository(runtime.eos.sessions).assign_membership(
        OrganizationMembershipInput(
            TENANT,
            str(uuid4()),
            company_member["org_unit_id"],
            {"type": "oa.user", "id": subject},
            now - timedelta(minutes=1),
        )
    )
    payload = {
        **opening(),
        "employee_ref": subject,
        "effective_date": day.isoformat(),
        "period_start": day.isoformat(),
        "period_end": (day + timedelta(days=30)).isoformat(),
    }
    first = public(runtime, payload)
    assert first.status_code == 200, first.text
    grant = first.json()
    assert public(runtime, payload).json() == {**grant, "replayed": True}
    correction = {
        **payload,
        "command_id": str(uuid4()),
        "source_kind": "CORRECTION",
        "source_reference": "approved-manual-correction",
        "prior_event_id": grant["leave_event_id"],
        "quantity_minutes": -50,
    }
    adjusted = public(runtime, correction, "adjust")
    assert adjusted.status_code == 200, adjusted.text
    assert public(runtime, correction, "adjust").json() == {
        **adjusted.json(),
        "replayed": True,
    }
    sessions = runtime.owners["nex-hr"][1]
    with sessions() as session:
        assert session.scalar(text("SELECT count(*) FROM hr_leave_balance_event")) == 2
        before = session.execute(
            text(
                "SELECT authority_receipt_json FROM hr_approval_effect_receipt ORDER BY operation_id"
            )
        ).all()
    # A current point cannot establish yesterday's previously unknown employment.
    historical = public(
        runtime,
        {
            **payload,
            "command_id": str(uuid4()),
            "effective_date": (day - timedelta(days=1)).isoformat(),
            "period_start": (day - timedelta(days=1)).isoformat(),
        },
    )
    assert historical.status_code == 404, historical.text
    assert historical.json()["error_code"] == "HR_OWNER_REQUEST_DENIED"
    assert public(runtime, {**payload, "company_id": str(uuid4())}).status_code == 403
    assert public(runtime, payload, tenant="OTHER").status_code == 403
    membership = runtime.memberships.get_membership(
        tenant_id=TENANT, subject_id=ISSUER
    )["membership"]
    runtime.memberships.replace_authority(
        tenant_id=TENANT,
        subject_id=ISSUER,
        payload={
            "expected_revision": membership["revision"],
            "roles": membership["roles"],
            "scopes": [
                scope for scope in SCOPES if scope != "hr:leave-entitlement:issue"
            ],
        },
    )
    assert public(runtime, payload).status_code == 403
    with sessions() as session:
        assert (
            session.execute(
                text(
                    "SELECT authority_receipt_json FROM hr_approval_effect_receipt ORDER BY operation_id"
                )
            ).all()
            == before
        )
    with pytest.raises(DBAPIError), sessions.begin() as session:
        session.execute(
            text(
                "UPDATE hr_approval_effect_receipt SET authority_receipt_json='{}'"
            )
        )
