"""Shared external RSA custody; owner adapters retain their own error contract."""

import base64
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.parse import quote, urlsplit

from .openbao_secret_resolver import (
    OpenBaoSecretResolverError,
    UrllibOpenBaoTransport,
    load_openbao_client_settings,
)

OPENBAO_TRANSIT_PROVIDER_ID = "openbao"
OPENBAO_TRANSIT_MOUNT = "transit"
MAX_SIGNING_INPUT_BYTES = 16_384
RSA_3072_SIGNATURE_BYTES = 384
_REFERENCE = re.compile(
    r"^/transit/keys/(?P<key>[a-z][a-z0-9-]{1,63})/versions/(?P<version>[1-9][0-9]*)$"
)
_SIGNATURE = re.compile(
    r"^vault:v(?P<version>[1-9][0-9]*):(?P<value>[A-Za-z0-9+/]+={0,2})$"
)


class TransitSigningError(ValueError):
    pass


def _error(kind, message):
    return TransitSigningError(message)


class OpenBaoTransitTransport(Protocol):
    def request(
        self,
        method: str,
        path: str,
        *,
        token: str | None = None,
        payload: Mapping[str, Any] | None = None,
    ) -> Mapping[str, Any]: ...


class OpenBaoTransportFactory(Protocol):
    def __call__(
        self, address: str, *, ca_certificate_file: Any, timeout_seconds: float
    ) -> OpenBaoTransitTransport: ...


@dataclass(frozen=True)
class OpenBaoTransitKeyReference:
    key_name: str
    key_version: int


def parse_openbao_transit_key_reference(value, *, error=_error):
    if not isinstance(value, str) or not value:
        raise error("custody", "OpenBao Transit key reference is invalid")
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError:
        raise error("custody", "OpenBao Transit key reference is invalid") from None
    match = _REFERENCE.fullmatch(parsed.path)
    if (
        parsed.scheme != "vault"
        or parsed.hostname != OPENBAO_TRANSIT_PROVIDER_ID
        or parsed.username is not None
        or parsed.password is not None
        or port is not None
        or parsed.query
        or parsed.fragment
        or match is None
    ):
        raise error("custody", "OpenBao Transit key reference is invalid")
    return OpenBaoTransitKeyReference(match.group("key"), int(match.group("version")))


def _valid_credential(value):
    return (
        isinstance(value, str)
        and 8 <= len(value) <= 4096
        and not any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in value)
    )


class OpenBaoTransitRsaSigningProvider:
    error = staticmethod(_error)
    error_type = TransitSigningError

    def __init__(self, transport, token, *, role_id=None, secret_id=None):
        if not _valid_credential(token):
            raise self.error("custody", "OpenBao Transit client token is invalid")
        if (role_id is None) != (secret_id is None) or (
            role_id is not None
            and (not _valid_credential(role_id) or not _valid_credential(secret_id))
        ):
            raise self.error("custody", "OpenBao Transit AppRole credential is invalid")
        self._transport, self._token = transport, token
        self._role_id, self._secret_id = role_id, secret_id
        self._closed = False

    @classmethod
    def authenticate(cls, transport, *, role_id, secret_id):
        if not _valid_credential(role_id) or not _valid_credential(secret_id):
            raise cls.error("custody", "OpenBao Transit AppRole credential is invalid")
        return cls(
            transport,
            cls._login(transport, role_id, secret_id),
            role_id=role_id,
            secret_id=secret_id,
        )

    @classmethod
    def _login(cls, transport, role, secret):
        try:
            response = transport.request(
                "POST",
                "/v1/auth/approle/login",
                payload={"role_id": role, "secret_id": secret},
            )
        except Exception as exc:
            raise cls.error("custody", "OpenBao Transit request failed") from exc
        auth = response.get("auth")
        token = auth.get("client_token") if isinstance(auth, Mapping) else None
        if not _valid_credential(token):
            raise cls.error("custody", "OpenBao Transit AppRole login failed")
        return token

    def sign_rs256(self, private_key_ref, signing_input):
        if self._closed:
            raise self.error("custody", "OpenBao Transit signer is closed")
        reference = parse_openbao_transit_key_reference(
            private_key_ref, error=self.error
        )
        if (
            not isinstance(signing_input, bytes)
            or not signing_input
            or len(signing_input) > MAX_SIGNING_INPUT_BYTES
        ):
            raise self.error("signing", "signing input is invalid")
        payload = {
            "input": base64.b64encode(signing_input).decode("ascii"),
            "key_version": reference.key_version,
            "prehashed": False,
            "signature_algorithm": "pkcs1v15",
        }
        response = self._request_signature(reference, payload)
        data = response.get("data")
        encoded = data.get("signature") if isinstance(data, Mapping) else None
        match = _SIGNATURE.fullmatch(encoded) if isinstance(encoded, str) else None
        if match is None or int(match.group("version")) != reference.key_version:
            raise self.error("custody", "OpenBao Transit signature response is invalid")
        try:
            signature = base64.b64decode(match.group("value"), validate=True)
        except (ValueError, TypeError):
            raise self.error(
                "custody", "OpenBao Transit signature response is invalid"
            ) from None
        if len(signature) != RSA_3072_SIGNATURE_BYTES:
            raise self.error("custody", "OpenBao Transit signature size is invalid")
        return signature

    def _request_signature(self, reference, payload):
        path = f"/v1/{OPENBAO_TRANSIT_MOUNT}/sign/{quote(reference.key_name, safe='-')}/sha2-256"
        try:
            return self._transport.request(
                "POST", path, token=self._token, payload=payload
            )
        except self.error_type:
            raise
        except Exception as first_error:
            if self._role_id is None or self._secret_id is None:
                raise self.error(
                    "custody", "OpenBao Transit request failed"
                ) from first_error
            try:
                self._token = self._login(
                    self._transport, self._role_id, self._secret_id
                )
                return self._transport.request(
                    "POST", path, token=self._token, payload=payload
                )
            except self.error_type:
                raise
            except Exception as retry_error:
                raise self.error(
                    "custody", "OpenBao Transit request failed"
                ) from retry_error

    def close(self):
        if self._closed:
            return
        try:
            self._transport.request(
                "POST", "/v1/auth/token/revoke-self", token=self._token, payload={}
            )
        except Exception as exc:
            raise self.error("custody", "OpenBao Transit request failed") from exc
        self._token, self._closed = "", True


def build_transit_signing_provider(
    environ,
    *,
    credential_prefix,
    require_dedicated=False,
    provider_class=OpenBaoTransitRsaSigningProvider,
    transport_factory=UrllibOpenBaoTransport,
):
    error = provider_class.error
    if str(environ.get("NEX_PROFILE") or "").strip().lower() not in {
        "staging_live",
        "production",
    }:
        raise error(
            "custody", "OpenBao Transit signing requires a production-shaped profile"
        )
    try:
        env = dict(environ)
        role = str(env.get(credential_prefix + "_ROLE_ID_FILE") or "").strip()
        secret = str(env.get(credential_prefix + "_SECRET_ID_FILE") or "").strip()
        if bool(role) != bool(secret) or (require_dedicated and not role):
            raise OpenBaoSecretResolverError(
                "OpenBao Transit credential file settings are incomplete"
            )
        if role:
            env.update(NEX_OPENBAO_ROLE_ID_FILE=role, NEX_OPENBAO_SECRET_ID_FILE=secret)
        settings = load_openbao_client_settings(env)
        transport = transport_factory(
            settings.address,
            ca_certificate_file=settings.ca_certificate_file,
            timeout_seconds=settings.timeout_seconds,
        )
        return provider_class.authenticate(
            transport, role_id=settings.role_id, secret_id=settings.secret_id
        )
    except provider_class.error_type:
        raise
    except (OpenBaoSecretResolverError, OSError, ValueError, TypeError) as exc:
        raise error("custody", "OpenBao Transit configuration is unavailable") from exc
