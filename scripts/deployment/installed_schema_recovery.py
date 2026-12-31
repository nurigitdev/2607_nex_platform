"""Operator-only cold recovery of run-owned PostgreSQL namespaces."""

import configparser
import json
import os
import re
import shutil
import subprocess
from contextlib import ExitStack
from dataclasses import replace
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import psycopg
from nex_runtime import psycopg_database_url
from nex_runtime.demo_database import (
    DemoDatabaseTarget,
    ResolvedDemoDatabaseTarget,
    _source_migration_inventory,
    _write_backup_credentials,
)
from nex_runtime.postgres_backup import (
    PostgresBackupError,
    backup_result_public_projection,
    build_libpq_file_environment,
    build_service_logical_backup_plan,
    execute_logical_backup,
)
from nex_runtime.postgres_restore import (
    IsolatedRestorePlan,
    PostgresRestoreError,
    execute_isolated_restore,
    restore_result_public_projection,
    validate_logical_archive,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from psycopg import sql
from sqlalchemy.engine import make_url


def require(condition, code):
    if not condition:
        raise RuntimeError("HR_HISTORY_DR_" + code)


def admit_targets(urls, inventory, owned_namespaces):
    require(set(urls) == {row[0] for row in inventory}, "OWNER_SET_DIFFERS")
    require(set(owned_namespaces) == set(urls), "OWNED_NAMESPACE_RECEIPT_MISSING")
    targets, suffixes = [], set()
    for owner, _, _, database, role in inventory:
        parsed = make_url(urls[owner])
        prefix = "w80_ca00za9h4_" + owner.replace("-", "_") + "_"
        pattern = rf"-csearch_path=({re.escape(prefix)}([a-f0-9]{{12}})),public"
        match = re.fullmatch(pattern, str(parsed.query.get("options", "")))
        require(
            parsed.database == database
            and parsed.username == role
            and match is not None,
            "SOURCE_IDENTITY_REFUSED",
        )
        schema = match[1]
        require(schema == owned_namespaces[owner], "NOT_THIS_RUN_NAMESPACE")
        require(len(schema + "_drq") <= 63, "NAMESPACE_TOO_LONG")
        suffixes.add(match[2])
        with psycopg.connect(psycopg_database_url(urls[owner])) as connection:
            connection.read_only = True
            require(
                connection.execute(
                    "SELECT current_database(),current_user,current_schema()"
                ).fetchone()
                == (database, role, schema),
                "ACTUAL_IDENTITY_DIFFERS",
            )
            actual_owner = connection.execute(
                "SELECT pg_get_userbyid(nspowner) FROM pg_namespace WHERE nspname=%s",
                (schema,),
            ).fetchone()
            require(actual_owner == (role,), "NAMESPACE_OWNER_DIFFERS")
        targets.append(
            (
                ResolvedDemoDatabaseTarget(
                    target=DemoDatabaseTarget(
                        owner, inventory_by_owner(inventory, owner)[1], database, role
                    ),
                    database_url=urls[owner],
                    drivername=parsed.drivername,
                    host=str(parsed.host),
                    port=parsed.port or 5432,
                ),
                schema,
            )
        )
    require(len(suffixes) == 1, "MIXED_RUN_NAMESPACES")
    return targets


def inventory_by_owner(inventory, owner):
    return next(row for row in inventory if row[0] == owner)


def connect(target):
    return psycopg.connect(psycopg_database_url(target.database_url))


def bound_expression(connection, schema, table, expression):
    if expression is None:
        return None
    # Native parse/analyze at current column types; never execute the query.
    plan = connection.execute(
        sql.SQL(
            "EXPLAIN (VERBOSE, FORMAT JSON, COSTS FALSE) SELECT {} "
            "FROM ONLY {}.{} AS dr_source"
        ).format(sql.SQL(expression), sql.Identifier(schema), sql.Identifier(table))
    ).fetchone()[0]
    root = plan[0]["Plan"]
    require(not root.get("Plans"), "EXPRESSION_SUBPLAN_REFUSED")
    output = root.get("Output")
    require(isinstance(output, list) and bool(output), "EXPRESSION_BINDING_UNAVAILABLE")
    return output


def canonical_checks_and_indexes(connection, schema):
    checks = []
    for (
        table,
        name,
        kind,
        validated,
        deferrable,
        deferred,
        local,
        inherited,
        no_inherit,
        definition,
        expression,
    ) in connection.execute(
        "SELECT c.relname,k.conname,k.contype,k.convalidated,k.condeferrable,k.condeferred,"
        "k.conislocal,k.coninhcount,k.connoinherit,pg_get_constraintdef(k.oid),"
        "pg_get_expr(k.conbin,k.conrelid) FROM pg_constraint k "
        "JOIN pg_class c ON c.oid=k.conrelid JOIN pg_namespace n ON n.oid=c.relnamespace "
        "WHERE n.nspname=%s ORDER BY c.relname,k.conname",
        (schema,),
    ):
        require(kind != "c" or expression is not None, "CHECK_EXPRESSION_MISSING")
        checks.append(
            [
                table,
                name,
                kind,
                validated,
                deferrable,
                deferred,
                local,
                inherited,
                no_inherit,
                bound_expression(connection, schema, table, expression)
                if kind == "c"
                else definition,
            ]
        )
    indexes = []
    for row in connection.execute(
        "SELECT t.relname,x.relname,a.amname,i.indisunique,i.indisprimary,i.indisexclusion,"
        "i.indisvalid,i.indisready,i.indislive,i.indimmediate,i.indisclustered,i.indisreplident,"
        "i.indnullsnotdistinct,i.indnkeyatts,i.indnatts,x.reloptions,s.spcname,"
        "ARRAY(SELECT pg_get_indexdef(i.indexrelid,v,FALSE) FROM generate_series(1,i.indnatts) v),"
        "pg_get_expr(i.indexprs,i.indrelid),pg_get_expr(i.indpred,i.indrelid) "
        "FROM pg_index i JOIN pg_class t ON t.oid=i.indrelid "
        "JOIN pg_class x ON x.oid=i.indexrelid JOIN pg_am a ON a.oid=x.relam "
        "JOIN pg_namespace n ON n.oid=t.relnamespace LEFT JOIN pg_tablespace s ON s.oid=x.reltablespace "
        "WHERE n.nspname=%s ORDER BY t.relname,x.relname",
        (schema,),
    ):
        *properties, expression, predicate = row
        indexes.append(
            [
                *properties,
                bound_expression(connection, schema, row[0], expression),
                bound_expression(connection, schema, row[0], predicate),
            ]
        )
    return {
        "constraints": semantic_sha256_hash_ref(checks),
        "indexes": semantic_sha256_hash_ref(indexes),
    }


def equivalent_fingerprint(left, right):
    return all(left[key] == right[key] for key in ("tables", "definitions", "hash"))


def fingerprint(connection, schema):
    tables = [
        r[0]
        for r in connection.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname=%s ORDER BY tablename",
            (schema,),
        )
    ]
    rows = {}
    for table in tables:
        values = [
            r[0]
            for r in connection.execute(
                sql.SQL(
                    "SELECT to_jsonb(t) FROM {}.{} t ORDER BY to_jsonb(t)::text"
                ).format(sql.Identifier(schema), sql.Identifier(table))
            )
        ]
        rows[table] = {"count": len(values), "hash": semantic_sha256_hash_ref(values)}
    definitions = {}
    for name, statement in {
        "indexes": "SELECT tablename,indexname,indexdef FROM pg_indexes WHERE schemaname=%s ORDER BY tablename,indexname",
        "triggers": "SELECT c.relname,t.tgname,pg_get_triggerdef(t.oid),t.tgenabled FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname=%s AND NOT t.tgisinternal ORDER BY c.relname,t.tgname",
        "functions": "SELECT p.proname,pg_get_function_identity_arguments(p.oid),pg_get_functiondef(p.oid) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname=%s AND p.prokind IN ('f','p') ORDER BY p.proname,pg_get_function_identity_arguments(p.oid)",
        "sequences": "SELECT sequencename,start_value,min_value,max_value,increment_by,cycle,last_value FROM pg_sequences WHERE schemaname=%s ORDER BY sequencename",
        "constraints": "SELECT c.relname,k.conname,pg_get_constraintdef(k.oid) FROM pg_constraint k JOIN pg_class c ON c.oid=k.conrelid JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname=%s ORDER BY c.relname,k.conname",
        "columns": "SELECT table_name,column_name,data_type,udt_schema,udt_name,is_nullable,column_default,is_identity,character_maximum_length,character_octet_length,numeric_precision,numeric_precision_radix,numeric_scale,datetime_precision,collation_schema,collation_name,domain_schema,domain_name,identity_generation,identity_start,identity_increment,identity_maximum,identity_minimum,identity_cycle,is_generated,generation_expression FROM information_schema.columns WHERE table_schema=%s ORDER BY table_name,ordinal_position",
    }.items():
        definitions[name] = semantic_sha256_hash_ref(
            list(connection.execute(statement, (schema,)))
        )
    raw_definitions = dict(definitions)
    definitions.update(canonical_checks_and_indexes(connection, schema))
    return {
        "tables": rows,
        "definitions": definitions,
        "raw_definition_hashes": raw_definitions,
        "expression_profile": "POSTGRES16_TYPED_EXPLAIN_OUTPUT_NO_ANALYZE_V1",
        "hash": semantic_sha256_hash_ref({"tables": rows, "definitions": definitions}),
    }


def tool_major(binary):
    result = subprocess.run(
        (str(binary), "--version"),
        capture_output=True,
        text=True,
        check=True,
        timeout=10,
    )
    found = re.search(r"PostgreSQL\) (\d+)", result.stdout)
    require(found is not None, "TOOL_VERSION_INVALID")
    return int(found[1])


def restore_plan(backup, target, schema, service, service_file, passfile):
    require(
        re.fullmatch(r"w80_ca00za9h4_[a-z0-9_]+_[a-f0-9]{12}", schema) is not None,
        "RESTORE_NAMESPACE_REFUSED",
    )
    require(
        service == "installed-dr-" + target.target.service_id, "SERVICE_ALIAS_REFUSED"
    )
    common = (
        "/usr/bin/pg_restore",
        "--format=custom",
        "--no-owner",
        "--no-privileges",
        "--exit-on-error",
    )
    return IsolatedRestorePlan(
        service_id=target.target.service_id,
        backup_id=backup.backup_id,
        archive_path=backup.archive_path,
        manifest_path=backup.manifest_path,
        inspect_command=("/usr/bin/pg_restore", "--list", str(backup.archive_path)),
        restore_command=(
            *common,
            "--single-transaction",
            f"--schema={schema}",
            f"--dbname=service={service}-recovery",
            str(backup.archive_path),
        ),
        environment=build_libpq_file_environment(
            os.environ, service_file=service_file, passfile=passfile
        ),
        target_class="isolated_recovery",
        recovery_service=service + "-recovery",
    )


def _probe(target, schema, inspection):
    with connect(target) as connection:
        connection.read_only = True
        versions = {
            r[0]
            for r in connection.execute(
                sql.SQL("SELECT version FROM {}.schema_migrations").format(
                    sql.Identifier(schema)
                )
            )
        }
        actual = connection.execute(
            "SELECT current_database(),current_user,current_schema()"
        ).fetchone()
        extensions = dict(
            connection.execute("SELECT extname,extversion FROM pg_extension")
        )
        return {
            "database_identity": actual
            == (
                target.target.expected_database_name,
                target.target.expected_role_name,
                schema,
            ),
            "migration_head_current": versions == set(inspection["versions"]),
            "select_one": connection.execute("SELECT 1").fetchone() == (1,),
            "required_extensions": extensions == inspection["extensions"],
        }


def bounded_run(*args, diagnostic_root=None, **kwargs):
    completed = subprocess.run(
        *args, check=kwargs.pop("check", False), timeout=90, **kwargs
    )
    if completed.returncode and diagnostic_root is not None:
        error = completed.stderr or b""
        if isinstance(error, str):
            error = error.encode()
        path = diagnostic_root / ("operator-command-failure-" + uuid4().hex + ".log")
        with path.open("xb") as output:
            output.write(error)
        path.chmod(0o600)
    return completed


def reject_corrupt_copy(plan):
    with TemporaryDirectory(prefix="dr-corrupt-probe-") as temporary:
        archive = Path(temporary) / plan.archive_path.name
        manifest = Path(temporary) / plan.manifest_path.name
        shutil.copyfile(plan.archive_path, archive)
        shutil.copyfile(plan.manifest_path, manifest)
        archive.chmod(0o600)
        manifest.chmod(0o600)
        archive.write_bytes(archive.read_bytes() + b"corrupt-probe")
        try:
            validate_logical_archive(
                replace(plan, archive_path=archive, manifest_path=manifest)
            )
        except PostgresRestoreError as error:
            require(
                str(error) == "backup_archive_size_mismatch",
                "CORRUPT_COPY_WRONG_REFUSAL",
            )
            return {
                "rejected_before_restore": True,
                "code": str(error),
                "original_archive_unchanged": True,
            }
        raise RuntimeError("HR_HISTORY_DR_CORRUPT_COPY_ACCEPTED")


def recover_owned_schemas(
    urls, inventory, backup_root, *, database_root, owned_namespaces, quiesced
):
    require(
        quiesced.get("status") == "ALL_STOPPED" and quiesced.get("running_count") == 0,
        "WRITERS_NOT_QUIESCED",
    )
    targets = admit_targets(urls, inventory, owned_namespaces)
    inspections = {}
    for target, schema in targets:
        owner = target.target.service_id
        versions, inventory_hash = _source_migration_inventory(
            owner, database_root=database_root
        )
        with connect(target) as connection:
            connection.read_only = True
            applied = {
                r[0]
                for r in connection.execute(
                    sql.SQL("SELECT version FROM {}.schema_migrations").format(
                        sql.Identifier(schema)
                    )
                )
            }
            require(applied == set(versions), "MIGRATION_INVENTORY_DIFFERS")
            require(
                not connection.execute(
                    "SELECT 1 FROM pg_extension e JOIN pg_namespace n ON n.oid=e.extnamespace WHERE n.nspname=%s",
                    (schema,),
                ).fetchall(),
                "OWNED_EXTENSION_REQUIRES_CLUSTER_RECOVERY",
            )
            inspections[owner] = {
                "versions": versions,
                "inventory_hash": inventory_hash,
                "extensions": dict(
                    connection.execute("SELECT extname,extversion FROM pg_extension")
                ),
            }
    require(
        tool_major(Path("/usr/bin/pg_dump"))
        == tool_major(Path("/usr/bin/pg_restore"))
        == 16,
        "TOOL_MAJOR_DIFFERS",
    )
    backup_root.mkdir(mode=0o700)
    backup_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:12]
    frozen, restored, plans, backup_proofs, recovery_proofs = {}, {}, {}, {}, {}
    quarantined = []
    try:
        with TemporaryDirectory(prefix="dr-libpq-") as temporary, ExitStack() as locks:
            service_file, passfile = (
                Path(temporary) / "service.conf",
                Path(temporary) / "pgpass",
            )
            names = _write_backup_credentials(
                tuple(t for t, _ in targets),
                service_file=service_file,
                passfile=passfile,
                service_name_prefix="installed-dr",
                error_prefix="installed_dr",
            )
            parser = configparser.ConfigParser(interpolation=None)
            parser.read(service_file)
            for name in names.values():
                parser[name + "-recovery"] = dict(parser[name])
            with service_file.open("w") as output:
                parser.write(output, space_around_delimiters=False)
            connections = {}
            runner = partial(bounded_run, diagnostic_root=backup_root)
            for target, schema in targets:
                connection = locks.enter_context(connect(target))
                connection.execute("SET LOCAL lock_timeout='10s'")
                connection.execute("SET LOCAL statement_timeout='30s'")
                require(
                    connection.info.server_version // 10000 == 16,
                    "SERVER_MAJOR_DIFFERS",
                )
                tables = [
                    r[0]
                    for r in connection.execute(
                        "SELECT tablename FROM pg_tables WHERE schemaname=%s ORDER BY tablename",
                        (schema,),
                    )
                ]
                require(bool(tables), "EMPTY_SOURCE")
                connection.execute(
                    sql.SQL("LOCK TABLE {} IN SHARE MODE").format(
                        sql.SQL(",").join(
                            sql.SQL("{}.{}").format(
                                sql.Identifier(schema), sql.Identifier(table)
                            )
                            for table in tables
                        )
                    )
                )
                connections[target.target.service_id] = connection
                frozen[target.target.service_id] = fingerprint(connection, schema)
            for target, schema in targets:
                owner = target.target.service_id
                plan = build_service_logical_backup_plan(
                    service_id=owner,
                    libpq_service=names[owner],
                    backup_id=backup_id,
                    backup_root=backup_root,
                    pg_dump_bin=Path("/usr/bin/pg_dump"),
                    service_file=service_file,
                    passfile=passfile,
                    compression="gzip:6",
                    postgres_major=16,
                )
                plan = replace(plan, command=(*plan.command, f"--schema={schema}"))
                backup_proofs[owner] = backup_result_public_projection(
                    execute_logical_backup(plan, runner=runner)
                )
                plans[owner] = restore_plan(
                    plan, target, schema, names[owner], service_file, passfile
                )
                validate_logical_archive(plans[owner])
            require(
                all(
                    frozen[t.target.service_id]
                    == fingerprint(connections[t.target.service_id], s)
                    for t, s in targets
                ),
                "SOURCE_CHANGED_DURING_DUMP",
            )
            corrupt = reject_corrupt_copy(next(iter(plans.values())))
            bundle = {
                "backup_id": backup_id,
                "owners": backup_proofs,
                "frozen": frozen,
                "scope": "QUIESCED_RUN_OWNED_SCHEMA_LOGICAL_RECOVERY",
            }
            bundle["bundle_hash"] = semantic_sha256_hash_ref(bundle)
            with (backup_root / "bundle.json").open("x") as output:
                json.dump(bundle, output, indent=2)
            (backup_root / "bundle.json").chmod(0o600)
            for target, schema in targets:
                connection = connections[target.target.service_id]
                require(
                    connection.execute(
                        "SELECT to_regnamespace(%s)", (schema + "_drq",)
                    ).fetchone()
                    == (None,),
                    "QUARANTINE_EXISTS",
                )
                connection.execute(
                    sql.SQL("ALTER SCHEMA {} RENAME TO {}").format(
                        sql.Identifier(schema), sql.Identifier(schema + "_drq")
                    )
                )
                connection.commit()
                quarantined.append((target, schema + "_drq"))
            for target, schema in targets:
                owner = target.target.service_id
                with connect(target) as connection:
                    require(
                        connection.execute(
                            "SELECT to_regnamespace(%s)", (schema,)
                        ).fetchone()
                        == (None,),
                        "RESTORE_TARGET_NOT_EMPTY",
                    )
                    connection.execute(
                        sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema))
                    )
                result = execute_isolated_restore(
                    plans[owner],
                    inspect_runner=runner,
                    restore_runner=runner,
                    probe=lambda _, t=target, s=schema, i=inspections[owner]: _probe(
                        t, s, i
                    ),
                )
                recovery_proofs[owner] = restore_result_public_projection(result)
                with connect(target) as connection:
                    connection.read_only = True
                    restored[owner] = fingerprint(connection, schema)
                with (backup_root / (owner + ".restored-fingerprint.json")).open(
                    "x"
                ) as output:
                    json.dump(restored[owner], output, indent=2)
                (backup_root / (owner + ".restored-fingerprint.json")).chmod(0o600)
                require(
                    equivalent_fingerprint(restored[owner], frozen[owner]),
                    "RESTORED_FINGERPRINT_DIFFERS",
                )
        return {
            "status": "PASS",
            "owner_count": len(targets),
            "frozen": frozen,
            "restored": restored,
            "backups": backup_proofs,
            "restores": recovery_proofs,
            "bundle_hash": bundle["bundle_hash"],
            "corrupt_archive_probe": corrupt,
            "coherence": "ALL_WRITERS_STOPPED_AND_TABLE_SHARE_LOCKS",
            "scope": "SAME_TEST_DATABASE_FRESH_OWNED_NAMESPACES_NOT_CLUSTER_PITR",
            "archive_relative_path": backup_root.as_posix(),
        }
    except (PostgresBackupError, PostgresRestoreError) as error:
        raise RuntimeError("HR_HISTORY_DR_" + str(error).upper()) from error
    finally:
        for target, schema in reversed(quarantined):
            with connect(target) as connection:
                connection.execute(
                    sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                        sql.Identifier(schema)
                    )
                )
                require(
                    connection.execute(
                        "SELECT to_regnamespace(%s)", (schema,)
                    ).fetchone()
                    == (None,),
                    "QUARANTINE_RESIDUE",
                )
