from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from nex_oa.authorization import OaAuthorizationError
from nex_oa.project_entitlement_history import (
    InMemoryOaProjectEntitlementHistoryRepository,
    SqlAlchemyOaProjectEntitlementHistoryRepository,
    build_project_entitlement_history_repository_for_runtime,
    resolve_historical_entitlement_evidence,
)
from nex_oa.project_entitlement_sync import InMemoryOaProjectEntitlementInbox
from nex_runtime import PERSISTENCE_MODE_POSTGRES
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

TENANT_ID = "VO00"
PROJECT_CODE = "VO00D260001"
PROJECT_ID = "aa00a300-0000-4000-8000-000000000001"
SUBJECT_ID = "employee-1"


def test_runtime_builder_selects_memory_and_postgres_history_repository() -> None:
    inbox = InMemoryOaProjectEntitlementInbox()
    memory = build_project_entitlement_history_repository_for_runtime(
        SimpleNamespace(mode="memory", api_session_factory=None),
        inbox=inbox,
    )
    assert isinstance(memory, InMemoryOaProjectEntitlementHistoryRepository)

    sql = build_project_entitlement_history_repository_for_runtime(
        SimpleNamespace(
            mode=PERSISTENCE_MODE_POSTGRES,
            api_session_factory=object(),
        ),
        inbox=inbox,
    )
    assert isinstance(sql, SqlAlchemyOaProjectEntitlementHistoryRepository)


def test_memory_history_repository_resolves_applied_inbox_event() -> None:
    as_of = datetime.now(UTC)
    event = _snapshot(as_of)
    event["occurred_at"] = event["event_payload"]["occurred_at"]
    repository = InMemoryOaProjectEntitlementHistoryRepository(
        SimpleNamespace(events={(TENANT_ID, event["event_id"]): event})
    )

    result = repository.resolve_evidence(
        tenant_id=TENANT_ID,
        project_code=PROJECT_CODE,
        subject_id=SUBJECT_ID,
        as_of=as_of,
        eos_evidence=_eos_evidence(as_of),
        minimum_source_version=1,
    )

    assert result["outcome"] == "ALIGNED"


def _eos_evidence(
    as_of: datetime,
    *,
    role: str | None = "MEMBER",
    completeness: str = "COMPLETE",
) -> dict:
    intervals = []
    outcome = "OUTSIDE_MEMBERSHIP"
    if role is not None:
        outcome = "FOUND"
        intervals = [
            {
                "valid_from": (as_of - timedelta(days=10)).isoformat(),
                "valid_to": None,
                "project_role": role,
                "source_version": 1,
                "history_completeness": completeness,
                "source_event_id": "membership-event-1",
                "source_event_hash": "sha256:" + "1" * 64,
            }
        ]
    semantics = {
        "tenant_id": TENANT_ID,
        "project_id": PROJECT_ID,
        "subject_id": SUBJECT_ID,
        "range_start": as_of.isoformat(timespec="microseconds"),
        "range_end": as_of.isoformat(timespec="microseconds"),
        "point_query": True,
        "outcome": outcome,
        "intervals": intervals,
        "maximum_source_version": 1,
    }
    return {
        "schema_version": "eos.project_membership_point_evidence.v1",
        **semantics,
        "as_of": as_of.isoformat(timespec="microseconds"),
        "evidence_ref": "eos.project-membership-history:VO00:project:employee:v1",
        "evidence_hash": semantic_sha256_hash_ref(semantics),
    }


def _snapshot(
    as_of: datetime,
    *,
    role: str = "MEMBER",
    source_version: int = 1,
    valid_hash: bool = True,
    subject_id: str = SUBJECT_ID,
) -> dict:
    payload = {
        "schema_version": "eos.project_entitlement_snapshot.v1",
        "tenant_id": TENANT_ID,
        "project_id": PROJECT_ID,
        "project_code": PROJECT_CODE,
        "project_status": "ACTIVE",
        "source_version": source_version,
        "members": [{"subject_id": subject_id, "project_role": role}],
        "correlation_id": "correlation-1",
        "causation_id": "causation-1",
        "occurred_at": (as_of - timedelta(seconds=1)).isoformat(),
    }
    return {
        "tenant_id": TENANT_ID,
        "event_id": str(uuid.uuid4()),
        "project_code": PROJECT_CODE,
        "source_project_id": PROJECT_ID,
        "source_version": source_version,
        "event_payload_hash": (
            semantic_sha256_hash_ref(payload) if valid_hash else "sha256:" + "0" * 64
        ),
        "event_payload": payload,
        "inbox_state": "APPLIED",
        "received_at": as_of - timedelta(seconds=1),
        "applied_at": as_of - timedelta(seconds=1),
    }


def _resolve(reference_time: datetime, snapshots: list[dict], **overrides) -> dict:
    values = {
        "snapshots": snapshots,
        "tenant_id": TENANT_ID,
        "project_code": PROJECT_CODE,
        "subject_id": SUBJECT_ID,
        "as_of": reference_time,
        "eos_evidence": _eos_evidence(reference_time),
        "minimum_source_version": 1,
    }
    values.update(overrides)
    return resolve_historical_entitlement_evidence(**values)


def _rehash_eos(evidence: dict) -> dict:
    semantics = {
        key: evidence[key]
        for key in (
            "tenant_id",
            "project_id",
            "subject_id",
            "range_start",
            "range_end",
            "point_query",
            "outcome",
            "intervals",
            "maximum_source_version",
        )
    }
    return {**evidence, "evidence_hash": semantic_sha256_hash_ref(semantics)}


def test_aligned_snapshot_returns_hash_bound_typed_evidence() -> None:
    as_of = datetime.now(UTC)
    result = _resolve(as_of, [_snapshot(as_of)])

    assert result["outcome"] == "ALIGNED"
    assert result["historical_project_role"] == "MEMBER"
    assert result["project_state_at_time"] == "ACTIVE"
    assert result["oa_source_version"] == 1
    assert result["oa_snapshot_ref"].startswith("oa.project-entitlement:")
    assert result["evidence_hash"].startswith("sha256:")


@pytest.mark.parametrize(
    ("snapshots", "overrides", "outcome"),
    (
        ([], {}, "MISSING_OA_EVIDENCE"),
        ([{"received_at": datetime.now(UTC)}], {}, "INCOMPLETE_OA_EVIDENCE"),
        (
            [_snapshot(datetime.now(UTC), valid_hash=False)],
            {},
            "INCOMPLETE_OA_EVIDENCE",
        ),
        (
            [_snapshot(datetime.now(UTC), role="VIEWER")],
            {},
            "DIVERGENT_EVIDENCE",
        ),
        (
            [_snapshot(datetime.now(UTC))],
            {"minimum_source_version": 2},
            "STALE_OA_EVIDENCE",
        ),
    ),
)
def test_missing_incomplete_divergent_and_stale_outcomes(
    snapshots, overrides, outcome
) -> None:
    as_of = datetime.now(UTC)
    normalized = [
        _snapshot(as_of, valid_hash=False)
        if item.get("event_payload_hash") == "sha256:" + "0" * 64
        else item
        for item in snapshots
    ]
    result = _resolve(as_of, normalized, **overrides)
    assert result["outcome"] == outcome


def test_non_member_and_partial_eos_history_are_distinguished() -> None:
    as_of = datetime.now(UTC)
    other_member = _snapshot(as_of, subject_id="employee-2")
    not_member = _resolve(
        as_of,
        [other_member],
        eos_evidence=_eos_evidence(as_of, role=None),
    )
    assert not_member["outcome"] == "ALIGNED_NOT_MEMBER"

    partial = _resolve(
        as_of,
        [_snapshot(as_of)],
        eos_evidence=_eos_evidence(as_of, completeness="PARTIAL_PRE_FOUNDATION"),
    )
    assert partial["outcome"] == "INCOMPLETE_EOS_EVIDENCE"

    missing_eos = _eos_evidence(as_of, role=None)
    missing_eos["outcome"] = "MISSING_EVIDENCE"
    missing_eos = _rehash_eos(missing_eos)
    missing = _resolve(as_of, [_snapshot(as_of)], eos_evidence=missing_eos)
    assert missing["outcome"] == "MISSING_EOS_EVIDENCE"


def test_project_identity_divergence_and_future_snapshot_are_fail_closed() -> None:
    as_of = datetime.now(UTC)
    divergent = _snapshot(as_of)
    divergent["event_payload"]["project_id"] = "aa00a300-0000-4000-8000-000000000099"
    divergent["source_project_id"] = divergent["event_payload"]["project_id"]
    divergent["event_payload_hash"] = semantic_sha256_hash_ref(
        divergent["event_payload"]
    )
    result = _resolve(as_of, [divergent])
    assert result["outcome"] == "DIVERGENT_EVIDENCE"
    assert result["reason_code"] == "PROJECT_IDENTITY_DIVERGED"

    future = _snapshot(as_of)
    future["event_payload"]["occurred_at"] = (as_of + timedelta(days=1)).isoformat()
    future["received_at"] = as_of + timedelta(days=1)
    future["event_payload_hash"] = semantic_sha256_hash_ref(future["event_payload"])
    assert _resolve(as_of, [future])["outcome"] == "MISSING_OA_EVIDENCE"

    malformed_future = {"received_at": as_of + timedelta(days=1)}
    assert _resolve(as_of, [malformed_future])["outcome"] == "MISSING_OA_EVIDENCE"
    malformed_current = {"received_at": "not-a-timestamp"}
    assert _resolve(as_of, [malformed_current])["outcome"] == "INCOMPLETE_OA_EVIDENCE"


@pytest.mark.parametrize(
    "mutator",
    (
        lambda value: value.update(evidence_hash="sha256:" + "0" * 64),
        lambda value: value.update(tenant_id="OTHER"),
        lambda value: value.update(as_of="2020-01-01T00:00:00+00:00"),
        lambda value: value.update(intervals="invalid"),
        lambda value: value["intervals"][0].update(project_role="INVALID"),
        lambda value: value.update(outcome="UNKNOWN"),
        lambda value: value.pop("project_id"),
    ),
)
def test_invalid_eos_evidence_returns_typed_incomplete_outcome(mutator) -> None:
    as_of = datetime.now(UTC)
    evidence = _eos_evidence(as_of)
    mutator(evidence)
    semantic_keys = {
        "tenant_id",
        "project_id",
        "subject_id",
        "range_start",
        "range_end",
        "point_query",
        "outcome",
        "intervals",
        "maximum_source_version",
    }
    if (
        semantic_keys <= set(evidence)
        and evidence.get("evidence_hash") != "sha256:" + "0" * 64
    ):
        evidence = _rehash_eos(evidence)
    result = _resolve(as_of, [_snapshot(as_of)], eos_evidence=evidence)
    assert result["outcome"] == "INCOMPLETE_EOS_EVIDENCE"


@pytest.mark.parametrize(
    "mutator",
    (
        lambda row: row.update(event_payload="not-json"),
        lambda row: row["event_payload"].pop("causation_id"),
        lambda row: row["event_payload"].update(schema_version="unsupported"),
        lambda row: row["event_payload"].update(members=[]),
        lambda row: row["event_payload"].update(
            members=[{"subject_id": SUBJECT_ID, "project_role": "INVALID"}]
        ),
        lambda row: row["event_payload"].update(
            members=[
                {"subject_id": SUBJECT_ID, "project_role": "MEMBER"},
                {"subject_id": SUBJECT_ID, "project_role": "MEMBER"},
            ]
        ),
        lambda row: row.update(source_project_id=uuid.uuid4()),
    ),
)
def test_invalid_oa_snapshot_variants_return_typed_incomplete_outcome(mutator) -> None:
    as_of = datetime.now(UTC)
    row = _snapshot(as_of)
    mutator(row)
    if isinstance(row.get("event_payload"), dict):
        row["event_payload_hash"] = semantic_sha256_hash_ref(row["event_payload"])
    result = _resolve(as_of, [row])
    assert result["outcome"] == "INCOMPLETE_OA_EVIDENCE"


@pytest.mark.parametrize(
    "overrides",
    (
        {"project_code": "invalid"},
        {"minimum_source_version": 0},
        {"minimum_source_version": True},
        {"tenant_id": " "},
        {"as_of": datetime.now(UTC).replace(tzinfo=None)},
    ),
)
def test_request_contract_rejects_invalid_authority_and_time(overrides) -> None:
    as_of = datetime.now(UTC)
    with pytest.raises(ValueError):
        _resolve(as_of, [_snapshot(as_of)], **overrides)


def test_sql_repository_reads_existing_inbox_without_mutating_current_grants() -> None:
    as_of = datetime.now(UTC)
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    with engine.begin() as connection:
        connection.execute(
            text(
                """
                CREATE TABLE oa_project_entitlement_inbox (
                    tenant_id TEXT NOT NULL,
                    event_id TEXT NOT NULL,
                    project_code TEXT NOT NULL,
                    source_project_id TEXT NOT NULL,
                    source_version INTEGER NOT NULL,
                    event_payload_hash TEXT NOT NULL,
                    event_payload TEXT NOT NULL,
                    inbox_state TEXT NOT NULL,
                    received_at TEXT NOT NULL,
                    applied_at TEXT NOT NULL
                )
                """
            )
        )
        snapshot = _snapshot(as_of)
        connection.execute(
            text(
                """
                INSERT INTO oa_project_entitlement_inbox VALUES (
                    :tenant_id, :event_id, :project_code, :source_project_id,
                    :source_version, :event_payload_hash, :event_payload,
                    :inbox_state, :received_at, :applied_at
                )
                """
            ),
            {
                **snapshot,
                "event_payload": json.dumps(snapshot["event_payload"]),
                "received_at": snapshot["received_at"].isoformat(),
                "applied_at": snapshot["applied_at"].isoformat(),
            },
        )
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    result = SqlAlchemyOaProjectEntitlementHistoryRepository(factory).resolve_evidence(
        tenant_id=TENANT_ID,
        project_code=PROJECT_CODE,
        subject_id=SUBJECT_ID,
        as_of=as_of,
        eos_evidence=_eos_evidence(as_of),
    )
    assert result["outcome"] == "ALIGNED"


def test_sql_repository_redacts_persistence_errors() -> None:
    class BrokenContext:
        def __enter__(self):
            raise SQLAlchemyError("private connection detail")

        def __exit__(self, *_args):
            return False

    repository = SqlAlchemyOaProjectEntitlementHistoryRepository(  # type: ignore[arg-type]
        lambda: BrokenContext()
    )
    with pytest.raises(OaAuthorizationError) as denied:
        repository.resolve_evidence(
            tenant_id=TENANT_ID,
            project_code=PROJECT_CODE,
            subject_id=SUBJECT_ID,
            as_of=datetime.now(UTC),
            eos_evidence=_eos_evidence(datetime.now(UTC)),
        )
    assert denied.value.error_code == "OA_PROJECT_HISTORY_UNAVAILABLE"
    assert "private connection detail" not in denied.value.detail
