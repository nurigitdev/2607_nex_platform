from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from typing import Any

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

TYPED_OPERATION_BINDING_FIELD = "typed_operation_binding"
TYPED_OPERATION_BINDING_SCHEMA = "ae.typed_operation_binding.v1"


class TypedOperationBindingError(ValueError):
    pass


def build_typed_operation_binding(
    *, capability_id: str, arguments: Mapping[str, Any]
) -> dict[str, Any]:
    normalized = _arguments(arguments)
    binding: dict[str, Any] = {
        "schema_version": TYPED_OPERATION_BINDING_SCHEMA,
        "capability_id": _capability_id(capability_id),
        "arguments": normalized,
        "arguments_hash": semantic_sha256_hash_ref(normalized),
    }
    binding["binding_hash"] = semantic_sha256_hash_ref(binding)
    return binding


def validate_typed_operation_binding(value: object) -> dict[str, Any]:
    if not isinstance(value, Mapping) or set(value) != {
        "schema_version",
        "capability_id",
        "arguments",
        "arguments_hash",
        "binding_hash",
    }:
        raise TypedOperationBindingError("Typed operation binding shape is invalid.")
    record = deepcopy(dict(value))
    if record.get("schema_version") != TYPED_OPERATION_BINDING_SCHEMA:
        raise TypedOperationBindingError("Typed operation binding schema is invalid.")
    record["capability_id"] = _capability_id(record.get("capability_id"))
    record["arguments"] = _arguments(record.get("arguments"))
    if record.get("arguments_hash") != semantic_sha256_hash_ref(record["arguments"]):
        raise TypedOperationBindingError("Typed operation arguments have drifted.")
    if record.get("binding_hash") != semantic_sha256_hash_ref(
        {key: item for key, item in record.items() if key != "binding_hash"}
    ):
        raise TypedOperationBindingError("Typed operation binding has drifted.")
    return record


def literal_bindings_for_capability(
    work_intent: Mapping[str, Any], *, capability_id: str
) -> tuple[dict[str, Any], ...]:
    value = work_intent.get(TYPED_OPERATION_BINDING_FIELD)
    if value is None:
        return ()
    binding = validate_typed_operation_binding(value)
    if binding["capability_id"] != capability_id:
        return ()
    return tuple(
        {
            "target_name": name,
            "source_type": "LITERAL",
            "literal_value": deepcopy(value),
        }
        for name, value in binding["arguments"].items()
    )


def _arguments(value: object) -> dict[str, Any]:
    if not isinstance(value, Mapping) or not value or len(value) > 32:
        raise TypedOperationBindingError("Typed operation arguments are invalid.")
    result: dict[str, Any] = {}
    for raw_name, item in sorted(value.items(), key=lambda pair: str(pair[0])):
        name = str(raw_name)
        if (
            not name
            or len(name) > 64
            or not name.replace("_", "a").isalnum()
            or name.lower() != name
            or isinstance(item, (Mapping, list, tuple, set))
            or item is None
        ):
            raise TypedOperationBindingError("Typed operation argument is invalid.")
        if isinstance(item, str) and (not item.strip() or item != item.strip()):
            raise TypedOperationBindingError("Typed operation text is invalid.")
        if not isinstance(item, (str, int, float, bool)):
            raise TypedOperationBindingError("Typed operation scalar is invalid.")
        result[name] = item
    return result


def _capability_id(value: object) -> str:
    text = str(value or "").strip()
    if (
        not text
        or len(text) > 128
        or text != text.upper()
        or "." not in text
        or any(not segment.replace("_", "A").isalnum() for segment in text.split("."))
    ):
        raise TypedOperationBindingError("Typed operation capability is invalid.")
    return text


__all__ = [
    "TYPED_OPERATION_BINDING_FIELD",
    "TYPED_OPERATION_BINDING_SCHEMA",
    "TypedOperationBindingError",
    "build_typed_operation_binding",
    "literal_bindings_for_capability",
    "validate_typed_operation_binding",
]
