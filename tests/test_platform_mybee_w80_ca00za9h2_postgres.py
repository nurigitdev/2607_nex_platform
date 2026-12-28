"""Opt-in serial PostgreSQL component gate, not installed signed Compose proof."""

import os
from uuid import uuid4

import psycopg
import pytest
from nex_eos.electronic_approval_documents import (
    EOS_EA_DOCUMENT_REVISION_TABLE,
    EOS_EA_DOCUMENT_TABLE,
)
from nex_oa.authorization_repository import SqlAlchemyOaAuthorizationRepository
from nex_oa.memberships import SqlAlchemyOaTenantMembershipRegistry
from nex_oa.subjects import SqlAlchemyOaSubjectRegistry
from nex_runtime import psycopg_database_url
from nex_runtime.postgres_targets import resolve_postgres_test_targets
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from nex_wc.approvals import SqlAlchemyApprovalWorkItemRepository
from psycopg import sql
from run_migrations import load_migrations, run_service_migrations
from sqlalchemy import create_engine, func, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker
from test_nex_eos_mybee_w80_ca00za9h2_history_admission import (
    PREFIX,
    build_runtime,
    call,
    create_draft,
    decide,
    submit,
)
from test_nex_eos_mybee_w80_ca00za9h2_history_admission import (
    test_public_input_gains_authority_only_after_real_wc_eos_approval as exercise_public_approval,
)
from test_nex_eos_mybee_w80_ca00za9h2_history_admission import (
    test_rejection_never_produces_admission as exercise_public_rejection,
)
from test_nex_eos_mybee_w80_ca00za9h2_history_admission import (
    test_revision_is_immutable_latest_only_and_exact_replay_is_stable as exercise_public_revision,
)

ENABLED = os.getenv("NEX_MYBEE_W80_CA00ZA9H2_POSTGRES") == "1"


def _public_snapshot(connection):
    tables = [
        row[0]
        for row in connection.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename"
        )
    ]
    return {
        "row_counts": {
            table: connection.execute(
                sql.SQL("SELECT count(*) FROM public.{}").format(sql.Identifier(table))
            ).fetchone()[0]
            for table in tables
        },
        "indexes": [
            list(row)
            for row in connection.execute(
                "SELECT tablename,indexname,indexdef FROM pg_indexes "
                "WHERE schemaname='public' ORDER BY tablename,indexname"
            )
        ],
        "triggers": [
            list(row)
            for row in connection.execute(
                "SELECT c.relname,t.tgname,t.tgenabled,pg_get_triggerdef(t.oid) "
                "FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid "
                "JOIN pg_namespace n ON n.oid=c.relnamespace "
                "WHERE n.nspname='public' AND NOT t.tgisinternal "
                "ORDER BY c.relname,t.tgname"
            )
        ],
        "migration_versions": [
            row[0]
            for row in connection.execute(
                "SELECT version FROM public.schema_migrations ORDER BY version"
            )
        ],
    }


def _multistage_approval(runtime):
    draft, _ = create_draft(runtime)
    submitted = submit(runtime, draft, reviewers=("reviewer", "ceo"))
    first, _ = decide(
        runtime, submitted["approval_receipt"]["wc_publication"]["work_item"]
    )
    assert first.status_code == 200, first.text
    assert first.json()["case_state"] == "PENDING"
    assert (
        call(runtime, "GET", PREFIX + "/" + draft["document_id"]).json()["admission"]
        is None
    )
    last, _ = decide(
        runtime, first.json()["next_stage_publication"]["work_item"], actor="ceo"
    )
    assert last.status_code == 200, last.text
    assert last.json()["case_state"] == "APPROVED"


@pytest.mark.skipif(
    not ENABLED,
    reason="Explicit three-owner PostgreSQL history admission gate is disabled",
)
@pytest.mark.parametrize("journey", ("approve", "reject", "revise", "multistage"))
def test_actual_postgres_public_history_review_reconnect_and_zero_residue(
    record_property,
    journey,
):
    targets = resolve_postgres_test_targets(
        os.environ, service_ids=("nex-oa", "nex-wc", "nex-eos")
    )
    suffix = uuid4().hex
    schemas, engines, public_before = {}, {}, {}
    try:
        for target in targets:
            owner = target.target.service_id
            schema = "w80_za9h2_" + owner.removeprefix("nex-") + "_" + suffix
            with psycopg.connect(
                psycopg_database_url(target.database_url), autocommit=True
            ) as connection:
                identity = connection.execute(
                    "SELECT current_database(),current_user,rolsuper FROM pg_roles WHERE rolname=current_user"
                ).fetchone()
                assert identity[:2] == (
                    target.target.expected_database_name,
                    target.target.expected_role_name,
                )
                record_property(owner + "_identity", str(identity))
                public_before[owner] = _public_snapshot(connection)
                connection.execute(
                    sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema))
                )
                schemas[owner] = (target.database_url, schema)
            url = (
                make_url(target.database_url)
                .update_query_dict({"options": "-csearch_path=" + schema + ",public"})
                .render_as_string(hide_password=False)
            )
            result = run_service_migrations(owner, database_url=url, profile="test")
            expected = tuple(item.version for item in load_migrations(owner))
            assert result.planned == result.applied == expected
            assert result.skipped == ()
            record_property(owner + "_isolated_migrations", ",".join(expected))
            engines[owner] = create_engine(url, pool_pre_ping=True)
            with engines[owner].connect() as connection:
                assert (
                    connection.exec_driver_sql("SELECT current_schema()").scalar_one()
                    == schema
                )
        oa = sessionmaker(engines["nex-oa"], expire_on_commit=False)
        wc = sessionmaker(engines["nex-wc"], expire_on_commit=False)
        runtime = build_runtime(
            engine=engines["nex-eos"],
            memberships=SqlAlchemyOaTenantMembershipRegistry(
                oa, subject_registry=SqlAlchemyOaSubjectRegistry(oa)
            ),
            authorization_repository=SqlAlchemyOaAuthorizationRepository(oa),
            wc_repository=SqlAlchemyApprovalWorkItemRepository(wc),
            tenant="PG" + suffix[:2].upper(),
            stages=("TEAM_LEAD", "CEO") if journey == "multistage" else ("TEAM_LEAD",),
        )
        {
            "approve": exercise_public_approval,
            "reject": exercise_public_rejection,
            "revise": exercise_public_revision,
            "multistage": _multistage_approval,
        }[journey](runtime)
        with runtime.sessions() as session:
            document_id = session.scalar(
                select(EOS_EA_DOCUMENT_TABLE.c.document_id).where(
                    EOS_EA_DOCUMENT_TABLE.c.tenant_id == runtime.tenant
                )
            )
        before = call(runtime, "GET", PREFIX + "/" + document_id)
        assert before.status_code == 200
        proof = before.json()
        expected_state = "REJECTED" if journey == "reject" else "APPROVED"
        expected_revision = 2 if journey == "revise" else 1
        assert proof["state"] == expected_state
        assert proof["current_revision_no"] == expected_revision
        assert (proof["admission"] is None) == (journey == "reject")
        with runtime.sessions() as session:
            assert (
                session.scalar(
                    select(func.count())
                    .select_from(EOS_EA_DOCUMENT_REVISION_TABLE)
                    .where(
                        EOS_EA_DOCUMENT_REVISION_TABLE.c.tenant_id == runtime.tenant,
                        EOS_EA_DOCUMENT_REVISION_TABLE.c.document_id == document_id,
                    )
                )
                == expected_revision
            )
        assert (
            call(runtime, "GET", PREFIX + "/" + document_id, actor="worker").status_code
            == 403
        )
        assert (
            call(runtime, "GET", PREFIX + "/" + document_id, tenant="OTHER").status_code
            == 404
        )
        for engine in engines.values():
            engine.dispose()
        after = call(runtime, "GET", PREFIX + "/" + document_id)
        assert after.status_code == 200
        assert after.json()["admission"] == proof["admission"]
        assert after.json()["state"] == expected_state
        assert (
            after.json()["current_revision"]["content_hash"]
            == proof["current_revision"]["content_hash"]
        )
        record_property("journey", journey)
        record_property("terminal_state", expected_state)
        record_property("document_revision", str(expected_revision))
        record_property(
            "proof_scope", "PUBLIC_AE_REAL_OA_WC_EOS_POSTGRES_COMPONENT_NOT_INSTALLED"
        )
    finally:
        cleanup_errors = []
        for engine in engines.values():
            engine.dispose()
        for owner, (database_url, schema) in schemas.items():
            try:
                with psycopg.connect(
                    psycopg_database_url(database_url), autocommit=True
                ) as connection:
                    connection.execute(
                        sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                            sql.Identifier(schema)
                        )
                    )
                    assert connection.execute(
                        "SELECT to_regnamespace(%s)", (schema,)
                    ).fetchone() == (None,)
                    after = _public_snapshot(connection)
                    assert after == public_before[owner], "Public schema changed"
                    record_property(
                        owner + "_public_snapshot_hash", semantic_sha256_hash_ref(after)
                    )
                    record_property(owner + "_schema_removed", schema)
                    record_property(owner + "_zero_residue", "true")
            except (AssertionError, psycopg.Error) as error:
                cleanup_errors.append(owner + ":" + type(error).__name__)
        assert not cleanup_errors, cleanup_errors
