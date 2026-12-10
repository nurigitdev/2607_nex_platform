from __future__ import annotations

from nex_ae_api.administration_facade import (
    AE_TENANT_ORGANIZATION_ADMIN_SCOPE,
    AE_TENANT_ORGANIZATION_READ_SCOPE,
)
from test_ae_mybee_w80_ca00m7_administration_facade import _app, _headers


def test_employee_directory_facade_forwards_only_admitted_tenant_authority() -> None:
    client, source = _app()
    path = "/api/v1/administration/tenants/VO00/employee-directory"

    missing = client.get(path, headers=_headers("VO00"))
    cross_tenant = client.get(
        path,
        headers=_headers("OTHER", AE_TENANT_ORGANIZATION_READ_SCOPE),
    )
    listed = client.get(
        path + "?include_suspended=true&include_contact=false",
        headers=_headers("VO00", AE_TENANT_ORGANIZATION_READ_SCOPE),
    )
    created = client.post(
        path,
        headers=_headers("VO00", AE_TENANT_ORGANIZATION_ADMIN_SCOPE),
        json={"subject_id": "subject-1"},
    )

    assert missing.status_code == 401
    assert cross_tenant.status_code == 403
    assert listed.status_code == 200
    assert created.status_code == 200
    assert len(source.calls) == 2
    assert source.calls[0]["authority"] == "eos"
    assert source.calls[0]["path"].endswith("/VO00/employee-directory")
    assert source.calls[0]["params"] == (
        ("include_suspended", "true"),
        ("include_contact", "false"),
    )
    assert source.calls[1]["method"] == "POST"


def test_employee_directory_facade_forwards_versioned_identity_reconciliation() -> None:
    client, source = _app()
    path = "/api/v1/administration/tenants/VO00/employee-directory/subject-1"

    fetched = client.get(
        path, headers=_headers("VO00", AE_TENANT_ORGANIZATION_READ_SCOPE)
    )
    updated = client.patch(
        path,
        headers=_headers("VO00", AE_TENANT_ORGANIZATION_ADMIN_SCOPE),
        json={"expected_version": 1, "display_name": "\uc7a5\uc218\ube48"},
    )

    assert fetched.status_code == 200
    assert updated.status_code == 200
    assert source.calls[0]["path"].endswith(
        "/VO00/employee-directory/subject-1"
    )
    assert source.calls[0]["method"] == "GET"
    assert source.calls[1]["method"] == "PATCH"
    assert source.calls[1]["payload"]["display_name"] == "\uc7a5\uc218\ube48"
