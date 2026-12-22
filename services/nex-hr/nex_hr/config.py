from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass

SERVICE_ID = "nex-hr"
DATABASE_ENV = "NEX_HR_DATABASE_URL"
SUPPORTED_PROFILES = frozenset(
    {"local_mock", "test", "local_live", "staging_live", "production"}
)
_IDENTITY_VALUE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:+-]{0,127}$")


class HrConfigurationError(ValueError):
    pass


@dataclass(frozen=True)
class HrSettings:
    service_id: str
    profile: str
    version: str
    build_sha: str
    database_env: str = DATABASE_ENV

    def public_projection(self) -> dict[str, str]:
        return {
            "service_id": self.service_id,
            "profile": self.profile,
            "version": self.version,
            "build_sha": self.build_sha,
            "database_env": self.database_env,
        }


def load_hr_settings(environ: Mapping[str, str] | None = None) -> HrSettings:
    env = os.environ if environ is None else environ
    service_id = _required(env.get("NEX_HR_SERVICE_ID", SERVICE_ID), "service id")
    if service_id != SERVICE_ID:
        raise HrConfigurationError("NEX_HR_SERVICE_ID must be nex-hr")
    profile = _required(env.get("NEX_PROFILE", "local_mock"), "runtime profile")
    if profile not in SUPPORTED_PROFILES:
        raise HrConfigurationError(f"unsupported HR runtime profile: {profile}")
    version = _identity(env.get("NEX_VERSION", "2.1.0-w80-ca00za2"), "version")
    build_sha = _identity(env.get("NEX_BUILD_SHA", "local"), "build sha")
    return HrSettings(service_id, profile, version, build_sha)


def _required(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise HrConfigurationError(f"HR {field} must be a non-empty string")
    if value != value.strip():
        raise HrConfigurationError(f"HR {field} must not contain outer whitespace")
    return value


def _identity(value: object, field: str) -> str:
    normalized = _required(value, field)
    if _IDENTITY_VALUE.fullmatch(normalized) is None:
        raise HrConfigurationError(f"HR {field} has an invalid format")
    return normalized
