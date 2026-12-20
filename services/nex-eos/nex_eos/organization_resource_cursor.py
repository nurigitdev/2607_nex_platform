from __future__ import annotations

import base64
import hashlib
import hmac
import json
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from nex_runtime.semantic_hashes import canonical_json, validate_hash_ref

ORGANIZATION_RESOURCE_CURSOR_SCHEMA = "eos.organization-resource-cursor.v1"


class EosOrganizationResourceCursorError(RuntimeError):
    def __init__(self, error_code: str, detail: str, *, status_code: int) -> None:
        self.error_code = error_code
        self.detail = detail
        self.status_code = status_code
        self.retryable = False
        super().__init__(detail)


class EosOrganizationResourceCursorCodec:
    def __init__(self, secret: bytes) -> None:
        if not isinstance(secret, bytes) or len(secret) < 32:
            raise ValueError("cursor secret must contain at least 32 bytes")
        self._secret = secret

    def encode(
        self,
        *,
        tenant_id: str,
        subject_id: str,
        resource_kind: str,
        selector_hash: str,
        authority_revision: str,
        last_occurred_at: datetime,
        last_resource_key: str,
    ) -> str:
        payload = {
            "schema_version": ORGANIZATION_RESOURCE_CURSOR_SCHEMA,
            "tenant_id": tenant_id,
            "subject_id": subject_id,
            "resource_kind": resource_kind,
            "selector_hash": validate_hash_ref(selector_hash),
            "authority_revision": validate_hash_ref(authority_revision),
            "last_occurred_at": _iso(last_occurred_at),
            "last_resource_key": _text(last_resource_key),
        }
        body = canonical_json(payload).encode("utf-8")
        signature = hmac.new(self._secret, body, hashlib.sha256).hexdigest()
        envelope = canonical_json({"payload": payload, "signature": signature})
        return base64.urlsafe_b64encode(envelope.encode()).decode().rstrip("=")

    def decode(
        self,
        value: str,
        *,
        tenant_id: str,
        subject_id: str,
        resource_kind: str,
        selector_hash: str,
        authority_revision: str,
    ) -> tuple[datetime, str]:
        payload = self._payload(value)
        expected = {
            "schema_version": ORGANIZATION_RESOURCE_CURSOR_SCHEMA,
            "tenant_id": tenant_id,
            "subject_id": subject_id,
            "resource_kind": resource_kind,
            "selector_hash": validate_hash_ref(selector_hash),
            "authority_revision": validate_hash_ref(authority_revision),
        }
        if any(payload.get(key) != item for key, item in expected.items()):
            raise _cursor_error("ORGANIZATION_RESOURCE_CURSOR_BINDING_DRIFT")
        return _aware(payload.get("last_occurred_at")), _text(
            payload.get("last_resource_key")
        )

    def inspect(
        self,
        value: str,
        *,
        tenant_id: str,
        subject_id: str,
        resource_kind: str,
    ) -> dict[str, Any]:
        payload = self._payload(value)
        if (
            payload.get("schema_version") != ORGANIZATION_RESOURCE_CURSOR_SCHEMA
            or payload.get("tenant_id") != tenant_id
            or payload.get("subject_id") != subject_id
            or payload.get("resource_kind") != resource_kind
        ):
            raise _cursor_error("ORGANIZATION_RESOURCE_CURSOR_BINDING_DRIFT")
        return {
            "selector_hash": validate_hash_ref(payload.get("selector_hash")),
            "authority_revision": validate_hash_ref(payload.get("authority_revision")),
            "last_occurred_at": _aware(payload.get("last_occurred_at")),
            "last_resource_key": _text(payload.get("last_resource_key")),
        }

    def _payload(self, value: str) -> Mapping[str, Any]:
        try:
            padded = value + "=" * (-len(value) % 4)
            envelope = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
            payload = envelope["payload"]
            supplied = envelope["signature"]
            expected = hmac.new(
                self._secret,
                canonical_json(payload).encode("utf-8"),
                hashlib.sha256,
            ).hexdigest()
        except (
            ValueError,
            UnicodeDecodeError,
            json.JSONDecodeError,
            KeyError,
            TypeError,
        ) as exc:
            raise _cursor_error("ORGANIZATION_RESOURCE_CURSOR_INVALID") from exc
        if (
            not isinstance(payload, Mapping)
            or not isinstance(supplied, str)
            or not hmac.compare_digest(supplied, expected)
        ):
            raise _cursor_error("ORGANIZATION_RESOURCE_CURSOR_INVALID")
        return payload


def _iso(value: datetime) -> str:
    return _aware(value).isoformat(timespec="microseconds")


def _aware(value: Any) -> datetime:
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise _cursor_error("ORGANIZATION_RESOURCE_CURSOR_INVALID") from exc
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise _cursor_error("ORGANIZATION_RESOURCE_CURSOR_INVALID")
    return value.astimezone(UTC)


def _text(value: Any) -> str:
    normalized = str(value or "").strip()
    if not normalized or len(normalized) > 256:
        raise _cursor_error("ORGANIZATION_RESOURCE_CURSOR_INVALID")
    return normalized


def _cursor_error(code: str) -> EosOrganizationResourceCursorError:
    return EosOrganizationResourceCursorError(
        code,
        "Organization resource cursor is invalid or no longer authoritative",
        status_code=409 if code.endswith("DRIFT") else 422,
    )


__all__ = [
    "ORGANIZATION_RESOURCE_CURSOR_SCHEMA",
    "EosOrganizationResourceCursorCodec",
    "EosOrganizationResourceCursorError",
]
