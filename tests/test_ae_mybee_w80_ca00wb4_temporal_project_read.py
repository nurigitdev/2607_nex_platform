from __future__ import annotations

import httpx
import pytest
from nex_ae_api.project_temporal_read import (
    AeTemporalProjectReadError,
    HttpEosTemporalProjectReadClient,
    _project_get,
    _project_list,
)

HASH_A = "sha256:" + "a" * 64
HASH_B = "sha256:" + "b" * 64


def _selector():
    return {
        "schema_version": "project-temporal-selector.v1",
        "mode": "CURRENT",
        "range_start": "2026-12-16T03:04:05.000000+00:00",
        "range_end": "2026-12-16T03:04:05.000000+00:00",
        "point_query": True,
        "business_timezone": "Asia/Seoul",
        "status_filter": ["ACTIVE"],
    }


def _item():
    return {
        "project_code": "T001D260001",
        "name": "Temporal Project",
        "status": "ACTIVE",
        "start_date": "2026-01-01",
        "end_date": "2026-12-31",
        "currency": "KRW",
        "membership_role": "MEMBER",
        "authorized_as_of": "2026-12-16T03:04:05.000000+00:00",
        "decision_ref": HASH_A,
    }


def test_strict_list_projection_removes_receipt_and_accepts_empty_unchecked_result():
    projected = _project_list(
        {
            "schema_version": "eos.temporal-project-list.v1",
            "operation_id": "PROJECT.PROJECT.LIST",
            "selector": _selector(),
            "items": [_item()],
            "next_cursor": "opaque-cursor",
            "omission_reason_codes": [],
            "authority": {
                "current_authorization_revision": HASH_B,
                "decided_at": "2026-12-16T03:04:06.000000+00:00",
                "fresh": True,
            },
            "query_hash": HASH_A,
            "result_hash": HASH_B,
        }
    )
    assert projected["schema_version"] == "ae.temporal-project-list.v1"
    assert projected["items"][0]["project_code"] == "T001D260001"
    assert "decision_ref" not in projected["items"][0]
    assert "current_authorization_revision" not in projected["freshness"]

    empty = _project_list(
        {
            "schema_version": "eos.temporal-project-list.v1",
            "operation_id": "PROJECT.PROJECT.LIST",
            "selector": _selector(),
            "items": [],
            "next_cursor": None,
            "omission_reason_codes": [],
            "authority": {
                "current_authorization_revision": None,
                "decided_at": None,
                "fresh": False,
            },
            "query_hash": HASH_A,
            "result_hash": HASH_B,
        }
    )
    assert empty["freshness"] == {"fresh": False, "decided_at": None}


def test_strict_get_projection_rejects_internal_uuid_or_invalid_role():
    base = {
        "schema_version": "eos.temporal-project-get.v1",
        "operation_id": "PROJECT.PROJECT.GET",
        "selector": _selector(),
        "item": _item(),
        "authority": {
            "current_authorization_revision": HASH_B,
            "decided_at": "2026-12-16T03:04:06.000000+00:00",
            "fresh": True,
        },
        "query_hash": HASH_A,
        "result_hash": HASH_B,
    }
    assert _project_get(base)["item"]["membership_role"] == "MEMBER"

    with pytest.raises(AeTemporalProjectReadError):
        _project_get(
            {
                **base,
                "item": {
                    **_item(),
                    "name": "a1000000-0000-4000-8000-000000000001",
                },
            }
        )
    with pytest.raises(AeTemporalProjectReadError):
        _project_get({**base, "item": {**_item(), "membership_role": "ADMIN"}})


def test_http_client_binds_trusted_headers_and_rejects_malformed_owner_response(monkeypatch):
    monkeypatch.setattr(
        "nex_ae_api.project_temporal_read.resolve_ae_outbound_service_token",
        lambda _token, *, audience: f"token-for-{audience}",
    )

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/internal/v2/projects:temporal-list"
        assert request.headers["x-nex-tenant-id"] == "T001"
        assert request.headers["x-nex-subject-id"] == "employee-001"
        return httpx.Response(
            200,
            json={
                "schema_version": "eos.temporal-project-list.v1",
                "operation_id": "PROJECT.PROJECT.LIST",
                "selector": _selector(),
                "items": [_item()],
                "next_cursor": None,
                "omission_reason_codes": [],
                "authority": {
                    "current_authorization_revision": HASH_B,
                    "decided_at": "2026-12-16T03:04:06.000000+00:00",
                    "fresh": True,
                },
                "query_hash": HASH_A,
                "result_hash": HASH_B,
            },
        )

    client = HttpEosTemporalProjectReadClient(
        base_url="https://eos.internal",
        service_token="service-token",
        transport=httpx.MockTransport(handler),
    )
    result = client.list_projects(
        tenant_id="T001",
        subject_id="employee-001",
        request_id="wb4-ae",
        payload={"selector": {"mode": "CURRENT"}, "limit": 50},
    )
    assert result["items"][0]["project_code"] == "T001D260001"

    malformed = HttpEosTemporalProjectReadClient(
        base_url="https://eos.internal",
        service_token="service-token",
        transport=httpx.MockTransport(
            lambda _request: httpx.Response(200, json={"schema_version": "wrong"})
        ),
    )
    with pytest.raises(AeTemporalProjectReadError) as invalid:
        malformed.get_project(
            tenant_id="T001",
            subject_id="employee-001",
            request_id="wb4-ae-invalid",
            payload={"project_code": "T001D260001"},
        )
    assert invalid.value.error_code == "ae.temporal_project_response_invalid"
