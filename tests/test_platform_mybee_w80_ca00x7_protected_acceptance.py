from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient
from nex_ag.service_log_aggregation import (
    AgServiceLogApiAggregator,
    AgServiceLogQueryPlan,
    HttpAgOwnerServiceLogClient,
)
from nex_ag.tenant_safe_operations import (
    AgTenantSafeIssueProjector,
    AgTenantSafeOperationsError,
)
from nex_runtime import (
    SERVICE_SPECS,
    SqlAlchemyServiceLogStore,
    build_service_app,
    build_service_log_entry,
    issue_mock_service_token,
    psycopg_database_url,
)
from psycopg import sql
from run_migrations import load_migrations, run_service_migrations
from sqlalchemy import create_engine, make_url
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

DATABASES = {
    "nex-oa": ("NEX_OA_TEST_DATABASE_URL", "nex_oa_user", "nex_oa_test"),
    "nex-ag": ("NEX_AG_TEST_DATABASE_URL", "nex_ag_user", "nex_ag_test"),
    "nex-ae-api": ("NEX_AE_TEST_DATABASE_URL", "nex_ae_user", "nex_ae_test"),
    "nex-cx": ("NEX_CX_TEST_DATABASE_URL", "nex_cx_user", "nex_cx_test"),
    "nex-mo": ("NEX_MO_TEST_DATABASE_URL", "nex_mo_user", "nex_mo_test"),
    "nex-wc": ("NEX_WC_TEST_DATABASE_URL", "nex_wc_user", "nex_wc_test"),
    "nex-eos": ("NEX_EOS_TEST_DATABASE_URL", "nex_eos_user", "nex_eos_test"),
    "nex-wa": ("NEX_WA_TEST_DATABASE_URL", "nex_wa_user", "nex_wa_test"),
}
ENABLED = os.getenv("NEX_MYBEE_W80_CA00X7_POSTGRES_SMOKE") == "1"
TENANT_ID = "VOX7"
OTHER_TENANT_ID = "VOX8"
TRACE_ID = "7a" * 16


def _scoped_url(database_url: str, schema_name: str) -> str:
    return (
        make_url(database_url)
        .update_query_dict({"options": f"-csearch_path={schema_name},public"})
        .render_as_string(hide_password=False)
    )


def _test_client_requester(client: TestClient):
    def request(
        method: str,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        timeout: float | None = None,
    ) -> httpx.Response:
        del timeout
        path = httpx.URL(url).raw_path.decode("ascii")
        response = client.request(method, path, params=params, headers=headers)
        return httpx.Response(
            response.status_code,
            content=response.content,
            headers=dict(response.headers),
            request=httpx.Request(method, url),
        )

    return request


def _build_clients(
    stores: dict[str, SqlAlchemyServiceLogStore],
) -> tuple[dict[str, HttpAgOwnerServiceLogClient], list[TestClient]]:
    clients: dict[str, HttpAgOwnerServiceLogClient] = {}
    test_clients: list[TestClient] = []
    for service_id, store in stores.items():
        app = build_service_app(
            SERVICE_SPECS[service_id],
            environ={"NEX_PROFILE": "test", "NEX_SERVICE_TOKEN_ROLLOUT_PROFILE": "TEST_MOCK"},
        )
        app.state._nex_service_log_store = store
        test_client = TestClient(app)
        test_clients.append(test_client)
        token = issue_mock_service_token(
            service_id="nex-ag",
            audience=service_id,
            scopes=("service:call", "operations:read"),
        )
        clients[service_id] = HttpAgOwnerServiceLogClient(
            service_id=service_id,
            base_url=f"https://{service_id}.protected.invalid",
            service_token=token.access_token,
            requester=_test_client_requester(test_client),
        )
    return clients, test_clients


def _append_acceptance_logs(
    stores: dict[str, SqlAlchemyServiceLogStore], now: datetime
) -> None:
    for index, (service_id, store) in enumerate(stores.items()):
        observed_at = (now - timedelta(minutes=index + 1)).isoformat().replace(
            "+00:00", "Z"
        )
        entry = build_service_log_entry(
            service_id=service_id,
            severity="ERROR" if index % 2 == 0 else "WARNING",
            logger_name=f"{service_id}.protected",
            message="Protected owner operation failed safely.",
            trace_id=TRACE_ID,
            request_id=f"w80-ca00x7-{index}",
            subject_ref={"type": "runtime.job", "id": f"job-{index}"},
            attributes={
                "event_code": f"{service_id.removeprefix('nex-').upper().replace('-', '_')}.RUNTIME.FAILED",
                "outcome": "FAILED",
                "tenant_ref": {"type": "oa.tenant", "id": TENANT_ID},
                "operation_id": "PLATFORM.OPERATIONS.PROTECTED_ACCEPTANCE",
                "authorization": "must-not-leak",
                "nested": {"raw_prompt": "must-not-leak"},
            },
            observed_at=observed_at,
            log_id=f"w80-ca00x7-{service_id}",
        )
        assert store.append(entry) == store.append(entry)
        store.append(
            build_service_log_entry(
                service_id=service_id,
                severity="CRITICAL",
                logger_name=f"{service_id}.protected",
                message="Another Tenant event must not be projected.",
                trace_id=TRACE_ID,
                request_id=f"w80-ca00x7-other-{index}",
                attributes={
                    "event_code": "AUTH.CROSS_TENANT.DENIED",
                    "outcome": "DENIED",
                    "tenant_ref": {"type": "oa.tenant", "id": OTHER_TENANT_ID},
                    "provider_endpoint": "http://private-provider.invalid",
                },
                observed_at=observed_at,
                log_id=f"w80-ca00x7-other-{service_id}",
            )
        )


@pytest.mark.skipif(
    not ENABLED or any(not os.getenv(env_name) for env_name, _, _ in DATABASES.values()),
    reason="Protected W80-CA00X.7 PostgreSQL acceptance is disabled",
)
def test_actual_eight_database_signed_log_aggregation_restart_and_zero_residue() -> None:
    schemas: dict[str, tuple[str, str]] = {}
    engines = []
    test_clients: list[TestClient] = []
    now = datetime.now(UTC).replace(microsecond=0)
    try:
        stores: dict[str, SqlAlchemyServiceLogStore] = {}
        for service_id, (env_name, expected_user, expected_database) in DATABASES.items():
            database_url = os.environ[env_name]
            target = make_url(database_url)
            assert (target.username, target.database) == (expected_user, expected_database)
            schema_name = f"w80_ca00x7_{service_id.replace('-', '_')}_{uuid.uuid4().hex}"
            postgres_url = psycopg_database_url(database_url)
            with psycopg.connect(postgres_url, autocommit=True) as connection:
                assert connection.execute(
                    "SELECT current_database(), current_user"
                ).fetchone() == (expected_database, expected_user)
                connection.execute(
                    sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema_name))
                )
            scoped_url = _scoped_url(database_url, schema_name)
            migration = run_service_migrations(
                service_id, database_url=scoped_url, profile="test"
            )
            assert migration.applied[-1] == load_migrations(service_id)[-1].version
            engine = create_engine(scoped_url, poolclass=NullPool, pool_pre_ping=True)
            engines.append(engine)
            stores[service_id] = SqlAlchemyServiceLogStore(
                sessionmaker(engine, expire_on_commit=False)
            )
            schemas[service_id] = (postgres_url, schema_name)

        _append_acceptance_logs(stores, now)
        clients, first_test_clients = _build_clients(stores)
        test_clients.extend(first_test_clients)
        aggregator = AgServiceLogApiAggregator(clients=clients, max_workers=8)
        correlated = aggregator.aggregate(
            plan=AgServiceLogQueryPlan(
                mode="CORRELATED",
                service_ids=tuple(DATABASES),
                selection_reason="protected_all_owner_trace",
            ),
            severity=None,
            logger_name=None,
            trace_id_filter=TRACE_ID,
            request_id_filter=None,
            job_id=None,
            subject_type=None,
            subject_id=None,
            q=None,
            observed_from=(now - timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
            observed_to=(now + timedelta(minutes=1)).isoformat().replace("+00:00", "Z"),
            cursor=None,
            limit=50,
            request_id="w80-ca00x7-aggregate",
            request_trace_id=TRACE_ID,
        )
        assert correlated["projection_status"] == "READY"
        assert set(correlated["source_statuses"]) == set(DATABASES)
        assert len(correlated["logs"]) == len(DATABASES) * 2
        assert "must-not-leak" not in str(correlated)
        assert "private-provider" not in str(correlated)

        projector = AgTenantSafeIssueProjector(aggregator)
        first_page = projector.project(
            TENANT_ID,
            window_hours=24,
            cursor=None,
            limit=3,
            request_id="w80-ca00x7-tenant-first",
            trace_id=TRACE_ID,
            checked_at=now,
        )
        assert first_page["projection_status"] == "READY"
        assert first_page["pagination"]["returned"] == 3
        assert first_page["pagination"]["next_cursor"]
        assert all(item["occurrence_band"] == "1-2" for item in first_page["issues"])
        serialized = str(first_page)
        assert OTHER_TENANT_ID not in serialized
        assert "must-not-leak" not in serialized
        assert "private-provider" not in serialized
        assert all(first_page["privacy"].values()) is False

        second_page = projector.project(
            TENANT_ID,
            window_hours=24,
            cursor=first_page["pagination"]["next_cursor"],
            limit=100,
            request_id="w80-ca00x7-tenant-second",
            trace_id=TRACE_ID,
            checked_at=now + timedelta(minutes=30),
        )
        assert second_page["pagination"]["returned"] == len(DATABASES) - 3
        assert {
            (item["service_id"], item["event_code"])
            for item in first_page["issues"] + second_page["issues"]
        } == {
            (
                service_id,
                f"{service_id.removeprefix('nex-').upper().replace('-', '_')}.RUNTIME.FAILED",
            )
            for service_id in DATABASES
        }
        with pytest.raises(AgTenantSafeOperationsError) as cursor_drift:
            projector.project(
                OTHER_TENANT_ID,
                window_hours=24,
                cursor=first_page["pagination"]["next_cursor"],
                limit=3,
                request_id="w80-ca00x7-cursor-drift",
                trace_id=TRACE_ID,
                checked_at=now,
            )
        assert cursor_drift.value.error_code == "ag.tenant_safe_cursor_invalid"

        for service_id, store in stores.items():
            dry_run = store.purge_retention_candidates(
                service_id=service_id,
                retention_cutoff=(now - timedelta(days=1)).isoformat().replace(
                    "+00:00", "Z"
                ),
                checked_at=now.isoformat().replace("+00:00", "Z"),
                dry_run=True,
                requested_by={
                    "actor_type": "service",
                    "actor_id": "nex-ag",
                    "service_id": "nex-ag",
                },
                idempotency_key=f"w80-ca00x7-retention-{service_id}",
                trace_id=TRACE_ID,
                request_id=f"w80-ca00x7-retention-{service_id}",
            )
            assert dry_run["execution_status"] == "SUCCEEDED"
            assert dry_run["deleted_count"] == 0

        for client in test_clients:
            client.close()
        test_clients.clear()
        for engine in engines:
            engine.dispose()
        engines.clear()

        restarted_stores: dict[str, SqlAlchemyServiceLogStore] = {}
        for service_id, (env_name, _, _) in DATABASES.items():
            engine = create_engine(
                _scoped_url(os.environ[env_name], schemas[service_id][1]),
                poolclass=NullPool,
                pool_pre_ping=True,
            )
            engines.append(engine)
            restarted_stores[service_id] = SqlAlchemyServiceLogStore(
                sessionmaker(engine, expire_on_commit=False)
            )
        restarted_clients, restarted_test_clients = _build_clients(restarted_stores)
        test_clients.extend(restarted_test_clients)
        restarted = AgServiceLogApiAggregator(
            clients=restarted_clients, max_workers=8
        ).aggregate(
            plan=AgServiceLogQueryPlan(
                mode="CORRELATED",
                service_ids=tuple(DATABASES),
                selection_reason="protected_restart_trace",
            ),
            severity=None,
            logger_name=None,
            trace_id_filter=TRACE_ID,
            request_id_filter=None,
            job_id=None,
            subject_type=None,
            subject_id=None,
            q=None,
            observed_from=(now - timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
            observed_to=(now + timedelta(minutes=1)).isoformat().replace("+00:00", "Z"),
            cursor=None,
            limit=50,
            request_id="w80-ca00x7-restart",
            request_trace_id=TRACE_ID,
        )
        assert restarted["projection_status"] == "READY"
        expected_log_ids = {
            f"w80-ca00x7-{service_id}" for service_id in DATABASES
        } | {
            f"w80-ca00x7-other-{service_id}" for service_id in DATABASES
        }
        restarted_log_ids = [entry["log_id"] for entry in restarted["logs"]]
        assert expected_log_ids.issubset(restarted_log_ids)
        assert all(restarted_log_ids.count(log_id) == 1 for log_id in expected_log_ids)
    finally:
        for client in test_clients:
            client.close()
        for engine in engines:
            engine.dispose()
        for postgres_url, schema_name in schemas.values():
            with psycopg.connect(postgres_url, autocommit=True) as connection:
                connection.execute(
                    sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                        sql.Identifier(schema_name)
                    )
                )
                assert connection.execute(
                    "SELECT to_regnamespace(%s)", (schema_name,)
                ).fetchone() == (None,)
