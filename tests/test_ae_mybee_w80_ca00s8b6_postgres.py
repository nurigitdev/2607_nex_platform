from __future__ import annotations

import os
import uuid

import psycopg
import pytest
from nex_ae_api.prompt_persistence import SqlAlchemyAePromptRegistryStore
from nex_ae_api.prompts import (
    AE_HISTORICAL_PROMPT_SEEDS,
    AE_INTENT_RESOLUTION_BINDING,
    seed_ae_prompt_registry,
)
from nex_runtime import psycopg_database_url
from nex_runtime.prompts import seed_prompt_registry
from psycopg import sql
from run_migrations import load_migrations, run_service_migrations
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

DATABASE_URL = os.getenv("NEX_AE_TEST_DATABASE_URL", "")
POSTGRES_SMOKE = os.getenv("NEX_AE_MYBEE_W80_CA00S8B6_POSTGRES_SMOKE") == "1"


@pytest.mark.skipif(
    not DATABASE_URL or not POSTGRES_SMOKE,
    reason="Protected W80 CA00S.8B.6 AE PostgreSQL smoke is disabled",
)
def test_project_application_prompt_upgrade_restart_and_zero_residue():
    target = make_url(DATABASE_URL)
    assert (target.username, target.database) == ("nex_ae_user", "nex_ae_test")
    schema_name = f"mybee_w80_ca00s8b6_{uuid.uuid4().hex}"
    postgres_url = psycopg_database_url(DATABASE_URL)
    with psycopg.connect(postgres_url, autocommit=True) as connection:
        assert connection.execute(
            "SELECT current_database(), current_user"
        ).fetchone() == ("nex_ae_test", "nex_ae_user")
        connection.execute(
            sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema_name))
        )
    scoped_url = target.update_query_dict(
        {"options": f"-csearch_path={schema_name},public"}
    ).render_as_string(hide_password=False)
    engine = None
    try:
        migration = run_service_migrations(
            "nex-ae-api", database_url=scoped_url, profile="test"
        )
        assert migration.applied[-1] == load_migrations("nex-ae-api")[-1].version
        engine = create_engine(scoped_url, poolclass=NullPool, pool_pre_ping=True)
        sessions = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
        store = SqlAlchemyAePromptRegistryStore(sessions)
        v18 = next(
            seed
            for seed in AE_HISTORICAL_PROMPT_SEEDS
            if seed.binding_key == AE_INTENT_RESOLUTION_BINDING
            and seed.version == "v18"
        )
        seed_prompt_registry(store, [v18])
        before = store.get_binding(AE_INTENT_RESOLUTION_BINDING)
        assert (
            store.get_template_version(before["prompt_template_version_id"])["version"]
            == "v18"
        )

        seed_ae_prompt_registry(store)
        restarted = SqlAlchemyAePromptRegistryStore(sessions)
        binding = restarted.get_binding(AE_INTENT_RESOLUTION_BINDING)
        version = restarted.get_template_version(binding["prompt_template_version_id"])
        assert version["version"] == "v22"
        assert version["metadata"]["project_application_draft"] == (
            "PROJECT.APPLICATION.CREATE"
        )
        assert version["metadata"]["project_application_authority"] == (
            "runtime_oa_eos_only"
        )
        assert version["metadata"]["clarification_question_limit"] == 4
        with sessions() as session:
            history = (
                session.execute(
                    text(
                        "SELECT old_prompt_template_version_id, "
                        "new_prompt_template_version_id "
                        "FROM ae_prompt_binding_history "
                        "WHERE correlation_id = "
                        "'organization-resource-read-intent-prompt-v22'"
                    )
                )
                .mappings()
                .one()
            )
            assert (
                str(history["old_prompt_template_version_id"])
                == before["prompt_template_version_id"]
            )
            assert (
                str(history["new_prompt_template_version_id"])
                == binding["prompt_template_version_id"]
            )
    finally:
        if engine is not None:
            engine.dispose()
        with psycopg.connect(postgres_url, autocommit=True) as connection:
            connection.execute(
                sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                    sql.Identifier(schema_name)
                )
            )
            assert (
                connection.execute(
                    "SELECT 1 FROM information_schema.schemata WHERE schema_name = %s",
                    (schema_name,),
                ).fetchone()
                is None
            )
