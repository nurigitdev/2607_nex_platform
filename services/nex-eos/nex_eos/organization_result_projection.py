from __future__ import annotations

import copy
from collections.abc import Mapping
from typing import Any

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref


def organization_result_projection_hash(result: Mapping[str, Any]) -> str:
    """Hash the stable, authority-filtered business result projection."""

    scope = result.get("organization_scope")
    projection: dict[str, Any] = {
        "operation_id": result.get("operation_id"),
        "scope_mode": result.get("scope_mode"),
        "organization_scope": _stable_scope_identity(scope),
    }
    for field_name in ("items", "item", "omission_reason_codes"):
        if field_name in result:
            projection[field_name] = copy.deepcopy(result[field_name])
    if "next_cursor" in result:
        projection["next_page_available"] = bool(result.get("next_cursor"))
    if _is_current_result(result, scope):
        _remove_current_observation_times(projection.get("items"))
        _remove_current_observation_times(projection.get("item"))
    return semantic_sha256_hash_ref(projection)


def _stable_scope_identity(value: object) -> object:
    if not isinstance(value, Mapping):
        return value
    return {
        key: copy.deepcopy(value[key])
        for key in (
            "root_org_unit_code",
            "selected_member",
            "authorized_subject_count",
        )
        if key in value
    }


def _is_current_result(result: Mapping[str, Any], scope: object) -> bool:
    selector = result.get("selector")
    if isinstance(selector, Mapping) and selector.get("mode") == "CURRENT":
        return True
    if isinstance(scope, Mapping):
        organization_selector = scope.get("selector")
        return (
            isinstance(organization_selector, Mapping)
            and organization_selector.get("roster_time_mode") == "CURRENT"
        )
    return False


def _remove_current_observation_times(value: object) -> None:
    if isinstance(value, list):
        for item in value:
            _remove_current_observation_times(item)
    elif isinstance(value, dict):
        value.pop("authorized_as_of", None)
        value.pop("organization_project_evidence_hash", None)


__all__ = ["organization_result_projection_hash"]
