from __future__ import annotations

from nex_ae_api.administration_facade import AE_TENANT_OPERATIONS_OBSERVE_SCOPE
from test_ae_mybee_w80_ca00m7_administration_facade import _app, _headers


def test_tenant_safe_operations_facade_binds_tenant_window_and_cursor() -> None:
    client, source = _app()

    response = client.get(
        "/api/v1/administration/tenants/VO00/observability",
        params={"window_hours": 72, "cursor": " safe-cursor ", "limit": 17},
        headers=_headers("VO00", AE_TENANT_OPERATIONS_OBSERVE_SCOPE),
    )

    assert response.status_code == 200
    assert len(source.calls) == 1
    call = source.calls[0]
    assert call["authority"] == "ag"
    assert call["method"] == "GET"
    assert call["path"] == "/admin/v1/observability/tenants/VO00"
    assert call["actor_tenant_id"] == "VO00"
    assert call["actor_subject_id"] == "employee-8101"
    assert call["actor_scopes"] == (
        "workspace:use",
        AE_TENANT_OPERATIONS_OBSERVE_SCOPE,
    )
    assert call["params"] == [
        ("window_hours", "72"),
        ("limit", "17"),
        ("cursor", "safe-cursor"),
    ]


def test_tenant_safe_operations_facade_rejects_platform_only_scope() -> None:
    client, source = _app()

    response = client.get(
        "/api/v1/administration/tenants/VO00/observability",
        headers=_headers("VO00", "platform:operations:observe"),
    )

    assert response.status_code == 401
    assert source.calls == []
