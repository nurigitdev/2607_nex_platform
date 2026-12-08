from __future__ import annotations

from nex_ae_api.administration_facade import (
    AE_TENANT_BUSINESS_FOUNDATION_ADMIN_SCOPE,
    AE_TENANT_BUSINESS_FOUNDATION_READ_SCOPE,
)
from test_ae_mybee_w80_ca00m7_administration_facade import _app, _headers


def test_foundation_facade_forwards_only_admitted_tenant_authority() -> None:
    client, source = _app()
    path = "/api/v1/administration/tenants/T001/business-foundations"
    payload = {"foundation_id": "foundation-id"}

    missing = client.post(path, headers=_headers("T001"), json=payload)
    cross_tenant = client.post(
        path,
        headers=_headers("OTHER", AE_TENANT_BUSINESS_FOUNDATION_ADMIN_SCOPE),
        json=payload,
    )
    created = client.post(
        path,
        headers=_headers("T001", AE_TENANT_BUSINESS_FOUNDATION_ADMIN_SCOPE),
        json=payload,
    )
    fetched = client.get(
        f"{path}/foundation-id",
        headers=_headers("T001", AE_TENANT_BUSINESS_FOUNDATION_READ_SCOPE),
    )

    assert missing.status_code == 401
    assert cross_tenant.status_code == 403
    assert created.status_code == 200
    assert fetched.status_code == 200
    assert len(source.calls) == 2
    assert source.calls[0]["authority"] == "eos"
    assert source.calls[0]["method"] == "POST"
    assert source.calls[0]["path"].endswith("/T001/business-foundations")
    assert source.calls[1]["path"].endswith(
        "/T001/business-foundations/foundation-id"
    )


def test_approval_policy_registration_uses_foundation_admin_authority() -> None:
    client, source = _app()
    path = "/api/v1/administration/tenants/T001/approval-policies"
    payload = {"approval_policy_id": "policy-id"}

    missing = client.post(path, headers=_headers("T001"), json=payload)
    cross_tenant = client.post(
        path,
        headers=_headers("OTHER", AE_TENANT_BUSINESS_FOUNDATION_ADMIN_SCOPE),
        json=payload,
    )
    created = client.post(
        path,
        headers=_headers("T001", AE_TENANT_BUSINESS_FOUNDATION_ADMIN_SCOPE),
        json=payload,
    )

    assert missing.status_code == 401
    assert cross_tenant.status_code == 403
    assert created.status_code == 200
    assert len(source.calls) == 1
    assert source.calls[0]["authority"] == "eos"
    assert source.calls[0]["method"] == "POST"
    assert source.calls[0]["path"].endswith("/T001/approval-policies")
