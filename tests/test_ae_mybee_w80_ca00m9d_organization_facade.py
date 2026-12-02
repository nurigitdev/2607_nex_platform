from __future__ import annotations

from fastapi.testclient import TestClient
from nex_ae_api.administration_facade import (
    AE_TENANT_ORGANIZATION_ADMIN_SCOPE,
    AE_TENANT_ORGANIZATION_READ_SCOPE,
)

from test_ae_mybee_w80_ca00m7_administration_facade import _app, _headers


def test_organization_facade_projects_capabilities_and_forwards_to_eos() -> None:
    client, source = _app()
    capabilities = client.get(
        "/api/v1/administration/capabilities",
        headers=_headers(
            "VO00",
            AE_TENANT_ORGANIZATION_READ_SCOPE,
            AE_TENANT_ORGANIZATION_ADMIN_SCOPE,
        ),
    )
    assert capabilities.status_code == 200
    assert capabilities.json()["capabilities"]["tenant_organization_read"] is True
    assert capabilities.json()["capabilities"]["tenant_organization_admin"] is True

    snapshot = client.get(
        "/api/v1/administration/tenants/VO00/organization",
        headers=_headers("VO00", AE_TENANT_ORGANIZATION_READ_SCOPE),
    )
    created = client.post(
        "/api/v1/administration/tenants/VO00/organization/units",
        headers=_headers("VO00", AE_TENANT_ORGANIZATION_ADMIN_SCOPE),
        json={"org_unit_id": "unit-1"},
    )

    assert snapshot.status_code == 200
    assert created.status_code == 200
    assert source.calls[-2]["authority"] == "eos"
    assert source.calls[-2]["path"].endswith("/VO00/organization")
    assert source.calls[-1]["path"].endswith("/VO00/organization/units")


def test_organization_facade_fails_closed_before_forwarding() -> None:
    client, source = _app()
    missing_scope = client.get(
        "/api/v1/administration/tenants/VO00/organization",
        headers=_headers("VO00"),
    )
    cross_tenant = client.get(
        "/api/v1/administration/tenants/OTHER/organization",
        headers=_headers("VO00", AE_TENANT_ORGANIZATION_READ_SCOPE),
    )

    assert missing_scope.status_code == 401
    assert cross_tenant.status_code == 403
    assert source.calls == []
