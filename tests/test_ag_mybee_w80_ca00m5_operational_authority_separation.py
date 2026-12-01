from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from fastapi import FastAPI, Header, Request
from fastapi.testclient import TestClient
from nex_ag.federated_operator_context import (
    AG_FEDERATED_OPERATOR_CONTEXT_HEADER,
    encode_ag_federated_operator_context_header,
)
from nex_ag.operational_authority import (
    AG_OPERATIONAL_ROUTE_POLICIES,
    AG_PLATFORM_CONTROL,
    AG_PLATFORM_OBSERVE,
    AG_PLATFORM_OPERATIONS_CONTROL_SCOPE,
    AG_PLATFORM_OPERATIONS_OBSERVE_SCOPE,
    AG_TENANT_OBSERVE,
    AG_TENANT_OPERATIONS_OBSERVE_SCOPE,
    authority_scope,
    legacy_admin_observe_compatible,
    operational_route_class,
    operational_route_policy,
)
from nex_ag.service_auth import authorize_ag_operational_request
from nex_runtime import (
    DEFAULT_USER_SCOPE,
    issue_mock_service_token,
    issue_mock_user_token,
)

OPENAPI_PATH = Path("contracts/openapi/nex-ag.openapi.yaml")


def _app() -> FastAPI:
    app = FastAPI()

    def register(path: str, authority_class: str) -> None:
        @app.get(path, name=path)
        def endpoint(
            request: Request,
            authorization: str | None = Header(default=None),
        ):
            denied = authorize_ag_operational_request(
                request,
                authorization,
                authority_class=authority_class,
            )
            return denied or {"authority_class": authority_class}

    register("/platform-observe", AG_PLATFORM_OBSERVE)
    register("/platform-control", AG_PLATFORM_CONTROL)
    register("/tenant-observe", AG_TENANT_OBSERVE)
    return app


def _user_headers(*scopes: str, roles: tuple[str, ...] = ()) -> dict[str, str]:
    token = issue_mock_user_token(
        tenant_id="tenant-one",
        user_id="operator-1",
        audience="nex-ag",
        scopes=(DEFAULT_USER_SCOPE, *scopes),
        roles=roles,
    ).access_token
    return {"Authorization": f"Bearer {token}"}


def _federated_headers(*scopes: str, roles: tuple[str, ...] = ()) -> dict[str, str]:
    service = issue_mock_service_token(
        service_id="nex-ae-api", audience="nex-ag"
    ).access_token
    context = encode_ag_federated_operator_context_header(
        {
            "tenant_id": "tenant-one",
            "subject_id": "operator-1",
            "roles": list(roles),
            "scopes": [DEFAULT_USER_SCOPE, *scopes],
            "auth_method": "federated_oidc",
            "session_id_digest": "a" * 64,
        }
    )
    return {
        "Authorization": f"Bearer {service}",
        AG_FEDERATED_OPERATOR_CONTEXT_HEADER: context,
    }


def test_route_taxonomy_separates_observation_and_control() -> None:
    keys = {(item.method, item.path) for item in AG_OPERATIONAL_ROUTE_POLICIES}
    assert len(keys) == len(AG_OPERATIONAL_ROUTE_POLICIES) == 9
    assert (
        operational_route_policy(
            "post", "/admin/v1/observability/alerts/{alert_id}/acknowledge"
        ).authority_class
        == AG_PLATFORM_CONTROL
    )
    assert operational_route_policy("GET", "/missing") is None
    assert authority_scope(AG_PLATFORM_OBSERVE) == (
        AG_PLATFORM_OPERATIONS_OBSERVE_SCOPE
    )
    assert authority_scope(AG_PLATFORM_CONTROL) == (
        AG_PLATFORM_OPERATIONS_CONTROL_SCOPE
    )
    assert authority_scope(AG_TENANT_OBSERVE) == AG_TENANT_OPERATIONS_OBSERVE_SCOPE
    assert legacy_admin_observe_compatible(AG_PLATFORM_OBSERVE) is True
    assert legacy_admin_observe_compatible(AG_PLATFORM_CONTROL) is False
    assert operational_route_class(AG_PLATFORM_CONTROL) == "ADMIN"
    assert operational_route_class(AG_TENANT_OBSERVE) == "READ"
    with pytest.raises(ValueError, match="authority class"):
        authority_scope("UNKNOWN")


def test_explicit_user_scopes_are_non_interchangeable() -> None:
    client = TestClient(_app())
    platform_observer = _user_headers(AG_PLATFORM_OPERATIONS_OBSERVE_SCOPE)
    platform_controller = _user_headers(AG_PLATFORM_OPERATIONS_CONTROL_SCOPE)
    tenant_observer = _user_headers(AG_TENANT_OPERATIONS_OBSERVE_SCOPE)

    assert client.get("/platform-observe", headers=platform_observer).status_code == 200
    assert client.get("/platform-control", headers=platform_observer).status_code == 403
    assert (
        client.get("/platform-control", headers=platform_controller).status_code == 200
    )
    assert client.get("/platform-observe", headers=tenant_observer).status_code == 403
    assert client.get("/tenant-observe", headers=tenant_observer).status_code == 200


def test_legacy_admin_is_observe_only_and_service_automation_is_preserved() -> None:
    client = TestClient(_app())
    legacy = _user_headers(roles=("admin",))
    service = issue_mock_service_token(
        service_id="nex-oa", audience="nex-ag"
    ).access_token
    service_headers = {"Authorization": f"Bearer {service}"}

    assert client.get("/platform-observe", headers=legacy).status_code == 200
    assert client.get("/platform-control", headers=legacy).status_code == 403
    assert client.get("/platform-observe", headers=service_headers).status_code == 200
    assert client.get("/platform-control", headers=service_headers).status_code == 200


def test_federated_operator_requires_matching_scope_with_observe_compatibility() -> (
    None
):
    client = TestClient(_app())
    legacy = _federated_headers(roles=("admin",))
    controller = _federated_headers(AG_PLATFORM_OPERATIONS_CONTROL_SCOPE)
    wrong_scope = _federated_headers(AG_TENANT_OPERATIONS_OBSERVE_SCOPE)

    assert client.get("/platform-observe", headers=legacy).status_code == 200
    assert client.get("/platform-control", headers=legacy).status_code == 403
    assert client.get("/platform-control", headers=controller).status_code == 200
    assert client.get("/platform-observe", headers=wrong_scope).status_code == 403


def test_openapi_freezes_operational_authority_classes_and_scopes() -> None:
    contract = yaml.safe_load(OPENAPI_PATH.read_text(encoding="utf-8"))
    assert contract["info"]["version"] == "0.0.0-w80-ca00m6"

    paths = contract["paths"]
    observe_paths = (
        "/admin/v1/readiness/services",
        "/admin/v1/readiness/providers",
        "/admin/v1/observability/dashboard",
        "/admin/v1/observability/slos",
        "/admin/v1/observability/alerts",
        "/admin/v1/observability/notifications",
    )
    for path in observe_paths:
        operation = paths[path]["get"]
        assert operation["x-nex-authority-class"] == AG_PLATFORM_OBSERVE
        assert operation["x-nex-service-required-scopes"] == ["service:call"]
        assert operation["x-nex-human-required-scopes"] == [
            AG_PLATFORM_OPERATIONS_OBSERVE_SCOPE
        ]
        assert operation["x-nex-legacy-admin-observe-compatible"] is True

    for path in (
        "/admin/v1/observability/alerts/{alert_id}/acknowledge",
        "/admin/v1/observability/alerts/{alert_id}/suppress",
    ):
        operation = paths[path]["post"]
        assert operation["x-nex-authority-class"] == AG_PLATFORM_CONTROL
        assert operation["x-nex-human-required-scopes"] == [
            AG_PLATFORM_OPERATIONS_CONTROL_SCOPE
        ]
        assert operation["x-nex-legacy-admin-observe-compatible"] is False
