"""DB-free DR admission/manifest/orchestration guards, not installed evidence."""

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import installed_schema_recovery as recovery
import pytest
import run_mybee_w80_ca00za9r_installed_logical_dr as journey
from nex_runtime.demo_database import DemoDatabaseTarget, ResolvedDemoDatabaseTarget

SCHEMA = "w80_ca00za9h4_nex_hr_123456abcdef"
URL = (
    "postgresql://nex_hr_user:unit-only@localhost/nex_hr_test?options=-csearch_path%3D"
    + SCHEMA
    + "%2Cpublic"
)
INVENTORY = (
    (
        "nex-hr",
        "NEX_HR_DATABASE_URL",
        "NEX_HR_TEST_DATABASE_URL",
        "nex_hr_test",
        "nex_hr_user",
    ),
)


class Rows(list):
    def fetchone(self):
        return self[0] if self else None

    def fetchall(self):
        return self


class Connection:
    def __init__(self, database):
        self.database = database
        self.info = SimpleNamespace(server_version=160009)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def commit(self):
        pass

    def execute(self, query, params=()):
        statement = query if isinstance(query, str) else query.as_string()
        self.database.commands.append(statement)
        if "current_database()" in statement:
            return Rows([("nex_hr_test", "nex_hr_user", SCHEMA)])
        if "pg_get_userbyid" in statement:
            return Rows([("nex_hr_user",)])
        if "SELECT to_regnamespace" in statement:
            return Rows([(params[0] if params[0] in self.database.schemas else None,)])
        if "pg_extension e JOIN" in statement:
            return Rows([])
        if "SELECT extname,extversion" in statement:
            return Rows([("plpgsql", "1.0")])
        if "SELECT version FROM" in statement:
            return Rows([("0001",)])
        if "SELECT tablename" in statement:
            return Rows([("schema_migrations",), ("business_rows",)])
        if statement == "SELECT 1":
            return Rows([(1,)])
        if statement.startswith("ALTER SCHEMA"):
            assert SCHEMA in self.database.schemas
            self.database.schemas.remove(SCHEMA)
            self.database.schemas.add(SCHEMA + "_drq")
        if statement.startswith("DROP SCHEMA"):
            self.database.schemas.discard(SCHEMA + "_drq")
        if statement.startswith("CREATE SCHEMA"):
            assert SCHEMA not in self.database.schemas
            self.database.schemas.add(SCHEMA)
        return Rows([])


@pytest.fixture
def database(monkeypatch):
    state = SimpleNamespace(schemas={SCHEMA}, commands=[])
    monkeypatch.setattr(recovery.psycopg, "connect", lambda *a, **k: Connection(state))
    return state


@pytest.mark.parametrize(
    "failure",
    [None, "owner-set", "dev", "role", "public", "other-run", "missing-receipt"],
)
def test_namespace_identity_requires_current_installer_ownership(database, failure):
    urls, owned = {"nex-hr": URL}, {"nex-hr": SCHEMA}
    if failure == "owner-set":
        urls["foreign"] = URL
    if failure == "dev":
        urls["nex-hr"] = URL.replace("nex_hr_test", "nex_hr_dev")
    if failure == "role":
        urls["nex-hr"] = URL.replace("nex_hr_user", "wrong_user")
    if failure == "public":
        urls["nex-hr"] = URL.replace(SCHEMA, "public")
    if failure == "other-run":
        owned["nex-hr"] = SCHEMA.replace("123456", "abcdef")
    if failure == "missing-receipt":
        owned = {}
    if failure:
        with pytest.raises(RuntimeError):
            recovery.admit_targets(urls, INVENTORY, owned)
    else:
        target, schema = recovery.admit_targets(urls, INVENTORY, owned)[0]
        assert schema == SCHEMA and target.target.expected_database_name.endswith(
            "_test"
        )


def test_restore_plan_forces_scope_safe_alias_and_credentials(tmp_path):
    target = ResolvedDemoDatabaseTarget(
        DemoDatabaseTarget(
            *("nex-hr", "NEX_HR_DATABASE_URL", "nex_hr_test", "nex_hr_user")
        ),
        URL,
        "postgresql",
        "localhost",
        5432,
    )
    backup = SimpleNamespace(
        backup_id="unit",
        archive_path=tmp_path / "archive.dump",
        manifest_path=tmp_path / "archive.json",
    )
    plan = recovery.restore_plan(
        backup,
        target,
        SCHEMA,
        "installed-dr-nex-hr",
        tmp_path / "service",
        tmp_path / "pass",
    )
    assert f"--schema={SCHEMA}" in plan.restore_command
    assert (
        "--single-transaction" in plan.restore_command
        and "--exit-on-error" in plan.restore_command
    )
    assert not {"--clean", "--create", "--disable-triggers"}.intersection(
        plan.restore_command
    )
    assert "PGPASSWORD" not in plan.environment and "unit-only" not in " ".join(
        plan.restore_command
    )
    for schema, alias in (("public", "installed-dr-nex-hr"), (SCHEMA, "production")):
        with pytest.raises(RuntimeError):
            recovery.restore_plan(
                backup, target, schema, alias, tmp_path / "service", tmp_path / "pass"
            )


@pytest.mark.parametrize(
    "failure", [None, "dump", "quarantine", "restore", "fingerprint"]
)
def test_recovery_orchestration_never_overwrites_source_and_cleans_owned_quarantine(
    database, monkeypatch, tmp_path, failure
):
    root = tmp_path / "database/nex-hr/migrations"
    root.mkdir(parents=True)
    (root / "0001.sql").write_text("SELECT 1;")
    monkeypatch.setattr(recovery, "tool_major", lambda _: 16)
    calls = []
    original = {
        "tables": {"business_rows": {"count": 1, "hash": "unit-source"}},
        "definitions": {"strict": "unit-metadata"},
        "hash": "unit-frozen",
    }
    fingerprint_calls = 0

    def fingerprint(*args):
        nonlocal fingerprint_calls
        fingerprint_calls += 1
        return (
            {**original, "hash": "changed"}
            if failure == "fingerprint" and fingerprint_calls == 3
            else original
        )

    monkeypatch.setattr(recovery, "fingerprint", fingerprint)

    def command(args, **kwargs):
        calls.append(args)
        service = Path(kwargs["env"]["PGSERVICEFILE"]).read_text()
        assert "\nhost=" in service and "\noptions=" not in service
        assert "\nhost =" not in service
        if (
            "--format=custom" in args
            and "--list" not in args
            and "--schema=" + SCHEMA in args
        ):
            if args[0].endswith("pg_dump"):
                kwargs["stdout"].write(
                    b"unit archive bytes, not a PostgreSQL acceptance archive"
                )
                return SimpleNamespace(returncode=1 if failure == "dump" else 0)
            if failure == "restore":
                return SimpleNamespace(returncode=1)
            assert SCHEMA in database.schemas
        return SimpleNamespace(returncode=0, stdout="unit TOC")

    monkeypatch.setattr(recovery, "bounded_run", command)
    if failure == "quarantine":
        database.schemas.add(SCHEMA + "_drq")
    if failure:
        with pytest.raises(RuntimeError):
            recovery.recover_owned_schemas(
                {"nex-hr": URL},
                INVENTORY,
                tmp_path / "backups",
                database_root=tmp_path / "database",
                owned_namespaces={"nex-hr": SCHEMA},
                quiesced={"status": "ALL_STOPPED", "running_count": 0},
            )
        if failure == "quarantine":
            assert SCHEMA in database.schemas and SCHEMA + "_drq" in database.schemas
            assert not any(s.startswith("DROP SCHEMA") for s in database.commands)
        else:
            assert SCHEMA + "_drq" not in database.schemas
    else:
        report = recovery.recover_owned_schemas(
            {"nex-hr": URL},
            INVENTORY,
            tmp_path / "backups",
            database_root=tmp_path / "database",
            owned_namespaces={"nex-hr": SCHEMA},
            quiesced={"status": "ALL_STOPPED", "running_count": 0},
        )
        assert report["status"] == "PASS" and report["frozen"] == report["restored"]
        assert report["corrupt_archive_probe"]["rejected_before_restore"]
        assert database.schemas == {SCHEMA}
        assert (
            json.loads((tmp_path / "backups/bundle.json").read_text())["bundle_hash"]
            == report["bundle_hash"]
        )
        assert all(
            path.stat().st_mode & 0o077 == 0
            for path in (tmp_path / "backups").rglob("*")
            if path.is_file()
        )


def test_active_writers_or_bare_parent_pass_cannot_admit_recovery(monkeypatch):
    with pytest.raises(RuntimeError, match="WRITERS_NOT_QUIESCED"):
        recovery.recover_owned_schemas(
            {},
            (),
            Path("unused"),
            database_root=Path("unused"),
            owned_namespaces={},
            quiesced={},
        )
    monkeypatch.setattr(
        journey.history, "run_acceptance", lambda *a, **k: {"status": "PASS"}
    )
    assert (
        journey.run_acceptance({journey.EXECUTION_ENV: "1"}, execute=True)[
            "logical_dr_installed_acceptance"
        ]
        == "NOT_GRANTED"
    )
    for execute, env in (
        (False, {}),
        (True, {}),
        (False, {journey.EXECUTION_ENV: "1"}),
    ):
        assert not journey.run_acceptance(env, execute=execute)["executed"]


@pytest.mark.parametrize("running", [[], ["true"], ["false"]])
def test_stop_receipt_requires_exact_current_writer_inventory(monkeypatch, running):
    monkeypatch.setattr(journey, "compose", lambda *a: SimpleNamespace(stdout="id"))
    monkeypatch.setattr(
        journey.subprocess, "check_output", lambda *a, **k: "\n".join(running)
    )
    with pytest.raises(RuntimeError):
        journey.require_stopped({"runtime_env": {}})


def test_source_migration_probe_uses_scoped_rows_not_public_migration_table(database):
    target = recovery.admit_targets({"nex-hr": URL}, INVENTORY, {"nex-hr": SCHEMA})[0][
        0
    ]
    assert all(
        recovery._probe(
            target, SCHEMA, {"versions": ("0001",), "extensions": {"plpgsql": "1.0"}}
        ).values()
    )
    assert not recovery._probe(
        target, SCHEMA, {"versions": ("9999",), "extensions": {"plpgsql": "1.0"}}
    )["migration_head_current"]


def test_backup_and_restore_subprocesses_have_bounded_timeouts(monkeypatch):
    run = Mock(return_value=SimpleNamespace(returncode=0))
    monkeypatch.setattr(recovery.subprocess, "run", run)
    recovery.bounded_run(("unit",), check=False)
    assert (
        run.call_args.kwargs["timeout"] == 90 and run.call_args.kwargs["check"] is False
    )


def test_profile_contains_only_input_paths_not_recovered_authority():
    profile = journey.build_profile("unit-dr")
    assert profile["leave_start"] == profile["leave_end"]
    assert "/reports/private/" in profile["replay_commands_file"]
    assert "recovery" not in profile and "receipt" not in profile


@pytest.mark.parametrize("failure", [None, "source", "count", "digest"])
def test_installed_callback_assembly_requires_real_recovery_and_stable_business_rows(
    monkeypatch, tmp_path, failure
):
    before = {table: {"count": 2, "digest": "original"} for table in journey.TABLES}
    after = {
        journey.TABLES[0]: {"count": 3, "digest": "applied"},
        journey.TABLES[1]: {"count": 4, "digest": "compensated"},
    }
    if failure == "count":
        after[journey.TABLES[0]]["count"] = 4
    final = before if failure == "digest" else after
    snapshots = iter([before, before, after, final])
    monkeypatch.setattr(journey.history, "row_snapshot", lambda *a: next(snapshots))
    monkeypatch.setattr(
        journey.history, "close_snapshot", lambda *a: {"close": "immutable"}
    )
    monkeypatch.setattr(
        journey.cancellation, "original_snapshot", lambda *a: {"original": "immutable"}
    )
    monkeypatch.setattr(
        journey.cancellation, "signed_balances", lambda *a: {"signed": True}
    )
    commands = []
    monkeypatch.setattr(journey, "compose", lambda values, *args: commands.append(args))
    monkeypatch.setattr(
        journey,
        "require_stopped",
        lambda values: {"status": "ALL_STOPPED", "running_count": 0},
    )

    def heartbeats(urls, *, worker_inventory):
        assert worker_inventory is journey.history.installed.CURRENT_JOURNEY_WORKERS
        assert len(worker_inventory) == 4
        return {"current": "unit"}

    def wait_heartbeats(urls, *, previous, worker_inventory):
        assert previous == {"current": "unit"}
        assert worker_inventory is journey.history.installed.CURRENT_JOURNEY_WORKERS
        return {"renewed": True}

    monkeypatch.setattr(journey.history.installed, "_heartbeats", heartbeats)
    monkeypatch.setattr(
        journey.history.installed, "_wait_for_heartbeats", wait_heartbeats
    )
    monkeypatch.setattr(
        journey.history.installed, "_wait_for_service_readiness", lambda *a: {}
    )
    monkeypatch.setattr(journey.history.trust, "wait_for_hr_readiness", lambda *a: None)
    monkeypatch.setattr(
        journey,
        "browser",
        lambda *a: {
            "status": "PASS",
            "originals": [{"document_id": "unit-original"}],
            "cancellation": {
                "document_id": "unit-cancel",
                "status": {"event_id": "unit-event"},
            },
        },
    )

    def recover(*a, **kwargs):
        assert kwargs["owned_namespaces"] == {"unit": "owned"}
        assert kwargs["quiesced"]["running_count"] == 0
        if failure == "source":
            raise RuntimeError("HR_HISTORY_DR_SOURCE_CHANGED_DURING_DUMP")
        return {"status": "PASS", "owner_count": 9}

    monkeypatch.setattr(journey, "recover_owned_schemas", recover)

    def parent(env, **kwargs):
        assert (
            kwargs["image_report"] == "pinned-image"
            and kwargs["ae_image_report"] == "pinned-ae"
        )
        config = {
            "tenant_id": "unit",
            "replay_commands_file": str(
                journey.ROOT / "reports/private/unit/replay.jsonl"
            ),
        }
        inputs = {
            "values": {
                "runtime_env": {},
                "runtime_dir": tmp_path,
                "urls": {"nex-hr": "unused"},
                "owned_database_namespaces": {"unit": "owned"},
            },
            "config": config,
            "passwords": {"admin": "unit", "hr": "unit"},
            "profile": tmp_path / "profile",
            "environ": {},
        }
        try:
            kwargs["after_setup_hook"](**inputs)
            kwargs["after_restart_hook"](**inputs)
        except RuntimeError as error:
            return {"status": "FAIL", "failure_code": str(error)}
        return {
            "status": "PASS",
            "actual_openbao": True,
            "actual_compose": True,
            "actual_postgres": True,
            "cleanup": {"zero_residue": True},
        }

    monkeypatch.setattr(journey.history, "run_acceptance", parent)
    result = journey.run_acceptance(
        {journey.EXECUTION_ENV: "1"},
        execute=True,
        image_report="pinned-image",
        ae_image_report="pinned-ae",
    )
    assert result["status"] == ("FAIL" if failure else "PASS")
    assert result["logical_dr_installed_acceptance"] == (
        "NOT_GRANTED" if failure else "GRANTED"
    )
    assert result["parent_a9_installed_acceptance"] == "NOT_GRANTED"
    if failure is None:
        assert commands.count(("restart", *journey.WRITERS)) == 1
        assert not any("--force-recreate" in command for command in commands)


def test_stop_receipt_measures_all_current_containers_without_recreate(monkeypatch):
    monkeypatch.setattr(
        journey,
        "compose",
        lambda *a: SimpleNamespace(
            stdout=" ".join(f"unit-{i}" for i in range(len(journey.WRITERS)))
        ),
    )
    monkeypatch.setattr(
        journey.subprocess,
        "check_output",
        lambda *a, **k: "\n".join("false" for _ in journey.WRITERS),
    )
    assert journey.require_stopped({"runtime_env": {}})["service_count"] == len(
        journey.WRITERS
    )
    monkeypatch.setattr(
        journey.subprocess,
        "check_output",
        lambda *a, **k: "\n".join("true" for _ in journey.WRITERS),
    )
    with pytest.raises(RuntimeError, match="WRITER_STILL_RUNNING"):
        journey.require_stopped({"runtime_env": {}})


def test_expression_binding_is_native_typed_projection_without_analyze():
    class Explain:
        def execute(self, query):
            statement = query.as_string()
            assert "EXPLAIN (VERBOSE, FORMAT JSON, COSTS FALSE)" in statement
            assert (
                "ANALYZE" not in statement and 'FROM ONLY "owned"."rows"' in statement
            )
            return Rows([([{"Plan": {"Output": ["typed server expression"]}}],)])

    assert recovery.bound_expression(
        Explain(), "owned", "rows", "state IS NOT NULL"
    ) == ["typed server expression"]
    assert recovery.bound_expression(Explain(), "owned", "rows", None) is None
    missing = SimpleNamespace(execute=lambda _: Rows([([{"Plan": {}}],)]))
    with pytest.raises(RuntimeError, match="EXPRESSION_BINDING_UNAVAILABLE"):
        recovery.bound_expression(missing, "owned", "rows", "state IS NOT NULL")
    subplan = SimpleNamespace(
        execute=lambda _: Rows(
            [([{"Plan": {"Output": ["$0"], "Plans": [{"Output": ["secret"]}]}}],)]
        )
    )
    with pytest.raises(RuntimeError, match="EXPRESSION_SUBPLAN_REFUSED"):
        recovery.bound_expression(subplan, "owned", "rows", "(SELECT true)")


def test_canonical_metadata_preserves_validation_unique_keys_and_typed_expression():
    def metadata(*, validated=True, unique=True, expression="original"):
        class Catalog:
            def execute(self, query, params=()):
                if isinstance(query, str) and "FROM pg_constraint k" in query:
                    return Rows(
                        [
                            (
                                "rows",
                                "positive",
                                "c",
                                validated,
                                False,
                                False,
                                True,
                                0,
                                False,
                                "raw CHECK",
                                expression,
                            )
                        ]
                    )
                if isinstance(query, str) and "FROM pg_index i" in query:
                    return Rows(
                        [
                            (
                                "rows",
                                "only_one",
                                "btree",
                                unique,
                                False,
                                False,
                                True,
                                True,
                                True,
                                True,
                                False,
                                False,
                                False,
                                1,
                                1,
                                None,
                                None,
                                ["state"],
                                None,
                                expression,
                            )
                        ]
                    )
                return Rows([([{"Plan": {"Output": [expression]}}],)])

        return recovery.canonical_checks_and_indexes(Catalog(), "owned")

    baseline = metadata()
    assert baseline["constraints"] != metadata(validated=False)["constraints"]
    assert baseline["indexes"] != metadata(unique=False)["indexes"]
    assert baseline != metadata(expression="changed enum/operator")
    with pytest.raises(RuntimeError, match="CHECK_EXPRESSION_MISSING"):
        metadata(expression=None)
    left = {
        "tables": {"rows": "exact"},
        "definitions": baseline,
        "hash": "exact",
        "raw_definition_hashes": {"constraints": "source formatting"},
    }
    right = {**left, "raw_definition_hashes": {"constraints": "restore formatting"}}
    assert recovery.equivalent_fingerprint(left, right)
    assert not recovery.equivalent_fingerprint(
        left, {**right, "definitions": metadata(validated=False)}
    )
