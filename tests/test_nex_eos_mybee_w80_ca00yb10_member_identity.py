from __future__ import annotations

import json
from typing import Any

import pytest
from nex_eos.organization_member_identity import (
    HttpOaOrganizationMemberIdentitySource,
)
from nex_eos.organization_scope import EosOrganizationScopeError


class _Response:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._body = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    def __enter__(self) -> _Response:
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def read(self) -> bytes:
        return self._body


def test_http_oa_identity_source_sends_typed_request_and_preserves_candidates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    def fake_urlopen(request: Any, *, timeout: float) -> _Response:
        captured.update(
            url=request.full_url,
            body=json.loads(request.data.decode("utf-8")),
            authorization=request.headers["Authorization"],
            timeout=timeout,
        )
        return _Response(
            {
                "schema_version": "oa_employee_candidate_resolution.v1",
                "tenant_id": "VO00",
                "member_hint": "장수빈",
                "candidates": [
                    {
                        "subject_id": "subject-1",
                        "employee_id": "41063541",
                        "display_name": "장수빈",
                    }
                ],
                "candidate_count": 1,
                "source_revision": "sha256:" + "1" * 64,
            }
        )

    monkeypatch.setattr(
        "nex_eos.organization_member_identity.urlopen", fake_urlopen
    )
    source = HttpOaOrganizationMemberIdentitySource(
        base_url="http://nex-oa:8000/",
        service_token="signed-token",
        timeout_seconds=7.0,
    )

    result = source.resolve_candidates(tenant_id="VO00", member_hint="장수빈")

    assert captured == {
        "url": "http://nex-oa:8000/internal/v1/identity/employees:resolve-candidates",
        "body": {"tenant_id": "VO00", "member_hint": "장수빈"},
        "authorization": "Bearer signed-token",
        "timeout": 7.0,
    }
    assert result["candidates"][0]["employee_id"] == "41063541"


def test_http_oa_identity_source_fails_closed_on_malformed_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "nex_eos.organization_member_identity.urlopen",
        lambda *_args, **_kwargs: _Response(
            {"tenant_id": "OTHER", "candidates": []}
        ),
    )
    source = HttpOaOrganizationMemberIdentitySource(
        base_url="http://nex-oa:8000",
        service_token="signed-token",
    )

    with pytest.raises(EosOrganizationScopeError) as raised:
        source.resolve_candidates(tenant_id="VO00", member_hint="장수빈")

    assert raised.value.error_code == "ORGANIZATION_MEMBER_IDENTITY_UNAVAILABLE"
    assert raised.value.status_code == 503
