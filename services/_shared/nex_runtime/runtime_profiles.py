from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .topology import RUNTIME_PROFILES, RuntimeModes

PROFILE_MODE_ENV = {
    "persistence": "NEX_PERSISTENCE_MODE",
    "provider": "NEX_MO_PROVIDER_MODE",
    "trust": "NEX_SERVICE_TOKEN_ROLLOUT_PROFILE",
    "ag_projection": "NEX_AG_OPERATIONS_SOURCE_MODE",
}
AE_AUTH_SESSION_MODE_ENV = "NEX_AE_AUTH_SESSION_MODE"
AE_SESSION_COOKIE_SECURE_ENV = "NEX_AE_SESSION_COOKIE_SECURE"
DATABASE_ENV_NAMES = (
    "NEX_OA_DATABASE_URL",
    "NEX_AG_DATABASE_URL",
    "NEX_AE_DATABASE_URL",
    "NEX_CX_DATABASE_URL",
    "NEX_MO_DATABASE_URL",
)
TEST_DATABASE_ENV_NAMES = tuple(
    name.replace("_DATABASE_URL", "_TEST_DATABASE_URL") for name in DATABASE_ENV_NAMES
)
CURRENT_DATABASE_ENV_NAMES = (
    *DATABASE_ENV_NAMES,
    "NEX_WC_DATABASE_URL",
    "NEX_EOS_DATABASE_URL",
    "NEX_WA_DATABASE_URL",
    "NEX_HR_DATABASE_URL",
)
CURRENT_TEST_DATABASE_ENV_NAMES = tuple(
    name.replace("_DATABASE_URL", "_TEST_DATABASE_URL")
    for name in CURRENT_DATABASE_ENV_NAMES
)
SIGNED_TRUST_ENV_NAMES = (
    "NEX_OA_INTROSPECTION_SERVICE_TOKEN",
    "NEX_AE_TO_OA_SERVICE_TOKEN",
    "NEX_AE_TO_CX_SERVICE_TOKEN",
    "NEX_CX_TO_MO_SERVICE_TOKEN",
    "NEX_AG_TO_OA_SERVICE_TOKEN",
    "NEX_AG_TO_AE_SERVICE_TOKEN",
    "NEX_AG_TO_CX_SERVICE_TOKEN",
    "NEX_AG_TO_MO_SERVICE_TOKEN",
)
CURRENT_SIGNED_TRUST_ENV_NAMES = (
    *SIGNED_TRUST_ENV_NAMES,
    "NEX_AG_TO_AG_SERVICE_TOKEN",
    "NEX_AG_TO_WC_SERVICE_TOKEN",
    "NEX_AG_TO_EOS_SERVICE_TOKEN",
    "NEX_AG_TO_WA_SERVICE_TOKEN",
    "NEX_AG_TO_HR_SERVICE_TOKEN",
    "NEX_WC_TO_AE_SERVICE_TOKEN",
    "NEX_WC_TO_OA_SERVICE_TOKEN",
    "NEX_EOS_TO_AE_SERVICE_TOKEN",
    "NEX_AE_TO_WA_SERVICE_TOKEN",
    "NEX_WA_TO_AE_SERVICE_TOKEN",
    "NEX_WA_TO_WC_SERVICE_TOKEN",
    "NEX_WA_TO_OA_SERVICE_TOKEN",
    "NEX_WA_TO_EOS_SERVICE_TOKEN",
    "NEX_HR_TO_OA_SERVICE_TOKEN",
    "NEX_HR_TO_EOS_SERVICE_TOKEN",
    "NEX_HR_TO_WC_SERVICE_TOKEN",
    "NEX_HR_TO_AE_SERVICE_TOKEN",
    "NEX_AE_TO_HR_SERVICE_TOKEN",
    "NEX_EOS_TO_HR_SERVICE_TOKEN",
    "NEX_WC_TO_HR_SERVICE_TOKEN",
)
SERVICE_ENDPOINT_ENV_NAMES = (
    "NEX_OA_BASE_URL",
    "NEX_AG_BASE_URL",
    "NEX_AE_API_BASE_URL",
    "NEX_CX_BASE_URL",
    "NEX_MO_BASE_URL",
    "NEX_AE_WEB_BASE_URL",
)
CURRENT_SERVICE_ENDPOINT_ENV_NAMES = (
    *SERVICE_ENDPOINT_ENV_NAMES[:-1],
    "NEX_WC_BASE_URL",
    "NEX_EOS_BASE_URL",
    "NEX_WA_BASE_URL",
    "NEX_HR_BASE_URL",
    "NEX_WC_AE_BASE_URL",
    "NEX_WC_OA_BASE_URL",
    SERVICE_ENDPOINT_ENV_NAMES[-1],
)
LIVE_PROVIDER_ENV_NAMES = (
    "NEX_MO_REMOTE_EMBEDDING_URL",
    "NEX_MO_REMOTE_EMBEDDING_API_KEY",
    "NEX_MO_REMOTE_RERANKER_URL",
    "NEX_MO_REMOTE_RERANKER_API_KEY",
    "NEX_MO_VLLM_BASE_URL",
    "NEX_MO_VLLM_API_KEY",
)
PLACEHOLDER_MARKERS = ("<password>", "<secret>", "changeme", "change-me")


class RuntimeProfileError(ValueError):
    def __init__(self, errors: tuple[str, ...]) -> None:
        self.errors = errors
        super().__init__("; ".join(errors))


@dataclass(frozen=True)
class RuntimeProfileResolution:
    profile: str
    modes: RuntimeModes
    required_environment_names: tuple[str, ...]
    protected: bool


PROFILE_MODES = {
    "local_mock": RuntimeModes("memory", "mock", "test_mock", "memory"),
    "test": RuntimeModes("postgres", "mock", "signed", "api"),
    "local_live": RuntimeModes("postgres", "live", "signed", "api"),
    "staging_live": RuntimeModes("postgres", "live", "signed", "api"),
    "production": RuntimeModes("postgres", "live", "signed", "api"),
}


def resolve_runtime_profile(
    profile: str | None = None,
    *,
    environ: Mapping[str, str] | None = None,
) -> RuntimeProfileResolution:
    env = os.environ if environ is None else environ
    selected = (profile or env.get("NEX_PROFILE") or "local_mock").strip()
    if selected not in RUNTIME_PROFILES:
        raise RuntimeProfileError((f"unsupported runtime profile: {selected}",))

    modes = PROFILE_MODES[selected]
    required = _required_environment_names(selected)
    errors = _mode_conflicts(env, modes)
    errors.extend(
        f"required environment is missing or placeholder: {name}"
        for name in required
        if _missing_or_placeholder(env.get(name))
    )
    if selected != "local_mock" and modes.ag_projection != "api":
        errors.append("protected profiles require service API projections")
    if errors:
        raise RuntimeProfileError(tuple(errors))
    return RuntimeProfileResolution(
        profile=selected,
        modes=modes,
        required_environment_names=required,
        protected=selected != "local_mock",
    )


def resolve_current_runtime_profile(
    profile: str | None = None,
    *,
    environ: Mapping[str, str] | None = None,
) -> RuntimeProfileResolution:
    """Resolve the promoted P9 profile without mutating frozen S142 semantics."""
    env = os.environ if environ is None else environ
    selected = (profile or env.get("NEX_PROFILE") or "local_mock").strip()
    if selected not in RUNTIME_PROFILES:
        raise RuntimeProfileError((f"unsupported runtime profile: {selected}",))

    modes = PROFILE_MODES[selected]
    required = _current_required_environment_names(selected)
    errors = _mode_conflicts(env, modes)
    errors.extend(
        f"required environment is missing or placeholder: {name}"
        for name in required
        if _missing_or_placeholder(env.get(name))
    )
    if selected != "local_mock" and modes.ag_projection != "api":
        errors.append("protected profiles require service API projections")
    if errors:
        raise RuntimeProfileError(tuple(errors))
    return RuntimeProfileResolution(
        profile=selected,
        modes=modes,
        required_environment_names=required,
        protected=selected != "local_mock",
    )


def runtime_profile_environment_overlay(profile: str) -> dict[str, str]:
    try:
        modes = PROFILE_MODES[profile]
    except KeyError as exc:
        raise RuntimeProfileError((f"unsupported runtime profile: {profile}",)) from exc
    return {
        "NEX_PROFILE": profile,
        PROFILE_MODE_ENV["persistence"]: modes.persistence,
        PROFILE_MODE_ENV["provider"]: modes.provider,
        PROFILE_MODE_ENV["trust"]: (
            "TEST_MOCK" if modes.trust == "test_mock" else "SIGNED_ONLY"
        ),
        PROFILE_MODE_ENV["ag_projection"]: modes.ag_projection,
        AE_AUTH_SESSION_MODE_ENV: "mock" if profile == "local_mock" else "oa",
        AE_SESSION_COOKIE_SECURE_ENV: (
            "true"
            if profile in {"local_live", "staging_live", "production"}
            else "false"
        ),
    }


def runtime_profile_required_environment_names(profile: str) -> tuple[str, ...]:
    if profile not in RUNTIME_PROFILES:
        raise RuntimeProfileError((f"unsupported runtime profile: {profile}",))
    return _required_environment_names(profile)


def current_runtime_profile_required_environment_names(
    profile: str,
) -> tuple[str, ...]:
    if profile not in RUNTIME_PROFILES:
        raise RuntimeProfileError((f"unsupported runtime profile: {profile}",))
    return _current_required_environment_names(profile)


def runtime_profile_public_projection(
    resolution: RuntimeProfileResolution,
) -> dict[str, Any]:
    return {
        "schema_version": "platform_runtime_profile_resolution.v1",
        "profile": resolution.profile,
        "protected": resolution.protected,
        "modes": {
            "persistence": resolution.modes.persistence,
            "provider": resolution.modes.provider,
            "trust": resolution.modes.trust,
            "ag_projection": resolution.modes.ag_projection,
        },
        "required_environment_names": list(resolution.required_environment_names),
        "required_environment_count": len(resolution.required_environment_names),
    }


def _required_environment_names(profile: str) -> tuple[str, ...]:
    if profile == "local_mock":
        return ()
    database_names = (
        TEST_DATABASE_ENV_NAMES if profile == "test" else DATABASE_ENV_NAMES
    )
    provider_names = (
        LIVE_PROVIDER_ENV_NAMES if PROFILE_MODES[profile].provider == "live" else ()
    )
    return (
        *database_names,
        *SERVICE_ENDPOINT_ENV_NAMES,
        *SIGNED_TRUST_ENV_NAMES,
        *provider_names,
    )


def _current_required_environment_names(profile: str) -> tuple[str, ...]:
    if profile == "local_mock":
        return ()
    database_names = (
        CURRENT_TEST_DATABASE_ENV_NAMES
        if profile == "test"
        else CURRENT_DATABASE_ENV_NAMES
    )
    provider_names = (
        LIVE_PROVIDER_ENV_NAMES if PROFILE_MODES[profile].provider == "live" else ()
    )
    return (
        *database_names,
        *CURRENT_SERVICE_ENDPOINT_ENV_NAMES,
        *CURRENT_SIGNED_TRUST_ENV_NAMES,
        *provider_names,
    )


def _mode_conflicts(env: Mapping[str, str], modes: RuntimeModes) -> list[str]:
    expected = {
        PROFILE_MODE_ENV["persistence"]: modes.persistence,
        PROFILE_MODE_ENV["provider"]: modes.provider,
        PROFILE_MODE_ENV["trust"]: (
            "TEST_MOCK" if modes.trust == "test_mock" else "SIGNED_ONLY"
        ),
        PROFILE_MODE_ENV["ag_projection"]: modes.ag_projection,
        AE_AUTH_SESSION_MODE_ENV: "mock" if modes.trust == "test_mock" else "oa",
        AE_SESSION_COOKIE_SECURE_ENV: ("true" if modes.provider == "live" else "false"),
    }
    errors = []
    for name, value in expected.items():
        configured = env.get(name)
        if configured and configured.strip().upper() != value.upper():
            errors.append(f"runtime profile conflicts with {name}")
    return errors


def _missing_or_placeholder(value: str | None) -> bool:
    if value is None or not value.strip():
        return True
    normalized = value.strip().lower()
    return any(marker in normalized for marker in PLACEHOLDER_MARKERS)
