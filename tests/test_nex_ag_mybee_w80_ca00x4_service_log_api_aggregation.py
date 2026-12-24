from __future__ import annotations

import base64
import json
import threading
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient
from nex_ag.operations import register_service_log_routes
from nex_ag.service_log_aggregation import (
    AG_SERVICE_LOG_SOURCE_IDS,
    AgServiceLogAggregationError,
    AgServiceLogApiAggregator,
    HttpAgOwnerServiceLogClient,
    build_default_ag_service_log_api_aggregator,
    decode_ag_service_log_cursor,
    encode_ag_service_log_cursor,
    normalize_ag_service_log_service_ids,
    plan_ag_service_log_query,
)
from nex_runtime import (
    InMemoryServiceLogStore,
    SERVICE_SPECS,
    build_service_app,
    build_service_log_entry,
    issue_mock_service_token,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

TRACE_ID = "a" * 32
REQUEST_TRACE_ID = "b" * 32


def _entry(
    service_id: str,
    suffix: str,
    observed_at: str,
    *,
    trace_id: str = TRACE_ID,
) -> dict[str, Any]:
    return build_service_log_entry(
        service_id=service_id,
        severity="ERROR" if suffix.endswith("e") else "INFO",
        logger_name=f"{service_id}.runtime",
        message=f"operation {suffix}",
        trace_id=trace_id,
        request_id=f"request-{suffix}",
        job_id=f"job-{suffix}",
        subject_ref={"type": "runtime.job", "id": f"job-{suffix}"},
        attributes={"event_code": f"runtime.{suffix}"},
        observed_at=observed_at,
        log_id=f"{service_id}-{suffix}",
    )


@dataclass
class FakeOwnerClient:
    service_id: str
    entries: list[dict[str, Any]] = field(default_factory=list)
    failure: AgServiceLogAggregationError | None = None
    delay_seconds: float = 0.0
    tracker: dict[str, Any] | None = None

    def list_logs(self, **kwargs: Any) -> dict[str, Any]:
        self._enter()
        try:
            if self.failure is not None:
                raise self.failure
            filters = kwargs["filters"]
            selected = [
                item
                for item in self.entries
                if all(
                    filters.get(key) in (None, item.get(key))
                    for key in ("trace_id", "request_id", "job_id", "severity")
                )
            ]
            offset = int(kwargs["cursor"] or "0")
            limit = kwargs["limit"]
            page = selected[offset : offset + limit]
            next_offset = offset + len(page)
            return {
                "source_status": "AVAILABLE" if page else "EMPTY",
                "items": page,
                "next_cursor": (
                    str(next_offset) if next_offset < len(selected) else None
                ),
            }
        finally:
            self._leave()

    def get_log(self, log_id: str, **kwargs: Any) -> dict[str, Any] | None:
        self._enter()
        try:
            if self.failure is not None:
                raise self.failure
            return next(
                (item for item in self.entries if item["log_id"] == log_id),
                None,
            )
        finally:
            self._leave()

    def _enter(self) -> None:
        if self.tracker is not None:
            with self.tracker["lock"]:
                self.tracker["active"] += 1
                self.tracker["maximum"] = max(
                    self.tracker["maximum"], self.tracker["active"]
                )
        if self.delay_seconds:
            time.sleep(self.delay_seconds)

    def _leave(self) -> None:
        if self.tracker is not None:
            with self.tracker["lock"]:
                self.tracker["active"] -= 1


def _aggregator(*clients: FakeOwnerClient, max_workers: int = 4):
    return AgServiceLogApiAggregator(
        clients={client.service_id: client for client in clients},
        max_workers=max_workers,
    )


def _aggregate(
    aggregator: AgServiceLogApiAggregator,
    *,
    plan=None,
    cursor: str | None = None,
    q: str | None = None,
    event_code: str | None = None,
    limit: int = 2,
) -> dict[str, Any]:
    return aggregator.aggregate(
        plan=plan
        or plan_ag_service_log_query(
            service_id=None,
            service_ids=("nex-oa", "nex-cx"),
            trace_id=None,
            request_id=None,
            job_id=None,
        ),
        severity=None,
        logger_name=None,
        trace_id_filter=None,
        request_id_filter=None,
        job_id=None,
        subject_type=None,
        subject_id=None,
        q=q,
        observed_from=None,
        observed_to=None,
        cursor=cursor,
        limit=limit,
        request_id="request-aggregate",
        request_trace_id=REQUEST_TRACE_ID,
        event_code=event_code,
    )


def _auth_headers() -> dict[str, str]:
    token = issue_mock_service_token(
        service_id="nex-ag",
        audience="nex-ag",
        scopes=("service:call",),
    )
    return {
        "Authorization": f"Bearer {token.access_token}",
        "traceparent": f"00-{REQUEST_TRACE_ID}-00f067aa0ba902b7-01",
    }


def test_query_planner_uses_all_sources_for_correlation_and_explicit_time_range() -> None:
    correlated = plan_ag_service_log_query(
        service_id="nex-cx",
        service_ids=None,
        trace_id=TRACE_ID,
        request_id=None,
        job_id=None,
    )
    assert correlated.mode == "CORRELATED"
    assert correlated.service_ids == AG_SERVICE_LOG_SOURCE_IDS
    assert correlated.to_projection()["fan_out"] == "BOUNDED_PARALLEL"

    selected = plan_ag_service_log_query(
        service_id=None,
        service_ids=" nex-cx,nex-oa,nex-cx ",
        trace_id=None,
        request_id=None,
        job_id=None,
    )
    assert selected.mode == "TIME_RANGE"
    assert selected.service_ids == ("nex-cx", "nex-oa")

    with pytest.raises(AgServiceLogAggregationError) as missing:
        plan_ag_service_log_query(
            service_id=None,
            service_ids=None,
            trace_id=None,
            request_id=None,
            job_id=None,
        )
    assert missing.value.error_code == "ag.service_log_service_selection_required"

    with pytest.raises(AgServiceLogAggregationError) as conflict:
        plan_ag_service_log_query(
            service_id="nex-cx",
            service_ids="nex-oa",
            trace_id=None,
            request_id=None,
            job_id=None,
        )
    assert conflict.value.error_code == "ag.service_log_service_selection_conflict"


def test_service_selection_and_cursor_fail_closed() -> None:
    assert normalize_ag_service_log_service_ids(None) is None
    assert normalize_ag_service_log_service_ids(("nex-oa",)) == ("nex-oa",)

    for invalid, error_code in (
        (" , ", "ag.service_log_service_selection_invalid"),
        ("nex-unknown", "ag.service_log_service_invalid"),
    ):
        with pytest.raises(AgServiceLogAggregationError) as exc_info:
            normalize_ag_service_log_service_ids(invalid)
        assert exc_info.value.error_code == error_code

    digest = semantic_sha256_hash_ref({"query": "one"})
    cursor = encode_ag_service_log_cursor(query_digest=digest, offset=3)
    assert decode_ag_service_log_cursor(cursor, query_digest=digest) == 3
    for invalid_cursor, invalid_digest in (
        ("not-base64", digest),
        (cursor, semantic_sha256_hash_ref({"query": "two"})),
    ):
        with pytest.raises(AgServiceLogAggregationError) as exc_info:
            decode_ag_service_log_cursor(
                invalid_cursor,
                query_digest=invalid_digest,
            )
        assert exc_info.value.error_code == "ag.service_log_cursor_invalid"

    decoded = json.loads(
        base64.urlsafe_b64decode(
            (cursor + "=" * (-len(cursor) % 4)).encode("ascii")
        ).decode("utf-8")
    )
    for mutation in (
        lambda value: value.pop("cursor_hash"),
        lambda value: value.__setitem__("cursor_hash", "sha256:tampered"),
        lambda value: value.__setitem__("offset", -1),
    ):
        changed = dict(decoded)
        mutation(changed)
        if "cursor_hash" in changed and changed["offset"] == -1:
            unsigned = {key: value for key, value in changed.items() if key != "cursor_hash"}
            changed["cursor_hash"] = semantic_sha256_hash_ref(unsigned)
        encoded = base64.urlsafe_b64encode(
            json.dumps(changed, sort_keys=True).encode("utf-8")
        ).decode("ascii").rstrip("=")
        with pytest.raises(AgServiceLogAggregationError):
            decode_ag_service_log_cursor(encoded, query_digest=digest)


def test_aggregator_merges_deterministically_paginates_and_filters_query() -> None:
    aggregator = _aggregator(
        FakeOwnerClient(
            "nex-oa",
            [
                _entry("nex-oa", "oa-2", "2026-12-17T03:00:00Z"),
                _entry("nex-oa", "oa-1", "2026-12-17T01:00:00Z"),
            ],
        ),
        FakeOwnerClient(
            "nex-cx",
            [
                _entry("nex-cx", "cx-2", "2026-12-17T04:00:00Z"),
                _entry("nex-cx", "cx-1", "2026-12-17T02:00:00Z"),
            ],
        ),
    )

    first = _aggregate(aggregator, limit=2)
    assert first["projection_status"] == "READY"
    assert [item["service_id"] for item in first["logs"]] == [
        "nex-cx",
        "nex-oa",
    ]
    assert first["pagination"]["next_cursor"]
    assert first["source_statuses"]["nex-cx"]["status"] == "AVAILABLE"

    second = _aggregate(
        aggregator,
        cursor=first["pagination"]["next_cursor"],
        limit=2,
    )
    assert [item["log_id"] for item in second["logs"]] == [
        "nex-cx-cx-1",
        "nex-oa-oa-1",
    ]
    assert second["pagination"]["next_cursor"] is None

    filtered = _aggregate(aggregator, q="runtime.cx-1", limit=10)
    assert [item["log_id"] for item in filtered["logs"]] == ["nex-cx-cx-1"]

    with pytest.raises(AgServiceLogAggregationError) as cursor_mismatch:
        _aggregate(
            aggregator,
            cursor=first["pagination"]["next_cursor"],
            q="changed-query",
        )
    assert cursor_mismatch.value.error_code == "ag.service_log_cursor_invalid"


def test_aggregator_is_bounded_parallel_and_preserves_partial_source_status() -> None:
    tracker = {"lock": threading.Lock(), "active": 0, "maximum": 0}
    clients = [
        FakeOwnerClient(
            service_id,
            [_entry(service_id, "one", "2026-12-17T01:00:00Z")],
            delay_seconds=0.03,
            tracker=tracker,
        )
        for service_id in ("nex-oa", "nex-cx", "nex-mo", "nex-wa")
    ]
    plan = plan_ag_service_log_query(
        service_id=None,
        service_ids=tuple(client.service_id for client in clients),
        trace_id=None,
        request_id=None,
        job_id=None,
    )
    projection = _aggregate(
        _aggregator(*clients, max_workers=2),
        plan=plan,
        limit=10,
    )
    assert projection["projection_status"] == "READY", projection[
        "source_statuses"
    ]
    assert tracker["maximum"] == 2

    unavailable = AgServiceLogAggregationError(
        "ag.source.down",
        "private detail",
        status_code=503,
        retryable=True,
        source_status="UNAVAILABLE",
    )
    partial = _aggregate(
        _aggregator(
            FakeOwnerClient(
                "nex-oa",
                [_entry("nex-oa", "ok", "2026-12-17T01:00:00Z")],
            ),
            FakeOwnerClient("nex-cx", failure=unavailable),
        ),
        limit=10,
    )
    assert partial["projection_status"] == "DEGRADED"
    assert partial["source_statuses"]["nex-cx"] == {
        "status": "UNAVAILABLE",
        "log_count": 0,
        "error_code": "ag.source.down",
        "retryable": True,
    }
    assert "private detail" not in str(partial)

    all_down = _aggregate(
        _aggregator(
            FakeOwnerClient("nex-oa", failure=unavailable),
            FakeOwnerClient("nex-cx", failure=unavailable),
        )
    )
    assert all_down["projection_status"] == "UNAVAILABLE"

    missing_client_plan = plan_ag_service_log_query(
        service_id=None,
        service_ids=("nex-oa", "nex-wa"),
        trace_id=None,
        request_id=None,
        job_id=None,
    )
    missing_client = _aggregate(
        _aggregator(FakeOwnerClient("nex-oa", [])),
        plan=missing_client_plan,
    )
    assert missing_client["source_statuses"]["nex-wa"]["error_code"] == (
        "ag.service_log_source_not_configured"
    )
    assert missing_client["source_statuses"]["nex-wa"]["status"] == (
        "NOT_CONFIGURED"
    )


def test_aggregator_event_code_filter_is_exact_and_cursor_bound() -> None:
    aggregator = _aggregator(
        FakeOwnerClient(
            "nex-oa",
            [
                _entry("nex-oa", "approval.created", "2026-12-17T01:00:00Z"),
                _entry("nex-oa", "approval.created.extra", "2026-12-17T01:00:01Z"),
            ],
        ),
        FakeOwnerClient(
            "nex-cx",
            [_entry("nex-cx", "approval.created", "2026-12-17T01:00:02Z")],
        ),
    )

    projection = _aggregate(
        aggregator,
        event_code="runtime.approval.created",
        limit=10,
    )

    assert [item["log_id"] for item in projection["logs"]] == [
        "nex-cx-approval.created",
        "nex-oa-approval.created",
    ]
    assert projection["filters"]["event_code"] == "runtime.approval.created"
    assert projection["filters"]["q"] is None


def test_aggregator_pages_owner_sources_until_target_count() -> None:
    entries = [
        _entry(
            "nex-oa",
            f"bulk-{index:03d}",
            f"2026-12-17T{(index // 60) % 24:02d}:{index % 60:02d}:00Z",
        )
        for index in range(205)
    ]
    projection = _aggregate(
        _aggregator(FakeOwnerClient("nex-oa", entries)),
        plan=plan_ag_service_log_query(
            service_id="nex-oa",
            service_ids=None,
            trace_id=None,
            request_id=None,
            job_id=None,
        ),
        limit=205,
    )
    assert projection["pagination"]["returned"] == 205
    assert projection["source_statuses"]["nex-oa"]["log_count"] == 205


def test_detail_resolution_handles_found_missing_conflict_and_unavailable() -> None:
    item = _entry("nex-oa", "detail", "2026-12-17T01:00:00Z")
    aggregator = _aggregator(
        FakeOwnerClient("nex-oa", [item]),
        FakeOwnerClient("nex-cx", []),
    )
    detail = aggregator.resolve_detail(
        item["log_id"],
        service_ids=None,
        request_id="request-detail",
        request_trace_id=REQUEST_TRACE_ID,
    )
    assert detail["projection_status"] == "DEGRADED"
    assert detail["log"]["log_id"] == item["log_id"]
    assert detail["summary"]["subject_ref"]["id"] == "job-detail"

    with pytest.raises(AgServiceLogAggregationError) as missing:
        aggregator.resolve_detail(
            "missing",
            service_ids=("nex-oa", "nex-cx"),
            request_id="request-detail",
            request_trace_id=REQUEST_TRACE_ID,
        )
    assert missing.value.status_code == 404

    duplicate = dict(item)
    duplicate["service_id"] = "nex-cx"
    duplicate["log_id"] = item["log_id"]
    with pytest.raises(AgServiceLogAggregationError) as conflict:
        _aggregator(
            FakeOwnerClient("nex-oa", [item]),
            FakeOwnerClient("nex-cx", [duplicate]),
        ).resolve_detail(
            item["log_id"],
            service_ids=("nex-oa", "nex-cx"),
            request_id="request-detail",
            request_trace_id=REQUEST_TRACE_ID,
        )
    assert conflict.value.error_code == "ag.service_log_identity_conflict"

    unavailable = AgServiceLogAggregationError(
        "ag.source.down",
        "down",
        status_code=503,
        source_status="UNAVAILABLE",
    )
    with pytest.raises(AgServiceLogAggregationError) as all_down:
        _aggregator(
            FakeOwnerClient("nex-oa", failure=unavailable),
            FakeOwnerClient("nex-cx", failure=unavailable),
        ).resolve_detail(
            "missing",
            service_ids=("nex-oa", "nex-cx"),
            request_id="request-detail",
            request_trace_id=REQUEST_TRACE_ID,
        )
    assert all_down.value.error_code == "ag.service_log_sources_unavailable"


def test_http_owner_client_signs_requests_and_validates_contract() -> None:
    item = _entry("nex-cx", "http", "2026-12-17T01:00:00Z")
    calls: list[dict[str, Any]] = []

    def requester(method: str, url: str, **kwargs: Any) -> httpx.Response:
        calls.append({"method": method, "url": url, **kwargs})
        if url.endswith("/missing"):
            return httpx.Response(
                404,
                json={"error_code": "service_log_projection.not_found"},
            )
        if url.endswith(f"/{item['log_id']}"):
            return httpx.Response(
                200,
                json={
                    "projection_schema_version": "owner_service_log_detail.v1",
                    "source_service_id": "nex-cx",
                    "source_status": "AVAILABLE",
                    "item": item,
                },
            )
        return httpx.Response(
            200,
            json={
                "projection_schema_version": "owner_service_log_projection.v1",
                "source_service_id": "nex-cx",
                "source_status": "AVAILABLE",
                "items": [item],
                "next_cursor": None,
            },
        )

    client = HttpAgOwnerServiceLogClient(
        service_id="nex-cx",
        base_url="http://cx.local",
        service_token="signed-token",
        requester=requester,
    )
    listed = client.list_logs(
        filters={"trace_id": TRACE_ID},
        cursor=None,
        limit=500,
        request_id="request-http",
        trace_id=REQUEST_TRACE_ID,
    )
    assert listed["items"] == [item]
    assert calls[0]["params"]["limit"] == 200
    assert calls[0]["headers"]["Authorization"] == "Bearer signed-token"
    assert calls[0]["headers"]["X-Service-ID"] == "nex-ag"
    assert client.get_log(
        item["log_id"],
        request_id="request-http",
        trace_id=REQUEST_TRACE_ID,
    ) == item
    assert client.get_log(
        "missing",
        request_id="request-http",
        trace_id=REQUEST_TRACE_ID,
    ) is None

    invalid = HttpAgOwnerServiceLogClient(
        service_id="nex-cx",
        base_url="http://cx.local",
        service_token="signed-token",
        requester=lambda *args, **kwargs: httpx.Response(200, json=[]),
    )
    with pytest.raises(AgServiceLogAggregationError) as bad_contract:
        invalid.list_logs(
            filters={},
            cursor=None,
            limit=1,
            request_id="request-http",
            trace_id=REQUEST_TRACE_ID,
        )
    assert bad_contract.value.error_code == "ag.service_log_source_contract_invalid"


@pytest.mark.parametrize(
    ("payload", "detail"),
    [
        (
            {
                "projection_schema_version": "wrong",
                "source_service_id": "nex-cx",
                "source_status": "AVAILABLE",
                "items": [],
                "next_cursor": None,
            },
            False,
        ),
        (
            {
                "projection_schema_version": "owner_service_log_projection.v1",
                "source_service_id": "nex-oa",
                "source_status": "AVAILABLE",
                "items": [],
                "next_cursor": None,
            },
            False,
        ),
        (
            {
                "projection_schema_version": "owner_service_log_projection.v1",
                "source_service_id": "nex-cx",
                "source_status": "BROKEN",
                "items": [],
                "next_cursor": None,
            },
            False,
        ),
        (
            {
                "projection_schema_version": "owner_service_log_projection.v1",
                "source_service_id": "nex-cx",
                "source_status": "AVAILABLE",
                "items": {},
                "next_cursor": None,
            },
            False,
        ),
        (
            {
                "projection_schema_version": "owner_service_log_projection.v1",
                "source_service_id": "nex-cx",
                "source_status": "AVAILABLE",
                "items": [],
                "next_cursor": 123,
            },
            False,
        ),
        (
            {
                "projection_schema_version": "wrong",
                "source_service_id": "nex-cx",
                "item": {},
            },
            True,
        ),
        (
            {
                "projection_schema_version": "owner_service_log_detail.v1",
                "source_service_id": "nex-oa",
                "item": {},
            },
            True,
        ),
    ],
)
def test_http_owner_client_rejects_projection_contract_drift(
    payload: dict[str, Any],
    detail: bool,
) -> None:
    client = HttpAgOwnerServiceLogClient(
        service_id="nex-cx",
        base_url="http://cx.local",
        service_token="signed-token",
        requester=lambda *args, **kwargs: httpx.Response(200, json=payload),
    )
    with pytest.raises(AgServiceLogAggregationError) as exc_info:
        if detail:
            client.get_log(
                "log",
                request_id="request-http",
                trace_id=REQUEST_TRACE_ID,
            )
        else:
            client.list_logs(
                filters={},
                cursor=None,
                limit=1,
                request_id="request-http",
                trace_id=REQUEST_TRACE_ID,
            )
    assert exc_info.value.error_code == "ag.service_log_source_contract_invalid"


@pytest.mark.parametrize(
    ("requester", "token", "error_code"),
    [
        (
            lambda *args, **kwargs: (_ for _ in ()).throw(
                httpx.TimeoutException("timeout")
            ),
            "signed-token",
            "ag.service_log_source_timeout",
        ),
        (
            lambda *args, **kwargs: (_ for _ in ()).throw(
                httpx.ConnectError("down")
            ),
            "signed-token",
            "ag.service_log_source_transport_failed",
        ),
        (
            lambda *args, **kwargs: httpx.Response(200, json={}),
            " whitespace ",
            "ag.outbound_service_token_invalid",
        ),
    ],
)
def test_http_owner_client_maps_transport_and_token_failures(
    requester: Any,
    token: str,
    error_code: str,
) -> None:
    client = HttpAgOwnerServiceLogClient(
        service_id="nex-cx",
        base_url="http://cx.local",
        service_token=token,
        requester=requester,
    )
    with pytest.raises(AgServiceLogAggregationError) as exc_info:
        client.list_logs(
            filters={},
            cursor=None,
            limit=1,
            request_id="request-http",
            trace_id=REQUEST_TRACE_ID,
        )
    assert exc_info.value.error_code == error_code
    assert "timeout" not in exc_info.value.detail
    assert str(exc_info.value) == exc_info.value.detail


def test_http_owner_client_maps_remote_errors_and_invalid_entries() -> None:
    for response, expected_code, expected_status in (
        (
            httpx.Response(403, json={"error_code": 123}),
            "ag.service_log_source_request_failed",
            "DEGRADED",
        ),
        (
            httpx.Response(503, content=b"not-json"),
            "ag.service_log_source_contract_invalid",
            "DEGRADED",
        ),
    ):
        client = HttpAgOwnerServiceLogClient(
            service_id="nex-cx",
            base_url="http://cx.local",
            service_token="signed-token",
            requester=lambda *args, response=response, **kwargs: response,
        )
        with pytest.raises(AgServiceLogAggregationError) as exc_info:
            client.list_logs(
                filters={},
                cursor=None,
                limit=1,
                request_id="request-http",
                trace_id=REQUEST_TRACE_ID,
            )
        assert exc_info.value.error_code == expected_code
        assert exc_info.value.source_status == expected_status

    malformed_entries = (
        ["not-an-object"],
        [{"service_id": "nex-cx"}],
        [_entry("nex-oa", "wrong", "2026-12-17T01:00:00Z")],
    )
    for items in malformed_entries:
        client = HttpAgOwnerServiceLogClient(
            service_id="nex-cx",
            base_url="http://cx.local",
            service_token="signed-token",
            requester=lambda *args, items=items, **kwargs: httpx.Response(
                200,
                json={
                    "projection_schema_version": "owner_service_log_projection.v1",
                    "source_service_id": "nex-cx",
                    "source_status": "AVAILABLE",
                    "items": items,
                    "next_cursor": None,
                },
            ),
        )
        with pytest.raises(AgServiceLogAggregationError):
            client.list_logs(
                filters={},
                cursor=None,
                limit=1,
                request_id="request-http",
                trace_id=REQUEST_TRACE_ID,
            )


def test_constructor_guards_reject_invalid_clients_and_settings() -> None:
    for kwargs in (
        {"service_id": "unknown", "base_url": "http://x"},
        {"service_id": "nex-cx", "base_url": " bad "},
        {"service_id": "nex-cx", "base_url": "http://x", "timeout_seconds": 0},
    ):
        with pytest.raises(ValueError):
            HttpAgOwnerServiceLogClient(**kwargs)

    with pytest.raises(ValueError):
        AgServiceLogApiAggregator(
            clients={"unknown": FakeOwnerClient("nex-oa")},
        )
    for max_workers in (0, 9):
        with pytest.raises(ValueError):
            AgServiceLogApiAggregator(clients={}, max_workers=max_workers)


def test_default_aggregator_resolves_all_owner_endpoints_and_env_guards() -> None:
    aggregator = build_default_ag_service_log_api_aggregator(
        {
            "NEX_SERVICE_TOKEN_ROLLOUT_PROFILE": "TEST_MOCK",
            "NEX_AG_SERVICE_LOG_SOURCE_TIMEOUT_SECONDS": "2.5",
            "NEX_AG_SERVICE_LOG_MAX_WORKERS": "3",
            "NEX_WA_BASE_URL": "http://wa.internal:18108",
            "NEX_HR_BASE_URL": "http://hr.internal:18109",
            "NEX_AG_TO_HR_SERVICE_TOKEN": "unit-test-hr-token",
        }
    )
    assert tuple(aggregator.clients) == AG_SERVICE_LOG_SOURCE_IDS
    assert aggregator.max_workers == 3
    assert aggregator.clients["nex-wa"].base_url == "http://wa.internal:18108"
    assert len(aggregator.clients) == 9
    assert aggregator.clients["nex-hr"].base_url == "http://hr.internal:18109"
    assert aggregator.clients["nex-hr"].service_token == "unit-test-hr-token"

    for env in (
        {"NEX_AG_SERVICE_LOG_SOURCE_TIMEOUT_SECONDS": "zero"},
        {"NEX_AG_SERVICE_LOG_SOURCE_TIMEOUT_SECONDS": "0"},
        {"NEX_AG_SERVICE_LOG_MAX_WORKERS": "many"},
        {"NEX_AG_SERVICE_LOG_MAX_WORKERS": "9"},
    ):
        with pytest.raises(ValueError):
            build_default_ag_service_log_api_aggregator(env)


def test_public_route_uses_api_query_planner_and_preserves_local_contract() -> None:
    item = _entry("nex-cx", "route", "2026-12-17T01:00:00Z")
    aggregator = _aggregator(FakeOwnerClient("nex-cx", [item]))
    app = build_service_app(SERVICE_SPECS["nex-ag"])
    register_service_log_routes(app, api_aggregator=aggregator)
    client = TestClient(app)

    missing_selection = client.get(
        "/admin/v1/operations/logs",
        headers=_auth_headers(),
    )
    response = client.get(
        "/admin/v1/operations/logs",
        params={"service_ids": "nex-cx", "limit": 20},
        headers=_auth_headers(),
    )
    detail = client.get(
        f"/admin/v1/operations/logs/{item['log_id']}",
        params={"service_id": "nex-cx"},
        headers=_auth_headers(),
    )
    bad_sort = client.get(
        "/admin/v1/operations/logs",
        params={"service_ids": "nex-cx", "sort": "asc"},
        headers=_auth_headers(),
    )

    assert missing_selection.status_code == 400
    assert missing_selection.json()["error_code"] == (
        "ag.service_log_service_selection_required"
    )
    assert response.status_code == 200
    assert response.json()["query_plan"]["service_ids"] == ["nex-cx"]
    assert response.json()["logs"][0]["log_id"] == item["log_id"]
    assert detail.status_code == 200
    assert detail.json()["log"]["log_id"] == item["log_id"]
    assert bad_sort.status_code == 400
    assert bad_sort.json()["error_code"] == "ag.service_log_sort_invalid"


def test_signed_api_mode_aggregates_all_eight_real_owner_projections() -> None:
    owner_clients: dict[str, TestClient] = {}
    owner_http_clients: dict[str, HttpAgOwnerServiceLogClient] = {}

    for index, service_id in enumerate(AG_SERVICE_LOG_SOURCE_IDS):
        app = build_service_app(SERVICE_SPECS[service_id])
        store = InMemoryServiceLogStore()
        store.append(
            _entry(
                service_id,
                f"signed-{index}",
                f"2026-12-17T{index:02d}:00:00Z",
            )
        )
        app.state._nex_service_log_store = store
        host = f"{service_id}.test"
        owner_clients[host] = TestClient(app)
        token = issue_mock_service_token(
            service_id="nex-ag",
            audience=service_id,
            scopes=("service:call", "operations:read"),
        ).access_token
        owner_http_clients[service_id] = HttpAgOwnerServiceLogClient(
            service_id=service_id,
            base_url=f"http://{host}",
            service_token=token,
            requester=lambda method, url, **kwargs: owner_clients[
                urlsplit(url).hostname or ""
            ].request(
                method,
                urlsplit(url).path,
                params=kwargs.get("params"),
                headers=kwargs.get("headers"),
            ),
        )

    aggregator = AgServiceLogApiAggregator(owner_http_clients, max_workers=4)
    projection = aggregator.aggregate(
        plan=plan_ag_service_log_query(
            service_id=None,
            service_ids=None,
            trace_id=TRACE_ID,
            request_id=None,
            job_id=None,
        ),
        severity=None,
        logger_name=None,
        trace_id_filter=TRACE_ID,
        request_id_filter=None,
        job_id=None,
        subject_type=None,
        subject_id=None,
        q=None,
        observed_from=None,
        observed_to=None,
        cursor=None,
        limit=20,
        request_id="signed-api-mode",
        request_trace_id=REQUEST_TRACE_ID,
    )

    assert projection["projection_status"] == "READY", projection[
        "source_statuses"
    ]
    assert projection["query_plan"]["mode"] == "CORRELATED"
    assert set(projection["source_statuses"]) == set(AG_SERVICE_LOG_SOURCE_IDS)
    assert all(
        status["status"] == "AVAILABLE"
        for status in projection["source_statuses"].values()
    )
    assert {entry["service_id"] for entry in projection["logs"]} == set(
        AG_SERVICE_LOG_SOURCE_IDS
    )
