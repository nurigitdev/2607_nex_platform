from __future__ import annotations

import os
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from time import time
from typing import Any

from fastapi import Request
from fastapi.responses import JSONResponse
from nex_runtime import (
    DEFAULT_SERVICE_SCOPE,
    AdmittedServiceClaims,
    BoundedJwksCache,
    ServiceTokenAdmissionRuntime,
    SignedServiceTokenVerifier,
    admit_service_token_from_request,
    problem_response,
)

from nex_oa.signing_key_service import OaSigningKeyService
from nex_oa.token_validation_service import OaSignedTokenValidationService

OA_SERVICE_CLAIMS_STATE_KEY = "oa_service_claims"
OA_OPERATIONS_READ_SCOPE = "operations:read"


@dataclass(frozen=True)
class LocalOaJwksSource:
    signing_key_service: OaSigningKeyService

    def fetch_jwks(self) -> Mapping[str, Any]:
        return self.signing_key_service.jwks()


@dataclass(frozen=True)
class LocalOaTokenIntrospector:
    validation_service: OaSignedTokenValidationService

    def introspect(
        self,
        token: str,
        *,
        expected_audience: str,
        required_scopes: Sequence[str],
    ) -> Mapping[str, Any]:
        return self.validation_service.introspect(
            token,
            expected_audience=expected_audience,
            required_scopes=required_scopes,
        )


def build_oa_local_service_token_admission(
    *,
    signing_key_service: OaSigningKeyService,
    validation_service: OaSignedTokenValidationService,
    environ: Mapping[str, str] | None = None,
    clock: Callable[[], float] = time,
) -> ServiceTokenAdmissionRuntime:
    env = os.environ if environ is None else environ
    profile = env.get("NEX_SERVICE_TOKEN_ROLLOUT_PROFILE", "TEST_MOCK").strip().upper()
    if profile == "TEST_MOCK":
        return ServiceTokenAdmissionRuntime(
            expected_audience="nex-oa",
            rollout_profile=profile,
            clock=clock,
        )
    verifier = SignedServiceTokenVerifier(
        BoundedJwksCache(LocalOaJwksSource(signing_key_service), clock=clock),
        clock=clock,
        allow_startup_profile=_startup_profile_enabled(env),
        allow_p8_demo_profile=_p8_demo_profile_enabled(env),
    )
    callers = tuple(
        item.strip()
        for item in env.get("NEX_LEGACY_MOCK_CALLERS", "").split(",")
        if item.strip()
    )
    raw_deadline = env.get("NEX_MOCK_COMPATIBILITY_DEADLINE_EPOCH")
    try:
        deadline = int(raw_deadline) if raw_deadline is not None else None
    except ValueError as exc:
        raise ValueError("mock compatibility deadline must be an integer") from exc
    return ServiceTokenAdmissionRuntime(
        expected_audience="nex-oa",
        rollout_profile=profile,
        signed_verifier=verifier,
        introspector=LocalOaTokenIntrospector(validation_service),
        legacy_mock_callers=callers,
        compatibility_deadline_epoch=deadline,
        clock=clock,
    )


def _p8_demo_profile_enabled(environ: Mapping[str, str]) -> bool:
    requested = str(environ.get("NEX_P8_DEMO_SERVICE_TOKEN_PROFILE") or "").strip()
    if not requested:
        return False
    if requested != "STARTUP_24H":
        raise ValueError("P8 Demo service-token profile is unsupported")
    if (
        str(environ.get("NEX_PROFILE") or "").strip() != "staging_live"
        or str(environ.get("NEX_DEPLOYMENT_BOUNDARY") or "").strip() != "P8_DEMO"
    ):
        raise ValueError("P8 Demo service-token profile boundary is invalid")
    return True


def _startup_profile_enabled(environ: Mapping[str, str]) -> bool:
    requested = str(environ.get("NEX_SERVICE_TOKEN_BOOTSTRAP_PROFILE") or "").strip()
    if not requested:
        return False
    if requested != "STARTUP_24H":
        raise ValueError("startup service-token profile is unsupported")
    if (
        str(environ.get("NEX_PROFILE") or "").strip() != "staging_live"
        or str(environ.get("NEX_DEPLOYMENT_BOUNDARY") or "").strip()
        != "CANONICAL_PLATFORM"
    ):
        raise ValueError("startup service-token profile boundary is invalid")
    return True


def authorize_oa_service_request(
    request: Request,
    authorization: str | None,
    *,
    required_scopes: Sequence[str] = (DEFAULT_SERVICE_SCOPE,),
    route_class: str = "CREDENTIAL",
) -> JSONResponse | None:
    result = admit_service_token_from_request(
        request,
        authorization,
        expected_audience="nex-oa",
        required_scopes=required_scopes,
        route_class=route_class,
    )
    if isinstance(result, JSONResponse):
        return result
    setattr(request.state, OA_SERVICE_CLAIMS_STATE_KEY, result)
    return None


def authorize_oa_admin_service_request(
    request: Request,
    authorization: str | None,
    *,
    required_scope: str,
    compatibility_scope: str | None = None,
    route_class: str = "ADMIN",
) -> JSONResponse | None:
    denied = authorize_oa_service_request(
        request,
        authorization,
        required_scopes=(DEFAULT_SERVICE_SCOPE,),
        route_class=route_class,
    )
    if denied is not None:
        return denied
    claims = authenticated_oa_service_claims(request)
    allowed = {required_scope}
    if compatibility_scope:
        allowed.add(compatibility_scope)
    if allowed.isdisjoint(claims.scopes):
        return problem_response(
            request,
            status_code=403,
            error_code="TOKEN_SCOPE_MISSING",
            title="Authorization failed",
            detail=f"Required administrative service scope is missing: {required_scope}",
            type_uri="https://nex-platform.local/problems/authorization-failed",
        )
    return None


def authorize_oa_operations_request(
    request: Request,
    authorization: str | None,
) -> JSONResponse | None:
    result = admit_service_token_from_request(
        request,
        authorization,
        expected_audience="nex-oa",
        required_scopes=(DEFAULT_SERVICE_SCOPE, OA_OPERATIONS_READ_SCOPE),
        route_class="ADMIN",
    )
    if isinstance(result, JSONResponse):
        return result
    if result.service_id != "nex-ag":
        from nex_runtime import problem_response

        return problem_response(
            request,
            status_code=403,
            error_code="OA_OPERATIONS_CALLER_FORBIDDEN",
            title="Authorization failed",
            detail="OA trace operations are available only to NeX-AG.",
            type_uri="https://nex-platform.local/problems/authorization-failed",
        )
    setattr(request.state, OA_SERVICE_CLAIMS_STATE_KEY, result)
    return None


def authenticated_oa_service_claims(request: Request) -> AdmittedServiceClaims:
    claims = getattr(request.state, OA_SERVICE_CLAIMS_STATE_KEY, None)
    if not isinstance(claims, AdmittedServiceClaims):
        raise ValueError("a validated OA service claim is required")
    return claims
