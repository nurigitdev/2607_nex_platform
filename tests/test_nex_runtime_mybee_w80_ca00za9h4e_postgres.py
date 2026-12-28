"""SELECT-only actual PostgreSQL pool checks; no business/table mutation."""

import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import psycopg
import pytest
from nex_runtime import (
    DatabasePoolSettings,
    build_engine,
    build_session_factory,
    psycopg_database_url,
    redact_database_url,
    service_database_env_prefix,
)
from nex_runtime.postgres_targets import (
    CURRENT_POSTGRES_TEST_TARGETS,
    resolve_postgres_test_targets,
)
from sqlalchemy.exc import DBAPIError

pytestmark = pytest.mark.skipif(
    os.getenv("NEX_MYBEE_W80_CA00ZA9H4E_POSTGRES") != "1",
    reason="Explicit SELECT-only PostgreSQL snapshot gate is disabled",
)


class PrivateDatabaseUrl(str):
    def __new__(cls, value, service_id):
        instance = super().__new__(cls, value)
        instance.service_id = service_id
        return instance

    def __repr__(self):
        return repr(redact_database_url(self))


@pytest.fixture(params=tuple(item.service_id for item in CURRENT_POSTGRES_TEST_TARGETS))
def database_url(request, record_property):
    target = resolve_postgres_test_targets(os.environ, service_ids=(request.param,))[0]
    with psycopg.connect(psycopg_database_url(target.database_url)) as connection:
        connection.read_only = True
        identity = connection.execute("SELECT current_database(),current_user").fetchone()
        assert identity == (
            target.target.expected_database_name,
            target.target.expected_role_name,
        )
    record_property("database_identity", str(identity))
    record_property("business_mutation", "NONE_SELECT_ONLY")
    return PrivateDatabaseUrl(target.database_url, target.target.service_id)


def engine_for(url, *, timeout=12000, size=4):
    return build_engine(
        url,
        pool_settings=DatabasePoolSettings(
            service_id=url.service_id,
            env_prefix=service_database_env_prefix(url.service_id),
            workload="api",
            pool_size=size,
            max_overflow=0,
            statement_timeout_ms=timeout,
        ),
    )


def test_fresh_and_pooled_parallel_snapshots_preserve_all_guards(database_url):
    engine = engine_for(database_url)
    sessions = build_session_factory(engine)
    barrier = Barrier(4)

    def read(_index):
        barrier.wait(timeout=10)
        with sessions() as session:
            connection = session.connection(
                execution_options={
                    "isolation_level": "REPEATABLE READ",
                    "postgresql_readonly": True,
                }
            )
            barrier.wait(timeout=10)
            values = connection.exec_driver_sql(
                "SELECT current_setting('transaction_read_only'),"
                "current_setting('transaction_isolation'),"
                "current_setting('statement_timeout')"
            ).one()
            assert tuple(values) == ("on", "repeatable read", "12s")
        return tuple(values)

    try:
        with ThreadPoolExecutor(max_workers=4) as executor:
            assert len(list(executor.map(read, range(8)))) == 8
        engine.dispose()
        with sessions() as session:
            connection = session.connection(
                execution_options={
                    "isolation_level": "REPEATABLE READ",
                    "postgresql_readonly": True,
                }
            )
            assert connection.exec_driver_sql("SELECT 1").scalar_one() == 1
    finally:
        engine.dispose()


def test_timeout_survives_normal_rollback_and_pool_reuse(database_url):
    engine = engine_for(database_url, size=1)
    try:
        with engine.connect() as connection:
            assert connection.exec_driver_sql("SELECT 1").scalar_one() == 1
        with engine.connect() as connection:
            assert connection.exec_driver_sql(
                "SELECT current_setting('statement_timeout')"
            ).scalar_one() == "12s"
            assert connection.exec_driver_sql(
                "SELECT current_setting('transaction_read_only')"
            ).scalar_one() == "off"
    finally:
        engine.dispose()


def test_statement_timeout_still_cancels_and_connection_recovers(database_url):
    engine = engine_for(database_url, timeout=50, size=1)
    try:
        with engine.connect() as connection:
            with pytest.raises(DBAPIError) as error:
                connection.exec_driver_sql("SELECT pg_sleep(0.2)")
            assert error.value.orig.sqlstate == "57014"
        with engine.connect() as connection:
            assert connection.exec_driver_sql("SELECT 1").scalar_one() == 1
            assert connection.exec_driver_sql(
                "SELECT current_setting('statement_timeout')"
            ).scalar_one() == "50ms"
    finally:
        engine.dispose()
