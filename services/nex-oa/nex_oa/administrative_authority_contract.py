from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

ADMINISTRATIVE_AUTHORITY_CONTRACT_VERSION = "oa_administrative_authority.v1.2"
ADMINISTRATIVE_DOMAINS = frozenset({"PLATFORM", "TENANT", "NONE"})
AUTHORITY_KINDS = frozenset({"OBSERVE", "CONTROL", "ADMIN"})
STORAGE_ACTIONS = frozenset({"REUSE", "ALTER", "ADD"})
KNOWN_SERVICES = frozenset(
    {
        "nex-oa",
        "nex-ag",
        "nex-ae-api",
        "nex-cx",
        "nex-mo",
        "nex-eos",
    }
)
_CODE = re.compile(r"^[A-Z][A-Z0-9_]{1,95}$")
_SCOPE = re.compile(r"^[a-z][a-z0-9]*(?::[a-z][a-z0-9]*){2}$")
_TABLE = re.compile(r"^[a-z][a-z0-9_]{2,29}$")


@dataclass(frozen=True)
class AdministrativeScope:
    scope: str
    domain: str
    authority_kind: str
    tenant_binding_required: bool
    delegable_by: tuple[str, ...]

    def to_wire(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class AdministrativeActor:
    actor_code: str
    domain: str
    scopes: tuple[str, ...]
    delegable_scopes: tuple[str, ...]
    tenant_binding_required: bool
    shared_deployment_control_allowed: bool
    protected_content_access_implied: bool = False

    def to_wire(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class AdministrativeRouteClass:
    route_class: str
    owner_service: str
    authority_kind: str
    required_scope: str
    tenant_binding_required: bool
    browser_direct_allowed: bool = False

    def to_wire(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class AdministrativeDataOrigin:
    fact_code: str
    owner_service: str
    projection_service: str
    tenant_attribution: str
    private_payload_allowed: bool

    def to_wire(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class AdministrativeStorageDecision:
    concern: str
    owner_service: str
    action: str
    table_name: str
    decision: str

    def to_wire(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class LegacyAdministrativeSurface:
    surface_code: str
    source_path: str
    source_anchor: str
    retirement_rule: str

    def to_wire(self) -> dict[str, Any]:
        return asdict(self)


ADMINISTRATIVE_SCOPES = (
    AdministrativeScope(
        "platform:tenant:read", "PLATFORM", "OBSERVE", False, ("PLATFORM_ADMIN",)
    ),
    AdministrativeScope(
        "platform:tenant:admin", "PLATFORM", "ADMIN", False, ("PLATFORM_ADMIN",)
    ),
    AdministrativeScope(
        "platform:identity:read", "PLATFORM", "OBSERVE", False, ("PLATFORM_ADMIN",)
    ),
    AdministrativeScope(
        "platform:operations:observe",
        "PLATFORM",
        "OBSERVE",
        False,
        ("PLATFORM_ADMIN", "PLATFORM_OPERATOR"),
    ),
    AdministrativeScope(
        "platform:operations:control",
        "PLATFORM",
        "CONTROL",
        False,
        ("PLATFORM_ADMIN", "PLATFORM_OPERATOR"),
    ),
    AdministrativeScope(
        "platform:audit:read", "PLATFORM", "OBSERVE", False, ("PLATFORM_ADMIN",)
    ),
    AdministrativeScope(
        "tenant:identity:read",
        "TENANT",
        "OBSERVE",
        True,
        ("PLATFORM_ADMIN", "TENANT_ADMIN"),
    ),
    AdministrativeScope(
        "tenant:identity:admin",
        "TENANT",
        "ADMIN",
        True,
        ("PLATFORM_ADMIN", "TENANT_ADMIN"),
    ),
    AdministrativeScope(
        "tenant:authorization:read",
        "TENANT",
        "OBSERVE",
        True,
        ("PLATFORM_ADMIN", "TENANT_ADMIN"),
    ),
    AdministrativeScope(
        "tenant:authorization:admin",
        "TENANT",
        "ADMIN",
        True,
        ("PLATFORM_ADMIN", "TENANT_ADMIN"),
    ),
    AdministrativeScope(
        "tenant:organization:read",
        "TENANT",
        "OBSERVE",
        True,
        ("PLATFORM_ADMIN", "TENANT_ADMIN"),
    ),
    AdministrativeScope(
        "tenant:organization:admin",
        "TENANT",
        "ADMIN",
        True,
        ("PLATFORM_ADMIN", "TENANT_ADMIN"),
    ),
    AdministrativeScope(
        "tenant:foundation:read",
        "TENANT",
        "OBSERVE",
        True,
        ("PLATFORM_ADMIN", "TENANT_ADMIN"),
    ),
    AdministrativeScope(
        "tenant:foundation:admin",
        "TENANT",
        "ADMIN",
        True,
        ("PLATFORM_ADMIN", "TENANT_ADMIN"),
    ),
    AdministrativeScope(
        "tenant:audit:read",
        "TENANT",
        "OBSERVE",
        True,
        ("PLATFORM_ADMIN", "TENANT_ADMIN", "TENANT_OPERATOR"),
    ),
    AdministrativeScope(
        "tenant:operations:observe",
        "TENANT",
        "OBSERVE",
        True,
        ("PLATFORM_ADMIN", "TENANT_ADMIN", "TENANT_OPERATOR"),
    ),
)

_SCOPE_BY_NAME = {item.scope: item for item in ADMINISTRATIVE_SCOPES}

ADMINISTRATIVE_ACTORS = (
    AdministrativeActor(
        "PLATFORM_ADMIN",
        "PLATFORM",
        tuple(item.scope for item in ADMINISTRATIVE_SCOPES),
        tuple(item.scope for item in ADMINISTRATIVE_SCOPES),
        False,
        True,
    ),
    AdministrativeActor(
        "PLATFORM_OPERATOR",
        "PLATFORM",
        (
            "platform:operations:observe",
            "platform:operations:control",
        ),
        (),
        False,
        True,
    ),
    AdministrativeActor(
        "TENANT_ADMIN",
        "TENANT",
        (
            "tenant:identity:read",
            "tenant:identity:admin",
            "tenant:authorization:read",
            "tenant:authorization:admin",
            "tenant:organization:read",
            "tenant:organization:admin",
            "tenant:foundation:read",
            "tenant:foundation:admin",
            "tenant:audit:read",
            "tenant:operations:observe",
        ),
        (
            "tenant:identity:read",
            "tenant:authorization:read",
            "tenant:organization:read",
            "tenant:foundation:read",
            "tenant:audit:read",
            "tenant:operations:observe",
        ),
        True,
        False,
    ),
    AdministrativeActor(
        "TENANT_OPERATOR",
        "TENANT",
        ("tenant:audit:read", "tenant:operations:observe"),
        (),
        True,
        False,
    ),
    AdministrativeActor("ORDINARY_USER", "NONE", (), (), False, False),
)

ADMINISTRATIVE_ROUTE_CLASSES = (
    AdministrativeRouteClass(
        "PLATFORM_TENANT_OBSERVE",
        "nex-oa",
        "OBSERVE",
        "platform:tenant:read",
        False,
    ),
    AdministrativeRouteClass(
        "PLATFORM_TENANT_ADMIN",
        "nex-oa",
        "ADMIN",
        "platform:tenant:admin",
        False,
    ),
    AdministrativeRouteClass(
        "TENANT_IDENTITY_ADMIN",
        "nex-oa",
        "ADMIN",
        "tenant:identity:admin",
        True,
    ),
    AdministrativeRouteClass(
        "TENANT_AUTHORIZATION_ADMIN",
        "nex-oa",
        "ADMIN",
        "tenant:authorization:admin",
        True,
    ),
    AdministrativeRouteClass(
        "TENANT_ORGANIZATION_OBSERVE",
        "nex-eos",
        "OBSERVE",
        "tenant:organization:read",
        True,
    ),
    AdministrativeRouteClass(
        "TENANT_ORGANIZATION_ADMIN",
        "nex-eos",
        "ADMIN",
        "tenant:organization:admin",
        True,
    ),
    AdministrativeRouteClass(
        "TENANT_BUSINESS_FOUNDATION_OBSERVE",
        "nex-eos",
        "OBSERVE",
        "tenant:foundation:read",
        True,
    ),
    AdministrativeRouteClass(
        "TENANT_BUSINESS_FOUNDATION_ADMIN",
        "nex-eos",
        "ADMIN",
        "tenant:foundation:admin",
        True,
    ),
    AdministrativeRouteClass(
        "TENANT_AUDIT_OBSERVE",
        "nex-oa",
        "OBSERVE",
        "tenant:audit:read",
        True,
    ),
    AdministrativeRouteClass(
        "PLATFORM_OPERATIONS_OBSERVE",
        "nex-ag",
        "OBSERVE",
        "platform:operations:observe",
        False,
    ),
    AdministrativeRouteClass(
        "PLATFORM_OPERATIONS_CONTROL",
        "nex-ag",
        "CONTROL",
        "platform:operations:control",
        False,
    ),
    AdministrativeRouteClass(
        "TENANT_OPERATIONS_OBSERVE",
        "nex-ag",
        "OBSERVE",
        "tenant:operations:observe",
        True,
    ),
)

ADMINISTRATIVE_DATA_ORIGINS = (
    AdministrativeDataOrigin(
        "TENANT_IDENTITY", "nex-oa", "nex-ae-api", "TENANT", False
    ),
    AdministrativeDataOrigin(
        "AUTHENTICATION_AUDIT", "nex-oa", "nex-ae-api", "TENANT", False
    ),
    AdministrativeDataOrigin(
        "PLATFORM_OPERATIONS", "nex-ag", "nex-ae-api", "PLATFORM_SHARED", False
    ),
    AdministrativeDataOrigin(
        "MODEL_CAPABILITY_STATUS", "nex-mo", "nex-ag", "SOURCE_REQUIRED", False
    ),
    AdministrativeDataOrigin(
        "CONTENT_STORAGE_USAGE", "nex-cx", "nex-ag", "SOURCE_REQUIRED", False
    ),
)

ADMINISTRATIVE_STORAGE_DECISIONS = (
    AdministrativeStorageDecision(
        "TENANT_IDENTITY",
        "nex-oa",
        "ALTER",
        "oa_tenants",
        "add lifecycle revision and semantic state without replacing the Tenant SoR",
    ),
    AdministrativeStorageDecision(
        "PLATFORM_AUTHORITY",
        "nex-oa",
        "ADD",
        "oa_platform_grant",
        "cross-Tenant human authority cannot be represented by Tenant-local roles",
    ),
    AdministrativeStorageDecision(
        "ADMINISTRATIVE_EVENT",
        "nex-oa",
        "ADD",
        "oa_admin_event",
        "append-only lifecycle, grant, idempotency, and audit receipt",
    ),
    AdministrativeStorageDecision(
        "TENANT_ADMIN_AUTHORIZATION",
        "nex-oa",
        "REUSE",
        "oa_roles",
        "reuse Tenant-local role and group authorization authorities",
    ),
    AdministrativeStorageDecision(
        "USER_SOFT_LIFECYCLE",
        "nex-oa",
        "REUSE",
        "oa_subjects",
        "reuse subject, membership, credential, session, and authorization state",
    ),
    AdministrativeStorageDecision(
        "AUTHENTICATION_AUDIT",
        "nex-oa",
        "REUSE",
        "oa_auth_events",
        "extend event taxonomy without a second security event ledger",
    ),
)

LEGACY_ADMINISTRATIVE_SURFACES = (
    LegacyAdministrativeSurface(
        "AG_GENERIC_ADMIN_ROLE",
        "services/nex-ag/nex_ag/federated_operator_authorization.py",
        'legacy_admin_admitted = allow_legacy_admin_observe and "admin" in context.roles',
        "read-only compatibility only when the route explicitly admits the legacy observer",
    ),
    LegacyAdministrativeSurface(
        "AE_GENERIC_OPERATIONS_ROLES",
        "services/nex-ae-api/nex_ae_api/web_operations.py",
        'frozenset({"admin", "operator"})',
        "retire after server-issued administration capabilities drive the facade",
    ),
    LegacyAdministrativeSurface(
        "WEB_GENERIC_OPERATIONS_ROLES",
        "apps/nex-ae-web/src/applicationShell.js",
        'new Set(["admin", "operator"])',
        "retire after capability-driven navigation is accepted",
    ),
)


class AdministrativeAuthorityContractError(ValueError):
    pass


def validate_administrative_authority_contract(
    *,
    scopes: Sequence[AdministrativeScope] = ADMINISTRATIVE_SCOPES,
    actors: Sequence[AdministrativeActor] = ADMINISTRATIVE_ACTORS,
    routes: Sequence[AdministrativeRouteClass] = ADMINISTRATIVE_ROUTE_CLASSES,
    origins: Sequence[AdministrativeDataOrigin] = ADMINISTRATIVE_DATA_ORIGINS,
    storage: Sequence[AdministrativeStorageDecision] = ADMINISTRATIVE_STORAGE_DECISIONS,
) -> None:
    _validate_scopes(scopes)
    _validate_actors(actors, scopes=scopes)
    _validate_routes(routes, scopes=scopes)
    _validate_origins(origins)
    _validate_storage(storage)


def validate_legacy_administrative_sources(root: Path) -> tuple[str, ...]:
    missing: list[str] = []
    for surface in LEGACY_ADMINISTRATIVE_SURFACES:
        path = root / surface.source_path
        if not path.is_file() or surface.source_anchor not in path.read_text(
            encoding="utf-8"
        ):
            missing.append(surface.surface_code)
    return tuple(missing)


def administrative_authority_contract_digest() -> str:
    validate_administrative_authority_contract()
    return semantic_sha256_hash_ref(
        {
            "contract_version": ADMINISTRATIVE_AUTHORITY_CONTRACT_VERSION,
            "scopes": [item.to_wire() for item in ADMINISTRATIVE_SCOPES],
            "actors": [item.to_wire() for item in ADMINISTRATIVE_ACTORS],
            "routes": [item.to_wire() for item in ADMINISTRATIVE_ROUTE_CLASSES],
            "origins": [item.to_wire() for item in ADMINISTRATIVE_DATA_ORIGINS],
            "storage": [item.to_wire() for item in ADMINISTRATIVE_STORAGE_DECISIONS],
        }
    )


def _validate_scopes(scopes: Sequence[AdministrativeScope]) -> None:
    if not scopes:
        raise AdministrativeAuthorityContractError(
            "administrative scopes must not be empty"
        )
    names = [item.scope for item in scopes]
    if len(names) != len(set(names)):
        raise AdministrativeAuthorityContractError("administrative scope is duplicated")
    for item in scopes:
        if _SCOPE.fullmatch(item.scope) is None:
            raise AdministrativeAuthorityContractError(
                "administrative scope is invalid"
            )
        if item.domain not in ADMINISTRATIVE_DOMAINS - {"NONE"}:
            raise AdministrativeAuthorityContractError(
                "administrative scope domain is invalid"
            )
        if item.authority_kind not in AUTHORITY_KINDS:
            raise AdministrativeAuthorityContractError(
                "administrative authority kind is invalid"
            )
        if (item.domain == "TENANT") != item.tenant_binding_required:
            raise AdministrativeAuthorityContractError(
                "administrative scope binding is invalid"
            )
        if not item.delegable_by:
            raise AdministrativeAuthorityContractError(
                "administrative scope delegator is required"
            )


def _validate_actors(
    actors: Sequence[AdministrativeActor], *, scopes: Sequence[AdministrativeScope]
) -> None:
    scope_map = {item.scope: item for item in scopes}
    codes = [item.actor_code for item in actors]
    if len(codes) != len(set(codes)):
        raise AdministrativeAuthorityContractError("administrative actor is duplicated")
    actor_codes = set(codes)
    for item in actors:
        if (
            _CODE.fullmatch(item.actor_code) is None
            or item.domain not in ADMINISTRATIVE_DOMAINS
        ):
            raise AdministrativeAuthorityContractError(
                "administrative actor is invalid"
            )
        if item.protected_content_access_implied:
            raise AdministrativeAuthorityContractError(
                "administrative authority cannot imply content access"
            )
        if len(item.scopes) != len(set(item.scopes)) or not set(item.scopes).issubset(
            scope_map
        ):
            raise AdministrativeAuthorityContractError(
                "administrative actor scope is invalid"
            )
        if not set(item.delegable_scopes).issubset(item.scopes):
            raise AdministrativeAuthorityContractError(
                "administrative delegation exceeds actor scope"
            )
        if item.domain == "TENANT" and not item.tenant_binding_required:
            raise AdministrativeAuthorityContractError(
                "Tenant actor requires Tenant binding"
            )
        if item.domain != "TENANT" and item.tenant_binding_required:
            raise AdministrativeAuthorityContractError(
                "non-Tenant actor cannot require Tenant binding"
            )
        if item.domain != "PLATFORM" and item.shared_deployment_control_allowed:
            raise AdministrativeAuthorityContractError(
                "shared control requires Platform authority"
            )
        for scope in item.scopes:
            scope_domain = scope_map[scope].domain
            if item.domain == "TENANT" and scope_domain != "TENANT":
                raise AdministrativeAuthorityContractError(
                    "Tenant actor cannot hold Platform scope"
                )
            if item.domain == "NONE":
                raise AdministrativeAuthorityContractError(
                    "ordinary actor cannot hold administrative scope"
                )
    for scope in scopes:
        if not set(scope.delegable_by).issubset(actor_codes):
            raise AdministrativeAuthorityContractError(
                "administrative scope references unknown delegator"
            )


def _validate_routes(
    routes: Sequence[AdministrativeRouteClass], *, scopes: Sequence[AdministrativeScope]
) -> None:
    scope_map = {item.scope: item for item in scopes}
    codes = [item.route_class for item in routes]
    if len(codes) != len(set(codes)):
        raise AdministrativeAuthorityContractError(
            "administrative route class is duplicated"
        )
    for item in routes:
        if (
            _CODE.fullmatch(item.route_class) is None
            or item.owner_service not in KNOWN_SERVICES
        ):
            raise AdministrativeAuthorityContractError(
                "administrative route class is invalid"
            )
        scope = scope_map.get(item.required_scope)
        if scope is None or scope.authority_kind != item.authority_kind:
            raise AdministrativeAuthorityContractError(
                "administrative route scope is invalid"
            )
        if scope.tenant_binding_required != item.tenant_binding_required:
            raise AdministrativeAuthorityContractError(
                "administrative route binding is invalid"
            )
        if item.browser_direct_allowed:
            raise AdministrativeAuthorityContractError(
                "browser direct administrative route is forbidden"
            )


def _validate_origins(origins: Sequence[AdministrativeDataOrigin]) -> None:
    codes = [item.fact_code for item in origins]
    if len(codes) != len(set(codes)):
        raise AdministrativeAuthorityContractError(
            "administrative data origin is duplicated"
        )
    for item in origins:
        if (
            _CODE.fullmatch(item.fact_code) is None
            or item.owner_service not in KNOWN_SERVICES
            or item.projection_service not in KNOWN_SERVICES
        ):
            raise AdministrativeAuthorityContractError(
                "administrative data origin is invalid"
            )
        if item.tenant_attribution not in {
            "TENANT",
            "PLATFORM_SHARED",
            "SOURCE_REQUIRED",
        }:
            raise AdministrativeAuthorityContractError(
                "administrative data attribution is invalid"
            )
        if item.private_payload_allowed:
            raise AdministrativeAuthorityContractError(
                "administrative projection cannot include private payload"
            )


def _validate_storage(storage: Sequence[AdministrativeStorageDecision]) -> None:
    concerns = [item.concern for item in storage]
    if len(concerns) != len(set(concerns)):
        raise AdministrativeAuthorityContractError(
            "administrative storage concern is duplicated"
        )
    for item in storage:
        if (
            _CODE.fullmatch(item.concern) is None
            or item.owner_service != "nex-oa"
            or item.action not in STORAGE_ACTIONS
            or _TABLE.fullmatch(item.table_name) is None
            or not item.decision.strip()
        ):
            raise AdministrativeAuthorityContractError(
                "administrative storage decision is invalid"
            )
    actions = {item.concern: item.action for item in storage}
    if actions.get("PLATFORM_AUTHORITY") != "ADD":
        raise AdministrativeAuthorityContractError(
            "Platform authority requires additive storage"
        )
    if actions.get("TENANT_ADMIN_AUTHORIZATION") != "REUSE":
        raise AdministrativeAuthorityContractError(
            "Tenant authorization must reuse OA roles"
        )
    if actions.get("USER_SOFT_LIFECYCLE") != "REUSE":
        raise AdministrativeAuthorityContractError(
            "user lifecycle must reuse OA identity storage"
        )


validate_administrative_authority_contract()
