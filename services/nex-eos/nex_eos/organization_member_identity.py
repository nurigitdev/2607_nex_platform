from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .organization_scope import EosOrganizationScopeError


class HttpOaOrganizationMemberIdentitySource:
    def __init__(
        self,
        *,
        base_url: str,
        service_token: str,
        timeout_seconds: float = 10.0,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._service_token = service_token.strip()
        self._timeout_seconds = timeout_seconds

    def resolve_candidates(
        self,
        *,
        tenant_id: str,
        member_hint: str,
    ) -> Mapping[str, Any]:
        if not self._service_token:
            raise _unavailable("OA service token is not configured")
        body = json.dumps(
            {"tenant_id": tenant_id, "member_hint": member_hint},
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        request = Request(
            self._base_url
            + "/internal/v1/identity/employees:resolve-candidates",
            data=body,
            method="POST",
            headers={
                "Authorization": f"Bearer {self._service_token}",
                "Accept": "application/json",
                "Content-Type": "application/json; charset=utf-8",
                "Cache-Control": "no-store, max-age=0",
                "Pragma": "no-cache",
            },
        )
        try:
            with urlopen(request, timeout=self._timeout_seconds) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            raise _unavailable(
                "OA employee candidate resolution was denied or unavailable",
                retryable=exc.code >= 500,
            ) from exc
        except (URLError, TimeoutError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise _unavailable(
                "OA employee candidate resolution is unavailable",
                retryable=True,
            ) from exc
        if (
            not isinstance(payload, Mapping)
            or payload.get("tenant_id") != tenant_id
            or not isinstance(payload.get("candidates"), list)
            or not isinstance(payload.get("source_revision"), str)
        ):
            raise _unavailable("OA employee candidate response is malformed")
        return payload


def _unavailable(
    detail: str,
    *,
    retryable: bool = False,
) -> EosOrganizationScopeError:
    return EosOrganizationScopeError(
        "ORGANIZATION_MEMBER_IDENTITY_UNAVAILABLE",
        detail,
        status_code=503,
        retryable=retryable,
    )
