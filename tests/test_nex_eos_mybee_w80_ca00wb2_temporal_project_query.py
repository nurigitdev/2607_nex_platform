from __future__ import annotations

import base64
import json
from datetime import UTC, date, datetime, timedelta

import pytest
from nex_eos import (
    EOS_METADATA,
    NvtProjectInput,
    ProjectInput,
    ProjectMembershipInput,
    SqlAlchemyEosProjectMembershipRepository,
    SqlAlchemyEosProjectRepository,
    append_project_lifecycle_event,
)
from nex_eos.project_temporal_query import (
    EosTemporalProjectCursorCodec,
    EosTemporalProjectQueryError,
    EosTemporalProjectQueryService,
    SqlAlchemyEosTemporalProjectQueryRepository,
    _lifecycle_evidence,
    normalize_project_temporal_selector,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

TENANT_ID = "T001"
SUBJECT_ID = "employee-001"
NVT_ID = "b2000000-0000-4000-8000-000000000001"
AUTHORITY_REVISION = "sha256:" + "a" * 64
CURSOR_SECRET = b"w80-ca00wb2-cursor-secret-material"


def _runtime():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    EOS_METADATA.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    return engine, factory


def _seed_project(
    factory,
    *,
    suffix: int,
    name: str,
    with_lifecycle: bool = True,
    subject_id: str = SUBJECT_ID,
) -> dict[str, str]:
    project_id = f"b2000000-0000-4000-8000-{suffix:012d}"
    membership_id = f"b2100000-0000-4000-8000-{suffix:012d}"
    project_code = f"T001D26{suffix:04d}"
    projects = SqlAlchemyEosProjectRepository(factory)
    memberships = SqlAlchemyEosProjectMembershipRepository(factory)
    projects.create_project(
        ProjectInput(
            TENANT_ID,
            project_id,
            project_code,
            name,
            nvt_project_id=NVT_ID,
            start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
        )
    )
    memberships.add_membership(
        ProjectMembershipInput(
            tenant_id=TENANT_ID,
            project_membership_id=membership_id,
            project_id=project_id,
            subject_id=subject_id,
            member_role="MEMBER",
            created_by_subject_id="project-owner",
        )
    )
    if with_lifecycle:
        with factory.begin() as session:
            append_project_lifecycle_event(
                session,
                tenant_id=TENANT_ID,
                project_id=project_id,
                project_code=project_code,
                previous_state="SUBMITTED",
                current_state="ACTIVE",
                project_version=1,
                profile_policy_ref="project-agent-policy:v1",
                correlation_id=f"wb2-project-{suffix}",
                causation_id=f"wb2-project-{suffix}",
                occurred_at=datetime.now(UTC),
            )
    return {"project_id": project_id, "project_code": project_code}


def _seed_runtime():
    engine, factory = _runtime()
    projects = SqlAlchemyEosProjectRepository(factory)
    projects.create_nvt_project(
        NvtProjectInput(TENANT_ID, NVT_ID, "NVT-WB2", "Temporal Query NVT")
    )
    seeded = [
        _seed_project(factory, suffix=1, name="Alpha Project"),
        _seed_project(factory, suffix=2, name="Beta Project"),
        _seed_project(
            factory,
            suffix=3,
            name="Legacy Project",
            with_lifecycle=False,
        ),
    ]
    repository = SqlAlchemyEosTemporalProjectQueryRepository(factory)
    service = EosTemporalProjectQueryService(
        repository=repository,
        cursor_codec=EosTemporalProjectCursorCodec(CURSOR_SECRET),
    )
    return engine, factory, seeded, repository, service


def _list(service, *, selector=None, limit=50, cursor=None, subject_id=SUBJECT_ID):
    return service.list_candidates(
        tenant_id=TENANT_ID,
        subject_id=subject_id,
        selector_payload=selector,
        business_timezone="Asia/Seoul",
        authority_revision=AUTHORITY_REVISION,
        server_now=datetime.now(UTC) + timedelta(seconds=1),
        limit=limit,
        cursor=cursor,
    )


def test_selector_defaults_current_and_normalizes_status_aliases() -> None:
    now = datetime(2026, 12, 16, 3, 4, 5, tzinfo=UTC)
    selector = normalize_project_temporal_selector(
        {"status_filter": ["active", "hold", "active"]},
        business_timezone="Asia/Seoul",
        server_now=now,
    )

    assert selector.mode == "CURRENT"
    assert selector.range_start == now
    assert selector.range_end == now
    assert selector.point_query is True
    assert selector.statuses == ("ACTIVE", "INACTIVE")
    assert selector.to_projection()["business_timezone"] == "Asia/Seoul"


@pytest.mark.parametrize(
    ("payload", "start", "end"),
    (
        (
            {"mode": "FISCAL_YEAR", "fiscal_year": 2026},
            "2025-12-31T15:00:00.000000+00:00",
            "2026-12-31T15:00:00.000000+00:00",
        ),
        (
            {
                "mode": "FISCAL_MONTH",
                "fiscal_year": 2026,
                "fiscal_month": 3,
            },
            "2026-02-28T15:00:00.000000+00:00",
            "2026-03-31T15:00:00.000000+00:00",
        ),
    ),
)
def test_selector_resolves_fiscal_periods(payload, start, end) -> None:
    selector = normalize_project_temporal_selector(
        payload,
        business_timezone="Asia/Seoul",
        server_now=datetime(2026, 12, 16, tzinfo=UTC),
    )

    projection = selector.to_projection()
    assert projection["range_start"] == start
    assert projection["range_end"] == end
    assert projection["point_query"] is False


@pytest.mark.parametrize(
    ("payload", "error_code"),
    (
        ({"unknown": 1}, "TEMPORAL_PROJECT_SELECTOR_INVALID"),
        ({"mode": "AS_OF"}, "TEMPORAL_PROJECT_SELECTOR_INVALID"),
        (
            {"mode": "AS_OF", "as_of": "2999-01-01T00:00:00Z"},
            "TEMPORAL_PROJECT_FUTURE_AS_OF_DENIED",
        ),
        (
            {
                "mode": "DATE_RANGE",
                "range_start": "2026-12-02",
                "range_end": "2026-12-01",
            },
            "TEMPORAL_PROJECT_SELECTOR_CONFLICT",
        ),
        ({"status_filter": ["CLOSE"]}, "PROJECT_STATUS_AMBIGUOUS"),
        ({"status_filter": []}, "TEMPORAL_PROJECT_STATUS_INVALID"),
    ),
)
def test_selector_fails_closed_for_ambiguous_or_conflicting_input(
    payload, error_code
) -> None:
    with pytest.raises(EosTemporalProjectQueryError) as raised:
        normalize_project_temporal_selector(
            payload,
            business_timezone="Asia/Seoul",
            server_now=datetime(2026, 12, 16, tzinfo=UTC),
        )
    assert raised.value.error_code == error_code


def test_cursor_is_query_and_authority_bound_and_rejects_tamper() -> None:
    codec = EosTemporalProjectCursorCodec(CURSOR_SECRET)
    selector_hash = "sha256:" + "b" * 64
    cursor = codec.encode(
        tenant_id=TENANT_ID,
        subject_id=SUBJECT_ID,
        selector_hash=selector_hash,
        authority_revision=AUTHORITY_REVISION,
        last_project_code="T001D260001",
        selector_mode="CURRENT",
        snapshot_at=datetime(2026, 12, 16, tzinfo=UTC),
    )

    assert (
        codec.decode(
            cursor,
            tenant_id=TENANT_ID,
            subject_id=SUBJECT_ID,
            selector_hash=selector_hash,
            authority_revision=AUTHORITY_REVISION,
        )
        == "T001D260001"
    )
    assert codec.decode_current_snapshot(
        cursor,
        tenant_id=TENANT_ID,
        subject_id=SUBJECT_ID,
        authority_revision=AUTHORITY_REVISION,
    ) == datetime(2026, 12, 16, tzinfo=UTC)
    with pytest.raises(EosTemporalProjectQueryError) as drift:
        codec.decode(
            cursor,
            tenant_id=TENANT_ID,
            subject_id=SUBJECT_ID,
            selector_hash=selector_hash,
            authority_revision="sha256:" + "c" * 64,
        )
    assert drift.value.error_code == "TEMPORAL_PROJECT_CURSOR_BINDING_DRIFT"

    decoded = json.loads(
        base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode("utf-8")
    )
    decoded["payload"]["last_project_code"] = "T001D269999"
    tampered = base64.urlsafe_b64encode(json.dumps(decoded).encode("utf-8")).decode(
        "ascii"
    )
    with pytest.raises(EosTemporalProjectQueryError) as invalid:
        codec.decode(
            tampered,
            tenant_id=TENANT_ID,
            subject_id=SUBJECT_ID,
            selector_hash=selector_hash,
            authority_revision=AUTHORITY_REVISION,
        )
    assert invalid.value.error_code == "TEMPORAL_PROJECT_CURSOR_INVALID"


def test_project_reference_is_project_code_first_and_exact_name_is_fail_closed() -> (
    None
):
    _engine, factory, seeded, repository, _service = _seed_runtime()

    by_code = repository.resolve_project_reference(
        tenant_id=TENANT_ID, project_code=seeded[0]["project_code"]
    )
    by_name = repository.resolve_project_reference(
        tenant_id=TENANT_ID, name_query="alpha project"
    )
    assert by_code["project_id"] == seeded[0]["project_id"]
    assert by_name["project_code"] == seeded[0]["project_code"]

    projects = SqlAlchemyEosProjectRepository(factory)
    projects.create_project(
        ProjectInput(
            TENANT_ID,
            "b2000000-0000-4000-8000-000000000004",
            "T001D260004",
            "Alpha Project",
            nvt_project_id=NVT_ID,
        )
    )
    with pytest.raises(EosTemporalProjectQueryError) as ambiguous:
        repository.resolve_project_reference(
            tenant_id=TENANT_ID, name_query="Alpha Project"
        )
    assert ambiguous.value.error_code == "PROJECT_NAME_AMBIGUOUS"

    with pytest.raises(EosTemporalProjectQueryError) as invalid:
        repository.resolve_project_reference(
            tenant_id=TENANT_ID,
            project_code=seeded[0]["project_code"],
            name_query="Alpha Project",
        )
    assert invalid.value.error_code == "TEMPORAL_PROJECT_REFERENCE_INVALID"


def test_current_candidate_query_is_stable_and_cursor_paginated() -> None:
    _engine, _factory, _seeded, _repository, service = _seed_runtime()

    first = _list(service, limit=1)
    second = _list(service, limit=1, cursor=first["next_cursor"])

    assert [item["project"]["project_code"] for item in first["items"]] == [
        "T001D260001"
    ]
    assert [item["project"]["project_code"] for item in second["items"]] == [
        "T001D260002"
    ]
    assert first["next_cursor"] is not None
    assert second["next_cursor"] is not None
    assert first["selector"]["mode"] == "CURRENT"
    assert first["query_hash"].startswith("sha256:")
    assert first["items"][0]["membership_evidence"]["outcome"] == "FOUND"


def test_historical_query_uses_membership_and_lifecycle_evidence() -> None:
    _engine, _factory, _seeded, _repository, service = _seed_runtime()
    as_of = (datetime.now(UTC) + timedelta(seconds=1)).isoformat()

    result = _list(service, selector={"mode": "AS_OF", "as_of": as_of})

    assert [item["project"]["project_code"] for item in result["items"]] == [
        "T001D260001",
        "T001D260002",
    ]
    assert all(
        item["lifecycle_evidence"]["source"] == "PROJECT_LIFECYCLE_OUTBOX"
        for item in result["items"]
    )
    assert result["diagnostics"][0]["reason_code"] == ("INCOMPLETE_LIFECYCLE_EVIDENCE")
    assert "project_code" not in result["diagnostics"][0]


def test_subject_without_membership_receives_no_candidates() -> None:
    _engine, _factory, _seeded, _repository, service = _seed_runtime()

    result = _list(service, subject_id="employee-other")

    assert result["items"] == []
    assert result["next_cursor"] is None


def test_lifecycle_reconstruction_tracks_status_intervals_and_hash_drift() -> None:
    project = {
        "tenant_id": TENANT_ID,
        "project_id": "b2000000-0000-4000-8000-000000000099",
        "project_code": "T001D260099",
        "status": "CLOSED",
        "version": 3,
    }
    started = datetime(2026, 1, 1, tzinfo=UTC)
    events = []
    for version, previous, current, occurred_at in (
        (1, "SUBMITTED", "ACTIVE", started),
        (2, "ACTIVE", "CLOSING", started + timedelta(days=20)),
        (3, "CLOSING", "CLOSED", started + timedelta(days=30)),
    ):
        payload = {
            "tenant_id": TENANT_ID,
            "project_id": project["project_id"],
            "project_code": project["project_code"],
            "previous_state": previous,
            "current_state": current,
            "project_version": version,
            "occurred_at": occurred_at.isoformat(),
        }
        events.append(
            {
                "event_payload": payload,
                "event_payload_hash": semantic_sha256_hash_ref(payload),
            }
        )
    selector = normalize_project_temporal_selector(
        {
            "mode": "DATE_RANGE",
            "range_start": "2026-01-15T00:00:00Z",
            "range_end": "2026-02-15T00:00:00Z",
            "status_filter": ["ACTIVE", "CLOSING", "CLOSED"],
        },
        business_timezone="Asia/Seoul",
        server_now=datetime(2026, 12, 16, tzinfo=UTC),
    )

    evidence = _lifecycle_evidence(project=project, events=events, selector=selector)
    assert evidence["states"] == ["ACTIVE", "CLOSED", "CLOSING"]

    events[0]["event_payload"]["project_code"] = "T001D269999"
    with pytest.raises(EosTemporalProjectQueryError) as drift:
        _lifecycle_evidence(project=project, events=events, selector=selector)
    assert drift.value.error_code == "TEMPORAL_PROJECT_LIFECYCLE_EVIDENCE_DRIFT"


def test_batch_membership_evidence_validates_bounds() -> None:
    _engine, _factory, seeded, repository, _service = _seed_runtime()
    selector = normalize_project_temporal_selector(
        {},
        business_timezone="Asia/Seoul",
        server_now=datetime.now(UTC) + timedelta(seconds=1),
    )

    evidence = repository.resolve_membership_evidence(
        tenant_id=TENANT_ID,
        subject_id=SUBJECT_ID,
        project_ids=[item["project_id"] for item in seeded],
        selector=selector,
    )
    assert set(evidence) == {item["project_id"] for item in seeded}
    assert all(item["outcome"] == "FOUND" for item in evidence.values())

    with pytest.raises(ValueError, match="1..500"):
        repository.resolve_membership_evidence(
            tenant_id=TENANT_ID,
            subject_id=SUBJECT_ID,
            project_ids=[],
            selector=selector,
        )


def test_subject_set_project_query_and_evidence_are_bounded_and_set_based() -> None:
    _engine, factory, seeded, repository, _service = _seed_runtime()
    other_subject = "employee-002"
    _seed_project(
        factory,
        suffix=4,
        name="Other Member Project",
        subject_id=other_subject,
    )
    selector = normalize_project_temporal_selector(
        {},
        business_timezone="Asia/Seoul",
        server_now=datetime.now(UTC) + timedelta(seconds=1),
    )

    projects = repository.list_subject_set_projects_after(
        tenant_id=TENANT_ID,
        subject_ids=[SUBJECT_ID, other_subject, SUBJECT_ID],
        after_project_code=None,
        limit=10,
    )
    project_ids = [item["project_id"] for item in projects]
    evidence = repository.resolve_subject_project_evidence(
        tenant_id=TENANT_ID,
        subject_ids=[SUBJECT_ID, other_subject],
        project_ids=project_ids,
        selector=selector,
    )

    assert [item["project_code"] for item in projects] == [
        "T001D260001",
        "T001D260002",
        "T001D260003",
        "T001D260004",
    ]
    assert evidence[(SUBJECT_ID, seeded[0]["project_id"])]["outcome"] == "FOUND"
    assert evidence[(other_subject, projects[-1]["project_id"])]["outcome"] == "FOUND"
    assert (SUBJECT_ID, projects[-1]["project_id"]) not in evidence

    with pytest.raises(ValueError, match="1..500"):
        repository.list_subject_set_projects_after(
            tenant_id=TENANT_ID,
            subject_ids=[],
            after_project_code=None,
            limit=10,
        )
    with pytest.raises(ValueError, match="1..500"):
        repository.resolve_subject_project_evidence(
            tenant_id=TENANT_ID,
            subject_ids=[SUBJECT_ID],
            project_ids=[],
            selector=selector,
        )


def test_constructor_and_argument_contracts_fail_closed() -> None:
    with pytest.raises(ValueError, match="32 bytes"):
        EosTemporalProjectCursorCodec(b"short")

    _engine, _factory, _seeded, repository, _service = _seed_runtime()
    with pytest.raises(ValueError, match="at least 100"):
        EosTemporalProjectQueryService(
            repository=repository,
            cursor_codec=EosTemporalProjectCursorCodec(CURSOR_SECRET),
            maximum_scan=99,
        )
    with pytest.raises(EosTemporalProjectQueryError) as invalid:
        _service.list_candidates(
            tenant_id=TENANT_ID,
            subject_id=SUBJECT_ID,
            selector_payload={},
            business_timezone="Invalid/Timezone",
            authority_revision=AUTHORITY_REVISION,
            server_now=datetime.now(UTC),
        )
    assert invalid.value.error_code == "TEMPORAL_PROJECT_TIMEZONE_INVALID"
