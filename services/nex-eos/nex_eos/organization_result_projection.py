from __future__ import annotations

import copy
from collections.abc import Mapping
from typing import Any

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref


def organization_result_projection_hash(result: Mapping[str, Any]) -> str:
    """Hash stable post-policy business semantics, not short-lived receipts."""

    projection = copy.deepcopy(dict(result))
    authority = projection.get("authority")
    if isinstance(authority, Mapping):
        projection["authority"] = {
            str(key): value
            for key, value in authority.items()
            if "receipt_hash" not in str(key)
            and str(key) not in {"decided_at", "issued_at", "observed_at"}
        }
    scope = projection.get("organization_scope")
    if isinstance(scope, Mapping):
        normalized_scope = dict(scope)
        normalized_scope.pop("receipt_hash", None)
        normalized_scope["selector"] = _stable_selector(scope.get("selector"))
        projection["organization_scope"] = normalized_scope
    for field_name in ("selector", "applied_selector"):
        selector = projection.get(field_name)
        if isinstance(selector, Mapping):
            projection[field_name] = _stable_selector(selector)
    if "next_cursor" in projection:
        projection["next_page_available"] = bool(projection.pop("next_cursor"))
    if _is_current_selector(result.get("selector")):
        _remove_current_observation_times(projection.get("items"))
        _remove_current_observation_times(projection.get("item"))
    return semantic_sha256_hash_ref(projection)


def _stable_selector(value: object) -> object:
    if not isinstance(value, Mapping):
        return value
    selector = copy.deepcopy(dict(value))
    if selector.get("mode") == "CURRENT":
        selector.pop("range_start", None)
        selector.pop("range_end", None)
    if selector.get("roster_time_mode") == "CURRENT":
        selector.pop("observation_time", None)
    return selector


def _is_current_selector(value: object) -> bool:
    return isinstance(value, Mapping) and value.get("mode") == "CURRENT"


def _remove_current_observation_times(value: object) -> None:
    if isinstance(value, list):
        for item in value:
            _remove_current_observation_times(item)
    elif isinstance(value, dict):
        value.pop("authorized_as_of", None)
        value.pop("organization_project_evidence_hash", None)


__all__ = ["organization_result_projection_hash"]
