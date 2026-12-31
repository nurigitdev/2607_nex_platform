"""OA compatibility adapter over shared external Transit custody."""

from nex_runtime.openbao_secret_resolver import UrllibOpenBaoTransport
from nex_runtime.openbao_transit_signer import (
    MAX_SIGNING_INPUT_BYTES,
    OPENBAO_TRANSIT_MOUNT,
    OPENBAO_TRANSIT_PROVIDER_ID,
    RSA_3072_SIGNATURE_BYTES,
    OpenBaoTransitKeyReference,
    OpenBaoTransitRsaSigningProvider,
    OpenBaoTransitTransport,
    OpenBaoTransportFactory,
    build_transit_signing_provider,
)
from nex_runtime.openbao_transit_signer import (
    parse_openbao_transit_key_reference as _parse_reference,
)

from nex_oa.signed_tokens import OaSignedTokenError

__all__ = [
    "MAX_SIGNING_INPUT_BYTES",
    "OPENBAO_TRANSIT_MOUNT",
    "OPENBAO_TRANSIT_PROVIDER_ID",
    "RSA_3072_SIGNATURE_BYTES",
    "OpenBaoTransitKeyReference",
    "OpenBaoTransitOaRsaSigningProvider",
    "OpenBaoTransitTransport",
    "OpenBaoTransportFactory",
    "build_openbao_transit_signing_provider",
    "parse_openbao_transit_key_reference",
]


class OpenBaoTransitOaRsaSigningProvider(OpenBaoTransitRsaSigningProvider):
    error_type = OaSignedTokenError

    @staticmethod
    def error(kind, message):
        return OaSignedTokenError(
            "oa.token_signing_invalid"
            if kind == "signing"
            else "oa.signing_key_custody_unavailable",
            message,
            400 if kind == "signing" else 503,
        )


def parse_openbao_transit_key_reference(value):
    return _parse_reference(value, error=OpenBaoTransitOaRsaSigningProvider.error)


def build_openbao_transit_signing_provider(
    environ, *, transport_factory=UrllibOpenBaoTransport
):
    return build_transit_signing_provider(
        environ,
        credential_prefix="NEX_OA_TRANSIT",
        provider_class=OpenBaoTransitOaRsaSigningProvider,
        transport_factory=transport_factory,
    )
