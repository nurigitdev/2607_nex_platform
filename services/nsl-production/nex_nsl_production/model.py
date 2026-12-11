"""Bounded rollout contracts and immutable backend ownership identities."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
import json
import re
from uuid import UUID

from nsl.data_protection import ensure_no_credential_material

PROFILE = "LIMITED_PRODUCTION_RUST_PRIMARY"
CORE = "8352c9eefd89d28ca242198fc2d14316a342b5fd"
ORACLE = "28a949ec96581cbdc52c8133527b23bb5b72ee0a"
PARITY = "0b75d92fce9abbc420eaaaf560e729fc314713708bf6d890c33a523b4fb16074"
PYTHON_WHEEL = "a89ce5fde1a32749565ba0906a2f1faf1d440ff6db2dfc07c0b2a581378507cb"
MAX_BYTES = 8_388_608
TERMINAL = frozenset(("COMPLETED", "FAILED", "CANCELLED"))
TRANSITIONS = {
    "ASSIGNED": frozenset(("RUNNING", "CANCELLED")),
    "RUNNING": frozenset(("WAITING", "RECONCILIATION_REQUIRED", *TERMINAL)),
    "WAITING": frozenset(("RUNNING", "CANCELLED")),
    "RECONCILIATION_REQUIRED": frozenset(),
    **{v: frozenset() for v in TERMINAL},
}


@dataclass(frozen=True)
class LimitedPrimaryError(Exception):
    path: str

    def __str__(self):
        return f"{self.path}: limited Primary contract rejected"


def fail(path):
    raise LimitedPrimaryError(path)


def canonical(value):
    try:
        ensure_no_credential_material(value, "limited_primary")
        raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()
        if len(raw) > MAX_BYTES:
            fail("$.wire.bytes")
        return raw
    except (ValueError, TypeError, RecursionError):
        raise LimitedPrimaryError("$.wire") from None


def digest(value):
    return "sha256:" + sha256(canonical(value)).hexdigest()


def exact(value, fields, path):
    if not isinstance(value, dict) or set(value) != set(fields):
        fail(path)
    canonical(value)
    return value


def text(value, path):
    if not isinstance(value, str) or not value or len(value) > 256 or "*" in value or any(ord(c) < 32 for c in value):
        fail(path)
    return value


def hash_ref(value, path):
    if not isinstance(value, str) or re.fullmatch(r"sha256:[0-9a-f]{64}", value) is None:
        fail(path)
    return value


def instant(value):
    try:
        result = value if isinstance(value, datetime) else datetime.fromisoformat(value.replace("Z", "+00:00"))
        if result.tzinfo is None:
            fail("$.clock")
        return result.astimezone(UTC)
    except (ValueError, TypeError, AttributeError):
        raise LimitedPrimaryError("$.clock") from None


def integer(value, maximum, path):
    if type(value) is not int or not 1 <= value <= maximum:
        fail(path)
    return value


DESCRIPTOR_FIELDS = frozenset((
    "schema_version", "rollout_id", "tenant_id", "skill_id", "skill_version",
    "semantic_hash", "package_hash", "contracts", "operations", "admission_sha256",
    "producer_commit", "activated_from", "expires_at", "max_new_jobs", "max_inflight",
    "python_wheel_sha256",
))


@dataclass(frozen=True)
class RolloutDescriptor:
    _raw: bytes

    @classmethod
    def from_data(cls, value):
        value = exact(value, DESCRIPTOR_FIELDS, "$.rollout.fields")
        if value["schema_version"] != "nex.nsl.limited-rollout/1.0":
            fail("$.rollout.version")
        try:
            UUID(value["rollout_id"])
        except (ValueError, TypeError, AttributeError):
            raise LimitedPrimaryError("$.rollout.id") from None
        for name in ("tenant_id", "skill_id", "skill_version"):
            text(value[name], "$.rollout." + name)
        for name in ("semantic_hash", "package_hash"):
            hash_ref(value[name], "$.rollout." + name)
        if any(not isinstance(value[name], str) or re.fullmatch(pattern, value[name]) is None for name, pattern in (("admission_sha256", r"[0-9a-f]{64}"), ("producer_commit", r"[0-9a-f]{40}"))):
            fail("$.rollout.producer")
        if value["python_wheel_sha256"] != PYTHON_WHEEL:
            fail("$.rollout.python_reference")
        contracts = value["contracts"]
        if not isinstance(contracts, dict) or not 1 <= len(contracts) <= 100:
            fail("$.rollout.contracts")
        for key, item in contracts.items():
            text(key, "$.rollout.contracts.id")
            hash_ref(item, "$.rollout.contracts.hash")
        operations = value["operations"]
        if not isinstance(operations, list) or not operations or len(operations) > 4 or len(set(map(str, operations))) != len(operations) or any(item not in ("READ", "CREATE", "CREATE_DRAFT", "UPDATE") for item in operations):
            fail("$.rollout.operations")
        if instant(value["activated_from"]) >= instant(value["expires_at"]):
            fail("$.rollout.window")
        integer(value["max_new_jobs"], 100_000, "$.rollout.max_new_jobs")
        integer(value["max_inflight"], 1024, "$.rollout.max_inflight")
        if value["max_inflight"] > value["max_new_jobs"]:
            fail("$.rollout.max_inflight")
        return cls(canonical(value))

    def to_data(self):
        return json.loads(self._raw)

    @property
    def hash(self):
        return "sha256:" + sha256(self._raw).hexdigest()

    def contains(self, request):
        d = self.to_data()
        return all(request[name] == d[name] for name in ("tenant_id", "skill_id", "skill_version", "semantic_hash", "package_hash")) and request["operation"] in d["operations"] and request["contracts"] == d["contracts"]


REQUEST_FIELDS = frozenset(("tenant_id", "subject_id", "business_operation_id", "execution_id", "skill_id", "skill_version", "semantic_hash", "package_hash", "contracts", "operation", "input_hash"))


def request_identity(value):
    value = exact(value, REQUEST_FIELDS, "$.assignment.fields")
    for name in ("tenant_id", "subject_id", "business_operation_id", "execution_id", "skill_id", "skill_version"):
        text(value[name], "$.assignment." + name)
    for name in ("semantic_hash", "package_hash", "input_hash"):
        hash_ref(value[name], "$.assignment." + name)
    if value["operation"] not in ("READ", "CREATE", "CREATE_DRAFT", "UPDATE"):
        fail("$.assignment.operation")
    if not isinstance(value["contracts"], dict) or not 1 <= len(value["contracts"]) <= 100:
        fail("$.assignment.contracts")
    for key, item in value["contracts"].items():
        text(key, "$.assignment.contracts.id")
        hash_ref(item, "$.assignment.contracts.hash")
    return json.loads(canonical(value))
