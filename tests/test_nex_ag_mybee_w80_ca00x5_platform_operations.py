from __future__ import annotations

from threading import Lock

from nex_ag.operations import (
    _build_api_service_log_retention_dry_run_projection,
    _build_api_service_log_retention_history_projection,
    build_operation_query_options,
)
from nex_runtime import SERVICE_IDS


class RecordingRetentionClient:
    def __init__(self) -> None:
        self.lock = Lock()
        self.purge_service_ids: list[str] = []
        self.history_service_ids: list[str] = []

    def purge_logs(self, service_id: str, **kwargs):
        with self.lock:
            self.purge_service_ids.append(service_id)
        return {
            "service_id": service_id,
            "candidate_count": 1,
            "deleted_count": 0,
        }

    def list_history(self, service_id: str, **kwargs):
        with self.lock:
            self.history_service_ids.append(service_id)
        return {
            "items": [
                {
                    "service_id": service_id,
                    "execution_id": f"retention-{service_id}",
                    "mode": "DRY_RUN",
                    "execution_status": "SUCCEEDED",
                    "candidate_count": 1,
                    "deleted_count": 0,
                    "recorded_at": "2026-12-17T01:00:00Z",
                }
            ]
        }


def test_api_mode_retention_projects_all_nine_owner_services() -> None:
    source = RecordingRetentionClient()
    service_ids = tuple(sorted(SERVICE_IDS))

    dry_run = _build_api_service_log_retention_dry_run_projection(
        control_client=source,
        service_ids=service_ids,
        retention_days=30,
        limit=100,
        request_id="request-ca00x5",
        trace_id="a" * 32,
    )
    history = _build_api_service_log_retention_history_projection(
        control_client=source,
        service_ids=service_ids,
        mode=None,
        execution_status=None,
        idempotency_key=None,
        query_options=build_operation_query_options(
            limit=100,
            since=None,
            until=None,
            sort="desc",
            cursor=None,
        ),
        request_id="request-ca00x5",
        trace_id="a" * 32,
    )

    assert set(source.purge_service_ids) == set(SERVICE_IDS)
    assert set(source.history_service_ids) == set(SERVICE_IDS)
    assert dry_run["projection_status"] == "READY"
    assert len(SERVICE_IDS) == 9
    assert "nex-hr" in source.purge_service_ids
    assert dry_run["summary"]["selected_service_count"] == 9
    assert dry_run["summary"]["total_candidate_count"] == 9
    assert history["projection_status"] == "READY"
    assert history["summary"]["selected_service_count"] == 9
    assert len(history["retention_history"]) == 9
