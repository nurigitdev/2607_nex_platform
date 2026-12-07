from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from nex_oa.administrative_authority_contract import (
    ADMINISTRATIVE_ACTORS,
    ADMINISTRATIVE_AUTHORITY_CONTRACT_VERSION,
    ADMINISTRATIVE_DATA_ORIGINS,
    ADMINISTRATIVE_ROUTE_CLASSES,
    ADMINISTRATIVE_SCOPES,
    ADMINISTRATIVE_STORAGE_DECISIONS,
    LEGACY_ADMINISTRATIVE_SURFACES,
    AdministrativeAuthorityContractError,
    administrative_authority_contract_digest,
    validate_administrative_authority_contract,
    validate_legacy_administrative_sources,
)

ROOT = Path(__file__).resolve().parents[1]


def test_contract_freezes_actor_scope_and_control_observation_boundaries() -> None:
    validate_administrative_authority_contract()
    actors = {item.actor_code: item for item in ADMINISTRATIVE_ACTORS}
    scopes = {item.scope: item for item in ADMINISTRATIVE_SCOPES}

    assert ADMINISTRATIVE_AUTHORITY_CONTRACT_VERSION == "oa_administrative_authority.v1.2"
    assert actors["PLATFORM_ADMIN"].shared_deployment_control_allowed is True
    assert actors["TENANT_ADMIN"].tenant_binding_required is True
    assert actors["TENANT_ADMIN"].shared_deployment_control_allowed is False
    assert "platform:operations:control" not in actors["TENANT_ADMIN"].scopes
    assert actors["ORDINARY_USER"].scopes == ()
    assert all(not item.protected_content_access_implied for item in actors.values())
    assert scopes["platform:operations:control"].authority_kind == "CONTROL"
    assert scopes["tenant:operations:observe"].authority_kind == "OBSERVE"
    assert scopes["tenant:operations:observe"].tenant_binding_required is True
    assert scopes["tenant:organization:read"].authority_kind == "OBSERVE"
    assert scopes["tenant:organization:admin"].authority_kind == "ADMIN"
    assert scopes["tenant:foundation:read"].authority_kind == "OBSERVE"
    assert scopes["tenant:foundation:admin"].authority_kind == "ADMIN"
    assert administrative_authority_contract_digest().startswith("sha256:")
    assert (
        administrative_authority_contract_digest()
        == administrative_authority_contract_digest()
    )


def test_route_classes_are_service_owned_scope_bound_and_never_browser_direct() -> None:
    routes = {item.route_class: item for item in ADMINISTRATIVE_ROUTE_CLASSES}

    assert routes["PLATFORM_OPERATIONS_CONTROL"].owner_service == "nex-ag"
    assert routes["PLATFORM_OPERATIONS_CONTROL"].required_scope == (
        "platform:operations:control"
    )
    assert routes["TENANT_OPERATIONS_OBSERVE"].tenant_binding_required is True
    assert routes["TENANT_IDENTITY_ADMIN"].owner_service == "nex-oa"
    assert routes["TENANT_ORGANIZATION_ADMIN"].owner_service == "nex-eos"
    assert routes["TENANT_BUSINESS_FOUNDATION_ADMIN"].owner_service == "nex-eos"
    assert all(not item.browser_direct_allowed for item in routes.values())


def test_data_origins_preserve_service_authority_and_exclude_private_payloads() -> None:
    origins = {item.fact_code: item for item in ADMINISTRATIVE_DATA_ORIGINS}

    assert origins["TENANT_IDENTITY"].owner_service == "nex-oa"
    assert origins["PLATFORM_OPERATIONS"].owner_service == "nex-ag"
    assert origins["MODEL_CAPABILITY_STATUS"].owner_service == "nex-mo"
    assert origins["CONTENT_STORAGE_USAGE"].owner_service == "nex-cx"
    assert origins["CONTENT_STORAGE_USAGE"].tenant_attribution == "SOURCE_REQUIRED"
    assert all(not item.private_payload_allowed for item in origins.values())


def test_storage_fit_adds_only_platform_grant_and_admin_event_authorities() -> None:
    storage = {item.concern: item for item in ADMINISTRATIVE_STORAGE_DECISIONS}

    assert storage["TENANT_IDENTITY"].action == "ALTER"
    assert storage["TENANT_IDENTITY"].table_name == "oa_tenants"
    assert storage["PLATFORM_AUTHORITY"].action == "ADD"
    assert storage["PLATFORM_AUTHORITY"].table_name == "oa_platform_grant"
    assert storage["ADMINISTRATIVE_EVENT"].table_name == "oa_admin_event"
    assert storage["TENANT_ADMIN_AUTHORIZATION"].action == "REUSE"
    assert storage["USER_SOFT_LIFECYCLE"].action == "REUSE"
    assert storage["AUTHENTICATION_AUDIT"].action == "REUSE"
    assert max(len(item.table_name) for item in storage.values()) < 30
    assert all(item.to_wire()["concern"] == item.concern for item in storage.values())
    assert all(
        item.to_wire()["surface_code"] == item.surface_code
        for item in LEGACY_ADMINISTRATIVE_SURFACES
    )


def test_legacy_generic_admin_surfaces_remain_source_backed_and_retirement_bound() -> (
    None
):
    assert validate_legacy_administrative_sources(ROOT) == ()
    assert {item.surface_code for item in LEGACY_ADMINISTRATIVE_SURFACES} == {
        "AG_GENERIC_ADMIN_ROLE",
        "AE_GENERIC_OPERATIONS_ROLES",
        "WEB_GENERIC_OPERATIONS_ROLES",
    }
    assert all(item.retirement_rule for item in LEGACY_ADMINISTRATIVE_SURFACES)


@pytest.mark.parametrize(
    ("field", "value", "message"),
    (
        ("scope", "bad", "scope is invalid"),
        ("domain", "NONE", "scope domain"),
        ("authority_kind", "WRITE", "authority kind"),
        ("tenant_binding_required", False, "scope binding"),
        ("delegable_by", (), "delegator"),
    ),
)
def test_scope_contract_fails_closed(field, value, message) -> None:
    scopes = list(ADMINISTRATIVE_SCOPES)
    scopes[-1] = replace(scopes[-1], **{field: value})
    with pytest.raises(AdministrativeAuthorityContractError, match=message):
        validate_administrative_authority_contract(scopes=scopes)


def test_scope_inventory_rejects_empty_duplicate_and_unknown_delegator() -> None:
    with pytest.raises(AdministrativeAuthorityContractError, match="must not be empty"):
        validate_administrative_authority_contract(scopes=())

    duplicate = ADMINISTRATIVE_SCOPES + (ADMINISTRATIVE_SCOPES[0],)
    with pytest.raises(
        AdministrativeAuthorityContractError, match="scope is duplicated"
    ):
        validate_administrative_authority_contract(scopes=duplicate)

    unknown = list(ADMINISTRATIVE_SCOPES)
    unknown[0] = replace(unknown[0], delegable_by=("UNKNOWN_ACTOR",))
    with pytest.raises(AdministrativeAuthorityContractError, match="unknown delegator"):
        validate_administrative_authority_contract(scopes=unknown)


def test_actor_contract_rejects_escalation_content_access_and_binding_drift() -> None:
    tenant_index = next(
        index
        for index, item in enumerate(ADMINISTRATIVE_ACTORS)
        if item.actor_code == "TENANT_ADMIN"
    )
    cases = (
        (
            replace(
                ADMINISTRATIVE_ACTORS[tenant_index],
                scopes=ADMINISTRATIVE_ACTORS[tenant_index].scopes
                + ("platform:operations:control",),
            ),
            "Tenant actor cannot hold Platform scope",
        ),
        (
            replace(
                ADMINISTRATIVE_ACTORS[tenant_index],
                protected_content_access_implied=True,
            ),
            "cannot imply content access",
        ),
        (
            replace(ADMINISTRATIVE_ACTORS[tenant_index], tenant_binding_required=False),
            "requires Tenant binding",
        ),
        (
            replace(
                ADMINISTRATIVE_ACTORS[tenant_index],
                delegable_scopes=("platform:tenant:admin",),
            ),
            "delegation exceeds",
        ),
    )
    for replacement, message in cases:
        actors = list(ADMINISTRATIVE_ACTORS)
        actors[tenant_index] = replacement
        with pytest.raises(AdministrativeAuthorityContractError, match=message):
            validate_administrative_authority_contract(actors=actors)


@pytest.mark.parametrize(
    ("replacement", "message"),
    (
        (
            replace(ADMINISTRATIVE_ACTORS[0], actor_code="bad"),
            "actor is invalid",
        ),
        (
            replace(
                ADMINISTRATIVE_ACTORS[0],
                scopes=ADMINISTRATIVE_ACTORS[0].scopes
                + (ADMINISTRATIVE_ACTORS[0].scopes[0],),
            ),
            "actor scope is invalid",
        ),
        (
            replace(ADMINISTRATIVE_ACTORS[0], tenant_binding_required=True),
            "non-Tenant actor",
        ),
        (
            replace(ADMINISTRATIVE_ACTORS[-1], scopes=("tenant:audit:read",)),
            "ordinary actor",
        ),
        (
            replace(
                ADMINISTRATIVE_ACTORS[2],
                shared_deployment_control_allowed=True,
            ),
            "shared control",
        ),
    ),
)
def test_actor_inventory_rejects_malformed_authority(replacement, message) -> None:
    actors = list(ADMINISTRATIVE_ACTORS)
    index = (
        next(
            index
            for index, item in enumerate(actors)
            if item.actor_code == replacement.actor_code
        )
        if replacement.actor_code in {item.actor_code for item in actors}
        else 0
    )
    actors[index] = replacement
    with pytest.raises(AdministrativeAuthorityContractError, match=message):
        validate_administrative_authority_contract(actors=actors)


def test_actor_inventory_rejects_duplicate_actor() -> None:
    with pytest.raises(
        AdministrativeAuthorityContractError, match="actor is duplicated"
    ):
        validate_administrative_authority_contract(
            actors=ADMINISTRATIVE_ACTORS + (ADMINISTRATIVE_ACTORS[0],)
        )


def test_route_origin_and_storage_contracts_fail_closed() -> None:
    routes = list(ADMINISTRATIVE_ROUTE_CLASSES)
    routes[0] = replace(routes[0], browser_direct_allowed=True)
    with pytest.raises(AdministrativeAuthorityContractError, match="browser direct"):
        validate_administrative_authority_contract(routes=routes)

    origins = list(ADMINISTRATIVE_DATA_ORIGINS)
    origins[0] = replace(origins[0], private_payload_allowed=True)
    with pytest.raises(AdministrativeAuthorityContractError, match="private payload"):
        validate_administrative_authority_contract(origins=origins)

    storage = list(ADMINISTRATIVE_STORAGE_DECISIONS)
    platform_index = next(
        index
        for index, item in enumerate(storage)
        if item.concern == "PLATFORM_AUTHORITY"
    )
    storage[platform_index] = replace(storage[platform_index], action="REUSE")
    with pytest.raises(AdministrativeAuthorityContractError, match="additive storage"):
        validate_administrative_authority_contract(storage=storage)


def test_route_inventory_rejects_duplicate_unknown_scope_and_binding_drift() -> None:
    with pytest.raises(
        AdministrativeAuthorityContractError, match="route class is duplicated"
    ):
        validate_administrative_authority_contract(
            routes=ADMINISTRATIVE_ROUTE_CLASSES + (ADMINISTRATIVE_ROUTE_CLASSES[0],)
        )

    for replacement, message in (
        (
            replace(ADMINISTRATIVE_ROUTE_CLASSES[0], owner_service="unknown"),
            "class is invalid",
        ),
        (
            replace(
                ADMINISTRATIVE_ROUTE_CLASSES[0], required_scope="missing:scope:name"
            ),
            "route scope",
        ),
        (
            replace(ADMINISTRATIVE_ROUTE_CLASSES[0], tenant_binding_required=True),
            "route binding",
        ),
    ):
        routes = list(ADMINISTRATIVE_ROUTE_CLASSES)
        routes[0] = replacement
        with pytest.raises(AdministrativeAuthorityContractError, match=message):
            validate_administrative_authority_contract(routes=routes)


def test_data_origin_inventory_rejects_duplicate_unknown_and_bad_attribution() -> None:
    with pytest.raises(
        AdministrativeAuthorityContractError, match="origin is duplicated"
    ):
        validate_administrative_authority_contract(
            origins=ADMINISTRATIVE_DATA_ORIGINS + (ADMINISTRATIVE_DATA_ORIGINS[0],)
        )

    for replacement, message in (
        (
            replace(ADMINISTRATIVE_DATA_ORIGINS[0], owner_service="unknown"),
            "origin is invalid",
        ),
        (
            replace(ADMINISTRATIVE_DATA_ORIGINS[0], tenant_attribution="BROWSER"),
            "attribution",
        ),
    ):
        origins = list(ADMINISTRATIVE_DATA_ORIGINS)
        origins[0] = replacement
        with pytest.raises(AdministrativeAuthorityContractError, match=message):
            validate_administrative_authority_contract(origins=origins)


def test_storage_inventory_rejects_duplicate_invalid_and_reuse_drift() -> None:
    with pytest.raises(
        AdministrativeAuthorityContractError, match="concern is duplicated"
    ):
        validate_administrative_authority_contract(
            storage=ADMINISTRATIVE_STORAGE_DECISIONS
            + (ADMINISTRATIVE_STORAGE_DECISIONS[0],)
        )

    invalid = list(ADMINISTRATIVE_STORAGE_DECISIONS)
    invalid[0] = replace(invalid[0], owner_service="nex-ag")
    with pytest.raises(
        AdministrativeAuthorityContractError, match="decision is invalid"
    ):
        validate_administrative_authority_contract(storage=invalid)

    for concern, message in (
        ("TENANT_ADMIN_AUTHORIZATION", "must reuse OA roles"),
        ("USER_SOFT_LIFECYCLE", "must reuse OA identity"),
    ):
        storage = list(ADMINISTRATIVE_STORAGE_DECISIONS)
        index = next(
            index for index, item in enumerate(storage) if item.concern == concern
        )
        storage[index] = replace(storage[index], action="ADD")
        with pytest.raises(AdministrativeAuthorityContractError, match=message):
            validate_administrative_authority_contract(storage=storage)


def test_legacy_source_validation_reports_missing_or_changed_anchor(
    tmp_path: Path,
) -> None:
    assert validate_legacy_administrative_sources(tmp_path) == tuple(
        item.surface_code for item in LEGACY_ADMINISTRATIVE_SURFACES
    )

    for surface in LEGACY_ADMINISTRATIVE_SURFACES:
        source_path = tmp_path / surface.source_path
        source_path.parent.mkdir(parents=True, exist_ok=True)
        source_path.write_text(surface.source_anchor, encoding="utf-8")
    assert validate_legacy_administrative_sources(tmp_path) == ()

    changed = LEGACY_ADMINISTRATIVE_SURFACES[0]
    (tmp_path / changed.source_path).write_text("changed", encoding="utf-8")
    assert validate_legacy_administrative_sources(tmp_path) == (changed.surface_code,)
