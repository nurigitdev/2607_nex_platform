"""Payroll context is not a roster, close-history or attendance grant."""

import pytest
from test_ae_mybee_w80_ca00za9e_attendance_review import period, setup


def test_payroll_company_context_reuses_existing_company_only_authority():
    api, headers, _, _ = setup(["hr:payroll-attendance:read"])
    response = api.get(
        "/api/v1/hr/attendance/context?scope_kind=COMPANY", headers=headers
    )
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["company_code"]
    assert "items" not in response.json()
    for scope in ("SELF", "TEAM", "OTHER"):
        assert (
            api.get(
                "/api/v1/hr/attendance/context",
                params={"scope_kind": scope},
                headers=headers,
            ).status_code
            == 403
        )


@pytest.mark.parametrize("route", ["self", "review", "employees", "period-closes"])
def test_payroll_company_context_does_not_grant_attendance_data(route):
    api, headers, _, _ = setup(["hr:payroll-attendance:read"])
    response = api.get(
        "/api/v1/hr/attendance/" + route, params=period(), headers=headers
    )
    assert response.status_code == 403
