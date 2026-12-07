from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

PROFILE_SCHEMA_VERSION = "nex.mybee.tenant-business-foundation-profile.v1"
PROFILE_STATUS = "PRODUCT_ADMITTED"
DEFAULT_PROFILE_PATH = Path(
    "domains/mybee/config/tenant_business_foundation/profile.v1.json"
)


class TenantBusinessFoundationProfileError(ValueError):
    def __init__(self, code: str, detail: str) -> None:
        self.code = code
        self.detail = detail
        super().__init__(f"{code}: {detail}")


@dataclass(frozen=True)
class TenantBusinessFoundationProfile:
    profile_id: str
    profile_version: int
    profile_digest: str
    value: Mapping[str, Any]

    @property
    def source_admissions(self) -> Mapping[str, Any]:
        return _mapping(self.value, "source_admissions")

    @property
    def supported_currencies(self) -> tuple[str, ...]:
        values = self.value["supported_currencies"]
        assert isinstance(values, Sequence)
        return tuple(str(value) for value in values)


def load_tenant_business_foundation_profile(
    repository_root: Path,
    *,
    profile_path: Path = DEFAULT_PROFILE_PATH,
) -> TenantBusinessFoundationProfile:
    root = repository_root.resolve()
    path = (root / profile_path).resolve()
    if root not in path.parents:
        raise TenantBusinessFoundationProfileError(
            "EOS_FOUNDATION_PROFILE_PATH_INVALID",
            "profile path must remain inside the admitted repository root",
        )
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise TenantBusinessFoundationProfileError(
            "EOS_FOUNDATION_PROFILE_UNREADABLE", str(profile_path)
        ) from exc
    if not isinstance(value, Mapping):
        raise TenantBusinessFoundationProfileError(
            "EOS_FOUNDATION_PROFILE_INVALID", "profile must be an object"
        )
    profile = admit_tenant_business_foundation_profile(value)
    _admit_source_assets(root, profile)
    return profile


def admit_tenant_business_foundation_profile(
    value: Mapping[str, Any],
) -> TenantBusinessFoundationProfile:
    expected_fields = {
        "schema_version",
        "profile_id",
        "profile_version",
        "status",
        "supported_currencies",
        "legal_entity_defaults",
        "numbering",
        "default_nvt",
        "accounting_period",
        "source_admissions",
        "approval_policy_boundary",
        "profile_digest",
    }
    if set(value) != expected_fields:
        raise TenantBusinessFoundationProfileError(
            "EOS_FOUNDATION_PROFILE_FIELDS_INVALID", "root fields drifted"
        )
    if value.get("schema_version") != PROFILE_SCHEMA_VERSION:
        raise TenantBusinessFoundationProfileError(
            "EOS_FOUNDATION_PROFILE_SCHEMA_INVALID", "schema version drifted"
        )
    if value.get("status") != PROFILE_STATUS:
        raise TenantBusinessFoundationProfileError(
            "EOS_FOUNDATION_PROFILE_STATUS_INVALID", "profile is not admitted"
        )
    profile_id = _text(value, "profile_id")
    profile_version = value.get("profile_version")
    if isinstance(profile_version, bool) or not isinstance(profile_version, int):
        raise TenantBusinessFoundationProfileError(
            "EOS_FOUNDATION_PROFILE_VERSION_INVALID", "positive integer required"
        )
    if profile_version < 1:
        raise TenantBusinessFoundationProfileError(
            "EOS_FOUNDATION_PROFILE_VERSION_INVALID", "positive integer required"
        )
    currencies = value.get("supported_currencies")
    if (
        isinstance(currencies, (str, bytes))
        or not isinstance(currencies, Sequence)
        or not currencies
        or len(set(currencies)) != len(currencies)
        or any(
            not isinstance(item, str) or len(item) != 3 or item != item.upper()
            for item in currencies
        )
    ):
        raise TenantBusinessFoundationProfileError(
            "EOS_FOUNDATION_PROFILE_CURRENCIES_INVALID",
            "unique ISO-style currency codes are required",
        )
    _admit_fixed_boundaries(value)
    digest = _text(value, "profile_digest")
    expected_digest = semantic_sha256_hash_ref(
        {key: item for key, item in value.items() if key != "profile_digest"}
    )
    if digest != expected_digest:
        raise TenantBusinessFoundationProfileError(
            "EOS_FOUNDATION_PROFILE_DIGEST_MISMATCH", "profile content drifted"
        )
    return TenantBusinessFoundationProfile(
        profile_id=profile_id,
        profile_version=profile_version,
        profile_digest=digest,
        value=dict(value),
    )


def _admit_fixed_boundaries(value: Mapping[str, Any]) -> None:
    legal = _mapping(value, "legal_entity_defaults")
    if legal != {"status": "ACTIVE", "business_timezone": "Asia/Seoul"}:
        raise _boundary_error("legal entity defaults drifted")
    numbering = _mapping(value, "numbering")
    if (
        numbering.get("serial_width") != 6
        or numbering.get("annual_reset") is not True
        or set(numbering.get("kinds") or ())
        != {
            "BUSINESS_PROPOSAL",
            "SPEND_EXECUTION",
            "VOUCHER_CANDIDATE",
            "POSTED_JOURNAL",
        }
    ):
        raise _boundary_error("business numbering contract drifted")
    default_nvt = _mapping(value, "default_nvt")
    if default_nvt.get("code") != "DEFAULT" or not default_nvt.get("name"):
        raise _boundary_error("default NVT contract drifted")
    period = _mapping(value, "accounting_period")
    if period != {"initial_state": "OPEN", "calendar": "GREGORIAN_MONTH"}:
        raise _boundary_error("accounting period contract drifted")
    boundary = _mapping(value, "approval_policy_boundary")
    if boundary != {
        "tenant_configuration_required": True,
        "scenario_thresholds_forbidden": True,
        "maximum_business_stage": "CEO",
        "requester_excluded": True,
    }:
        raise _boundary_error("approval policy boundary drifted")


def _admit_source_assets(
    root: Path, profile: TenantBusinessFoundationProfile
) -> None:
    sources = profile.source_admissions
    if set(sources) != {"coa", "fx", "d12"}:
        raise _boundary_error("source admission set drifted")
    coa = _mapping(sources, "coa")
    approved_source = _load_object(root, coa.get("source_reference"))
    if semantic_sha256_hash_ref(approved_source) != coa.get("source_hash"):
        raise TenantBusinessFoundationProfileError(
            "EOS_FOUNDATION_COA_SOURCE_DRIFT", "approved COA source hash differs"
        )
    candidate = _load_object(root, coa.get("dataset_reference"))
    if semantic_sha256_hash_ref(candidate) != coa.get("dataset_hash"):
        raise TenantBusinessFoundationProfileError(
            "EOS_FOUNDATION_COA_DATASET_DRIFT", "approved COA dataset hash differs"
        )
    if (
        approved_source.get("approved_proof_hash")
        != coa.get("approval_proof_hash")
        or approved_source.get("automatic_publication_allowed") is not False
    ):
        raise _boundary_error("COA publication authority drifted")
    fx = _mapping(sources, "fx")
    fx_policy = _load_object(root, fx.get("policy_reference"))
    if fx_policy.get("policy_contract_hash") != fx.get("policy_hash"):
        raise TenantBusinessFoundationProfileError(
            "EOS_FOUNDATION_FX_POLICY_DRIFT", "FX policy hash differs"
        )
    if (
        fx_policy.get("policy_profile_id") != fx.get("profile_id")
        or fx_policy.get("source", {}).get("automatic_fetch_enabled") is not False
    ):
        raise _boundary_error("FX source authority drifted")
    d12 = _mapping(sources, "d12")
    catalog = _load_object(root, "domains/mybee/catalog/work_codes/catalog.v1.json")
    template = _load_object(root, "domains/mybee/templates/d12/required_five.json")
    if (
        catalog.get("release_attestation", {}).get("content_digest")
        != d12.get("catalog_digest")
        or template.get("release_attestation", {}).get("content_digest")
        != d12.get("template_digest")
    ):
        raise TenantBusinessFoundationProfileError(
            "EOS_FOUNDATION_D12_SOURCE_DRIFT", "D12 catalog or template drifted"
        )


def _load_object(root: Path, relative: object) -> Mapping[str, Any]:
    if not isinstance(relative, str) or not relative:
        raise _boundary_error("source reference is invalid")
    path = (root / relative).resolve()
    if root not in path.parents:
        raise _boundary_error("source reference escaped repository root")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise TenantBusinessFoundationProfileError(
            "EOS_FOUNDATION_SOURCE_UNREADABLE", relative
        ) from exc
    if not isinstance(value, Mapping):
        raise _boundary_error(f"source is not an object: {relative}")
    return value


def _mapping(value: Mapping[str, Any], field: str) -> Mapping[str, Any]:
    found = value.get(field)
    if not isinstance(found, Mapping):
        raise _boundary_error(f"{field} must be an object")
    return found


def _text(value: Mapping[str, Any], field: str) -> str:
    found = value.get(field)
    if not isinstance(found, str) or not found.strip():
        raise _boundary_error(f"{field} must be non-empty text")
    return found.strip()


def _boundary_error(detail: str) -> TenantBusinessFoundationProfileError:
    return TenantBusinessFoundationProfileError(
        "EOS_FOUNDATION_PROFILE_BOUNDARY_INVALID", detail
    )


__all__ = [
    "DEFAULT_PROFILE_PATH",
    "TenantBusinessFoundationProfile",
    "TenantBusinessFoundationProfileError",
    "admit_tenant_business_foundation_profile",
    "load_tenant_business_foundation_profile",
]
