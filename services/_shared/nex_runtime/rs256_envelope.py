"""Existing compact-JWS encoding and RSA-library primitives, without token policy."""

import base64
import json

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding

from .signed_token_verifier import (
    MAX_SIGNED_TOKEN_BYTES,
    _decode_segment,
    _json_object,
    _public_key,
)


def public_rs256_key(jwk):
    return _public_key(jwk)


def encode_rs256_envelope(*, headers, claims, private_key_ref, signing_provider):
    def segment(value):
        raw = json.dumps(
            dict(value),
            ensure_ascii=True,
            separators=(",", ":"),
            sort_keys=True,
            allow_nan=False,
        ).encode("ascii")
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")

    signing_input = f"{segment(headers)}.{segment(claims)}".encode("ascii")
    signature = signing_provider.sign_rs256(private_key_ref, signing_input)
    if not signature:
        raise ValueError("signing provider returned an empty signature")
    return (
        signing_input.decode("ascii")
        + "."
        + base64.urlsafe_b64encode(signature).rstrip(b"=").decode("ascii")
    )


def decode_rs256_envelope(token):
    if not isinstance(token, str) or len(token.encode()) > MAX_SIGNED_TOKEN_BYTES:
        raise ValueError("JWS is not bounded text")
    parts = token.split(".")
    if len(parts) != 3 or any(not p for p in parts):
        raise ValueError("JWS is malformed")
    return (
        _json_object(parts[0], "header"),
        _json_object(parts[1], "claims"),
        f"{parts[0]}.{parts[1]}".encode("ascii"),
        _decode_segment(parts[2], "signature"),
    )


def verify_rs256_signature(public_key, signing_input, signature):
    public_key.verify(signature, signing_input, padding.PKCS1v15(), hashes.SHA256())
