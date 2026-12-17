from __future__ import annotations

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

import pytest

import nex_eos.project_temporal_query as temporal
from nex_eos.project_temporal_query import (
    EosTemporalProjectCursorCodec,
    EosTemporalProjectQueryError,
    EosTemporalProjectQueryService,
    NormalizedProjectTemporalSelector,
    SqlAlchemyEosTemporalProjectQueryRepository,
    _lifecycle_evidence,
    normalize_project_temporal_selector,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from sqlalchemy.exc import SQLAlchemyError

TENANT_ID = "T001"
SUBJECT_ID = "employee-001"
AUTHORITY_REVISION = "sha256:" + "a" * 64
SELECTOR_HASH = "sha256:" + "b" * 64
CURSOR_SECRET = b"w80-ca00wb-temporal-branch-secret"
NOW = datetime(2026, 12, 17, tzinfo=UTC)


def _cursor(*, mode: str = "CURRENT") -> tuple[EosTemporalProjectCursorCodec, str]:
    codec = EosTemporalProjectCursorCodec(CURSOR_SECRET)
    return codec, codec.encode(
        tenant_id=TENANT_ID,
        subject_id=SUBJECT_ID,
        selector_hash=SELECTOR_HASH,
        authority_revision=AUTHORITY_REVISION,
        last_project_code="T001D260001",
        selector_mode=mode,
        snapshot_at=NOW,
    )


def test_cursor_rejects_selector_mode_and_inspection_binding_drift() -> None:
    codec, current = _cursor()
    with pytest.raises(EosTemporalProjectQueryError) as selector_drift:
        codec.decode(
            current,
            tenant_id=TENANT_ID,
            subject_id=SUBJECT_ID,
            selector_hash="sha256:" + "c" * 64,
            authority_revision=AUTHORITY_REVISION,
        )
    assert selector_drift.value.error_code == "TEMPORAL_PROJECT_CURSOR_BINDING_DRIFT"

    codec, historical = _cursor(mode="AS_OF")
    with pytest.raises(EosTemporalProjectQueryError) as mode_drift:
        codec.decode_current_snapshot(
            historical,
            tenant_id=TENANT_ID,
            subject_id=SUBJECT_ID,
            authority_revision=AUTHORITY_REVISION,
        )
    assert mode_drift.value.error_code == "TEMPORAL_PROJECT_CURSOR_BINDING_DRIFT"

    with pytest.raises(EosTemporalProjectQueryError) as inspection_drift:
        codec.inspect(historical, tenant_id="OTHER", subject_id=SUBJECT_ID)
    assert inspection_drift.value.error_code == "TEMPORAL_PROJECT_CURSOR_BINDING_DRIFT"


@pytest.mark.parametrize("value", ("invalid", "e30", "W10"))
def test_cursor_rejects_malformed_envelopes(value: str) -> None:
    codec = EosTemporalProjectCursorCodec(CURSOR_SECRET)
    with pytest.raises(EosTemporalProjectQueryError) as raised:
        codec.inspect(value, tenant_id=TENANT_ID, subject_id=SUBJECT_ID)
    assert raised.value.error_code == "TEMPORAL_PROJECT_CURSOR_INVALID"


@pytest.mark.parametrize(
    "payload",
    (
        {"mode": "FISCAL_YEAR", "fiscal_year": 2026, "fiscal_month": 1},
        {"mode": "CURRENT", "as_of": "2026-01-01"},
    ),
)
def test_selector_rejects_cross_mode_fields(payload: dict[str, object]) -> None:
    with pytest.raises(EosTemporalProjectQueryError):
        normalize_project_temporal_selector(
            payload,
            business_timezone="Asia/Seoul",
            server_now=NOW,
        )


def test_temporal_value_supports_dates_and_aware_datetimes() -> None:
    timezone = ZoneInfo("Asia/Seoul")
    assert temporal._temporal_value("when", date(2026, 12, 17), timezone) == datetime(
        2026, 12, 16, 15, tzinfo=UTC
    )
    assert temporal._temporal_value("when", NOW, timezone) == NOW
    assert temporal._temporal_value("when", "2026-12-17", timezone) == datetime(
        2026, 12, 16, 15, tzinfo=UTC
    )


@pytest.mark.parametrize(
    ("call", "error_code"),
    (
        (lambda: temporal._temporal_value("when", datetime(2026, 1, 1), ZoneInfo("UTC")), "TEMPORAL_PROJECT_SELECTOR_INVALID"),
        (lambda: temporal._temporal_value("when", "not-a-date", ZoneInfo("UTC")), "TEMPORAL_PROJECT_SELECTOR_INVALID"),
        (lambda: temporal._aware("not-a-date"), "TEMPORAL_PROJECT_SELECTOR_INVALID"),
        (lambda: temporal._aware(datetime(2026, 1, 1)), "TEMPORAL_PROJECT_SELECTOR_INVALID"),
        (lambda: temporal._scoped("tenant_id", "bad value", maximum=10), "TEMPORAL_PROJECT_ARGUMENT_INVALID"),
        (lambda: temporal._text("name", " ", maximum=10), "TEMPORAL_PROJECT_ARGUMENT_INVALID"),
        (lambda: temporal._project_code("bad"), "TEMPORAL_PROJECT_ARGUMENT_INVALID"),
        (lambda: temporal._hash("hash", "bad"), "TEMPORAL_PROJECT_ARGUMENT_INVALID"),
        (lambda: temporal._bounded_int("limit", True, minimum=1, maximum=10), "TEMPORAL_PROJECT_ARGUMENT_INVALID"),
        (lambda: temporal._bounded_int("limit", "bad", minimum=1, maximum=10), "TEMPORAL_PROJECT_ARGUMENT_INVALID"),
        (lambda: temporal._bounded_int("limit", 11, minimum=1, maximum=10), "TEMPORAL_PROJECT_ARGUMENT_INVALID"),
    ),
)
def test_temporal_argument_helpers_fail_closed(call, error_code: str) -> None:
    with pytest.raises(EosTemporalProjectQueryError) as raised:
        call()
    assert raised.value.error_code == error_code


def _event(
    *,
    project_id: str,
    project_code: str,
    previous: str,
    current: str,
    version: int,
    occurred_at: str,
) -> dict[str, object]:
    payload = {
        "project_id": project_id,
        "project_code": project_code,
        "previous_state": previous,
        "current_state": current,
        "project_version": version,
        "occurred_at": occurred_at,
    }
    return {
        "event_payload": payload,
        "event_payload_hash": semantic_sha256_hash_ref(payload),
    }


def test_lifecycle_evidence_rejects_binding_and_sequence_drift() -> None:
    project = {
        "tenant_id": TENANT_ID,
        "project_id": "project-1",
        "project_code": "T001D260001",
        "status": "ACTIVE",
        "version": 2,
    }
    selector = NormalizedProjectTemporalSelector(
        "AS_OF", NOW, NOW, True, "UTC", ("ACTIVE",)
    )
    wrong_binding = _event(
        project_id="project-other",
        project_code="T001D260001",
        previous="SUBMITTED",
        current="ACTIVE",
        version=1,
        occurred_at="2026-01-01T00:00:00+00:00",
    )
    with pytest.raises(EosTemporalProjectQueryError, match="binding"):
        _lifecycle_evidence(
            project=project, events=[wrong_binding], selector=selector
        )

    discontinuous = [
        _event(
            project_id="project-1",
            project_code="T001D260001",
            previous="SUBMITTED",
            current="ACTIVE",
            version=1,
            occurred_at="2026-01-01T00:00:00+00:00",
        ),
        _event(
            project_id="project-1",
            project_code="T001D260001",
            previous="INACTIVE",
            current="CLOSING",
            version=2,
            occurred_at="2026-06-01T00:00:00+00:00",
        ),
    ]
    with pytest.raises(EosTemporalProjectQueryError, match="not continuous"):
        _lifecycle_evidence(
            project=project, events=discontinuous, selector=selector
        )


class _Repository:
    def __init__(self) -> None:
        self.project = {
            "tenant_id": TENANT_ID,
            "project_id": "project-1",
            "project_code": "T001D260001",
            "name": "Project",
            "status": "ACTIVE",
            "start_date": date(2026, 1, 1),
            "end_date": None,
            "currency": "KRW",
            "version": 1,
        }

    def resolve_project_reference(self, **request):
        return self.project

    def resolve_membership_point_evidence(self, **request):
        return {"kind": "point"}

    def resolve_membership_range_evidence(self, **request):
        return {"kind": "range"}

    def resolve_membership_point_evidence_batch(self, **request):
        return {"kind": "batch"}

    def resolve_membership_evidence(self, **request):
        return {self.project["project_id"]: {"outcome": "FOUND"}}

    def resolve_lifecycle_evidence(self, **request):
        return {
            self.project["project_id"]: {
                "outcome": "FOUND",
                "states": ["ACTIVE"],
            }
        }

    def list_subject_projects_after(self, **request):
        return []


def test_service_delegates_owner_evidence_and_projects_candidate() -> None:
    repository = _Repository()
    service = EosTemporalProjectQueryService(
        repository=repository,  # type: ignore[arg-type]
        cursor_codec=EosTemporalProjectCursorCodec(CURSOR_SECRET),
    )
    assert service.resolve_project_reference(project_code="T001D260001")[
        "project_id"
    ] == "project-1"
    assert service.resolve_membership_point_evidence()["kind"] == "point"
    assert service.resolve_membership_range_evidence()["kind"] == "range"
    assert service.resolve_membership_point_evidence_batch()["kind"] == "batch"
    assert service.resolve_lifecycle_evidence(
        tenant_id=TENANT_ID,
        projects=(),
        selector=NormalizedProjectTemporalSelector(
            "CURRENT", NOW, NOW, True, "UTC", ("ACTIVE",)
        ),
    )["project-1"]["outcome"] == "FOUND"

    candidate = service.get_candidate(
        tenant_id=TENANT_ID,
        subject_id=SUBJECT_ID,
        selector_payload={},
        business_timezone="UTC",
        server_now=NOW,
        project_code="T001D260001",
    )
    assert candidate["item"]["project"]["project_code"] == "T001D260001"


class _BroadRepository(_Repository):
    def list_subject_projects_after(self, **request):
        return [
            {**self.project, "project_id": f"project-{index}"}
            for index in range(101)
        ]


def test_list_candidates_fails_closed_when_scan_budget_is_exceeded() -> None:
    service = EosTemporalProjectQueryService(
        repository=_BroadRepository(),  # type: ignore[arg-type]
        cursor_codec=EosTemporalProjectCursorCodec(CURSOR_SECRET),
        maximum_scan=100,
    )
    with pytest.raises(EosTemporalProjectQueryError) as raised:
        service.list_candidates(
            tenant_id=TENANT_ID,
            subject_id=SUBJECT_ID,
            selector_payload={},
            business_timezone="UTC",
            authority_revision=AUTHORITY_REVISION,
            server_now=NOW,
        )
    assert raised.value.error_code == "TEMPORAL_PROJECT_SCAN_LIMIT_EXCEEDED"


def test_unavailable_error_preserves_retry_contract() -> None:
    error = temporal._unavailable()
    assert error.status_code == 503
    assert error.retryable is True


class _FailedSession:
    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None

    def execute(self, _statement):
        raise SQLAlchemyError("database unavailable")


def test_repository_translates_database_failures_to_retryable_unavailable() -> None:
    repository = SqlAlchemyEosTemporalProjectQueryRepository(_FailedSession)
    calls = (
        lambda: repository.resolve_project_reference(
            tenant_id=TENANT_ID, project_code="T001D260001"
        ),
        lambda: repository.list_subject_projects_after(
            tenant_id=TENANT_ID,
            subject_id=SUBJECT_ID,
            after_project_code=None,
            limit=10,
        ),
        lambda: repository.resolve_lifecycle_evidence(
            tenant_id=TENANT_ID,
            projects=(
                {"project_id": "project-1", "project_code": "T001D260001"},
            ),
            selector=NormalizedProjectTemporalSelector(
                "CURRENT", NOW, NOW, True, "UTC", ("ACTIVE",)
            ),
        ),
    )
    for call in calls:
        with pytest.raises(EosTemporalProjectQueryError) as raised:
            call()
        assert raised.value.status_code == 503
        assert raised.value.retryable is True


def test_repository_membership_evidence_methods_delegate_without_reinterpretation() -> None:
    repository = SqlAlchemyEosTemporalProjectQueryRepository(_FailedSession)

    class History:
        def resolve_point_evidence(self, **request):
            return {"kind": "point", **request}

        def resolve_candidate_evidence(self, **request):
            return {"kind": "range", **request}

        def resolve_candidate_point_evidence(self, **request):
            return {"kind": "batch", **request}

    repository._membership_history = History()  # type: ignore[assignment]
    assert repository.resolve_membership_point_evidence(
        tenant_id=TENANT_ID,
        project_id="project-1",
        subject_id=SUBJECT_ID,
        as_of=NOW,
    )["kind"] == "point"
    assert repository.resolve_membership_range_evidence(
        tenant_id=TENANT_ID,
        subject_id=SUBJECT_ID,
        project_ids=("project-1",),
        range_start=NOW,
        range_end=NOW,
    )["kind"] == "range"
    assert repository.resolve_membership_point_evidence_batch(
        tenant_id=TENANT_ID,
        subject_id=SUBJECT_ID,
        project_ids=("project-1",),
        as_of=NOW,
    )["kind"] == "batch"
