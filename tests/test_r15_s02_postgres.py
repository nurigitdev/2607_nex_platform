"""Owned loopback PostgreSQL rehearsal, never production acceptance evidence."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import secrets
import subprocess
import threading
import time
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text as sql

from test_r15_s02_rollout import Harness, LimitedPrimaryError, ROOT, request

IMAGE = "postgres:16.9-bookworm@sha256:253815cf7579ffa05e1673d92e78d37273e61be0e4414e9a1449337d7925be94"


def docker(*args):
    return subprocess.check_output(["docker", *args], stderr=subprocess.PIPE).decode().strip()


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    if os.environ.get("NEX_R15_S02_REHEARSAL") != "1":
        pytest.skip("explicitly owned R15-S02 PostgreSQL rehearsal is disabled")
    import psycopg
    from psycopg import sql as pgsql
    from sqlalchemy.engine import URL

    output = tmp_path_factory.mktemp("limited-primary-private")
    owner = uuid4().hex
    name = "nsl-r15-s02-" + owner[:12]
    password = secrets.token_hex(32)
    secret = output / "password"
    secret.write_text(password)
    secret.chmod(0o600)
    identifier = None
    try:
        identifier = docker("run", "-d", "--name", name, "--label", "nsl.slice=R15-S02", "--label", "nsl.owner=" + owner, "--publish", "127.0.0.1::5432", "--tmpfs", "/var/lib/postgresql/data:rw,size=512m", "--mount", "type=bind,source=" + str(secret.resolve()) + ",target=/run/pg-password,readonly", "--env", "POSTGRES_PASSWORD_FILE=/run/pg-password", IMAGE)
        inspected = json.loads(docker("inspect", name))[0]
        port = int(inspected["NetworkSettings"]["Ports"]["5432/tcp"][0]["HostPort"])
        deadline = time.monotonic() + 45
        while True:
            try:
                connection = psycopg.connect(host="127.0.0.1", port=port, dbname="postgres", user="postgres", password=password, autocommit=True, connect_timeout=1)
                break
            except psycopg.OperationalError:
                if time.monotonic() > deadline:
                    pytest.fail("owned PostgreSQL startup deadline")
                time.sleep(.2)
        role_password = secrets.token_hex(32)
        with connection:
            connection.execute(pgsql.SQL("CREATE ROLE nex_r15_s02_owner LOGIN PASSWORD {}").format(pgsql.Literal(role_password)))
            connection.execute("CREATE DATABASE nex_r15_s02_rehearsal OWNER nex_r15_s02_owner")
        url = URL.create("postgresql+psycopg", username="nex_r15_s02_owner", password=role_password, host="127.0.0.1", port=port, database="nex_r15_s02_rehearsal")
        yield url
    finally:
        if identifier is not None:
            inspected = json.loads(docker("inspect", name))[0]
            assert inspected["Id"] == identifier and inspected["Config"]["Labels"]["nsl.owner"] == owner
            assert inspected["Config"]["Labels"]["nsl.slice"] == "R15-S02"
            docker("rm", "-f", identifier)
            assert subprocess.run(["docker", "inspect", identifier], capture_output=True).returncode != 0
        secret.unlink(missing_ok=True)
        proof = ROOT / "reports/r15-s02/postgres-cleanup.json"
        proof.parent.mkdir(parents=True, exist_ok=True)
        proof.write_text(json.dumps(dict(status="PASS", realm="rehearsal", loopback_only=True, image=IMAGE, container_removed=True, volume_created=False, secret_removed=not secret.exists())) + "\n")


@pytest.fixture
def pg(server):
    schema = "r15_s02_" + uuid4().hex
    admin = create_engine(server)
    with admin.begin() as c:
        c.exec_driver_sql("CREATE SCHEMA " + schema)
    engine = create_engine(server, connect_args={"options": "-csearch_path=" + schema})
    with engine.begin() as c:
        assert c.execute(sql("SELECT current_database(),current_user,current_schema()")).one() == ("nex_r15_s02_rehearsal", "nex_r15_s02_owner", schema)
        for migration in sorted((ROOT / "database/nex-ae-api/limited-primary-migrations").glob("*.sql")):
            c.exec_driver_sql(migration.read_text())
    harness = Harness(engine)
    yield harness
    engine.dispose()
    with admin.begin() as c:
        c.exec_driver_sql("DROP SCHEMA " + schema + " CASCADE")
    admin.dispose()


def concurrently(h, *requests):
    barrier = threading.Barrier(len(requests))
    original = h.ledger.authorize

    def authorize(value):
        original(value)
        barrier.wait(timeout=10)

    h.ledger.authorize = authorize

    def run(r):
        try:
            return h.assign(r)
        except LimitedPrimaryError as exc:
            return exc.path
    with ThreadPoolExecutor(max_workers=len(requests)) as pool:
        result = list(pool.map(run, requests))
    h.ledger.authorize = original
    return result


def test_duplicate_assignment_race_has_one_owner(pg):
    pg.activate()
    r = request(pg.d)
    result = concurrently(pg, r, r)
    assert result[0] == result[1]
    assert result[0]["backend"] == "RUST"
    assert pg.count("ae_nsl_limited_owner") == 1
    assert pg.count("ae_nsl_limited_event") == 3


def test_different_execution_race_cannot_take_over(pg):
    pg.activate()
    r = request(pg.d)
    result = concurrently(pg, r, dict(r, execution_id=str(uuid4())))
    assert sum(isinstance(v, dict) for v in result) == 1
    assert "$.assignment.conflict" in result
    assert pg.count("ae_nsl_limited_owner") == 1


def test_concurrent_budget_has_zero_python_fallback(pg):
    pg.activate()
    result = concurrently(pg, request(pg.d), request(pg.d), request(pg.d))
    assert sum(isinstance(v, dict) and v["backend"] == "RUST" for v in result) == 1
    assert result.count("$.assignment.budget") == 2
    assert pg.count("ae_nsl_limited_owner") == 1


def test_restart_after_rollback_preserves_waiting_owner(pg):
    pg.activate()
    r = request(pg.d)
    owner = pg.assign(r)
    owner.update(pg.transition(r, owner, "RUNNING"))
    owner.update(pg.transition(r, owner, "WAITING"))
    pg.ledger.set_state(pg.d["rollout_id"], expected_revision=2, active=False)
    pg.engine.dispose()
    pg.ledger = pg.reopen()
    assert pg.assign(r) == owner
    assert pg.assign()["backend"] == "PYTHON"
    owner.update(pg.transition(r, owner, "RUNNING"))
    owner.update(pg.transition(r, owner, "RECONCILIATION_REQUIRED"))
    with pytest.raises(LimitedPrimaryError, match="lifecycle"):
        pg.ledger.authorize_native(pg.d["rollout_id"], r, owner["owner_hash"])


def test_failed_event_write_rolls_back_owner_counter_and_switch(pg):
    pg.activate()
    original = pg.ledger._event

    def fail(*args):
        raise RuntimeError("private dependency detail")

    pg.ledger._event = fail
    with pytest.raises(LimitedPrimaryError, match="storage"):
        pg.assign()
    assert pg.count("ae_nsl_limited_owner") == 0
    with pytest.raises(LimitedPrimaryError, match="storage"):
        pg.ledger.set_state(pg.d["rollout_id"], expected_revision=2, active=False)
    pg.ledger._event = original
    assert pg.assign()["backend"] == "RUST"
    with pg.engine.connect() as c:
        row = c.execute(sql("SELECT state,admitted_jobs,revision FROM ae_nsl_limited_rollout")).one()
        assert row == ("ACTIVE", 1, 2)


def test_two_rollouts_cannot_own_same_business_operation(pg):
    pg.activate()
    other = dict(pg.d, rollout_id=str(uuid4()))
    pg.ledger.publish(other)
    pg.ledger.set_state(other["rollout_id"], expected_revision=1, active=True)
    r = request(pg.d)
    pg.assign(r)
    with pytest.raises(LimitedPrimaryError, match="owner"):
        pg.ledger.assign(other["rollout_id"], r)
    assert pg.count("ae_nsl_limited_owner") == 1
