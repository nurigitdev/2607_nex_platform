from __future__ import annotations

import hashlib
import os
import uuid
from datetime import UTC, datetime

import psycopg
import pytest
from nex_eos import (
    EOS_APPROVAL_DECISION_TABLE,
    EOS_APPROVAL_INSTANCE_TABLE,
    EOS_APPROVAL_POLICY_STAGE_TABLE,
    EOS_APPROVAL_POLICY_TABLE,
    EOS_APPROVAL_PROOF_TABLE,
    EOS_APPROVAL_STAGE_TABLE,
    EOS_BUDGET_REQUEST_TABLE,
    EOS_BUDGET_TABLE,
    EOS_ORG_UNIT_TABLE,
    EOS_PROJECT_BUDGET_BINDING_TABLE,
    SqlAlchemyEosApprovalInstanceRepository,
)
from nex_runtime import psycopg_database_url
from psycopg import sql
from run_migrations import run_service_migrations
from sqlalchemy import create_engine, func, make_url, select
from test_nex_eos_mybee_w80_ca00s4_budget_approval import (
    ORG,
    POLICY,
    PROOF,
    REQUEST,
    TENANT,
    AuthorizationSource,
    EosBudgetRequestApprovalError,
    WcAdapter,
    _prepare_submitted,
    _request_approval,
    _runtime,
)

EOS_DATABASE_URL = os.getenv("NEX_EOS_TEST_DATABASE_URL", "")
WC_DATABASE_URL = os.getenv("NEX_WC_TEST_DATABASE_URL", "")
OA_DATABASE_URL = os.getenv("NEX_OA_TEST_DATABASE_URL", "")
SMOKE_ENABLED = os.getenv("NEX_EOS_W80_CA00S4_POSTGRES_SMOKE") == "1"
NOW = datetime(2026, 12, 11, 15, 0, tzinfo=UTC)
APPROVER = "employee-budget-approver"

pytestmark = pytest.mark.skipif(
    not all((EOS_DATABASE_URL, WC_DATABASE_URL, OA_DATABASE_URL, SMOKE_ENABLED)),
    reason="Protected W80-CA00S.4 PostgreSQL checkpoint is disabled",
)


def _hash(value: str) -> str:
    return "sha256:" + hashlib.sha256(value.encode()).hexdigest()


def _scoped_url(database_url: str, schema_name: str) -> str:
    return (
        make_url(database_url)
        .update_query_dict({"options": f"-csearch_path={schema_name}"})
        .render_as_string(hide_password=False)
    )


def _create_schema(database_url: str, schema_name: str, identity: tuple[str, str]) -> None:
    with psycopg.connect(
        psycopg_database_url(database_url), autocommit=True
    ) as connection:
        assert connection.execute(
            "SELECT current_database(), current_user"
        ).fetchone() == identity
        connection.execute(
            sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema_name))
        )


def _drop_schema(database_url: str, schema_name: str) -> None:
    with psycopg.connect(
        psycopg_database_url(database_url), autocommit=True
    ) as connection:
        connection.execute(
            sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                sql.Identifier(schema_name)
            )
        )
        assert connection.execute(
            "SELECT to_regnamespace(%s)", (schema_name,)
        ).fetchone() == (None,)


def _seed_policy_and_org(runtime) -> None:
    with runtime.sessions.begin() as session:
        session.execute(
            EOS_ORG_UNIT_TABLE.insert().values(
                tenant_id=TENANT,
                org_unit_id=ORG,
                org_unit_code="VO00-FINANCE",
                name="Budget Approval",
                org_unit_type="TEAM",
                parent_org_unit_id=None,
                status="ACTIVE",
                effective_from=NOW,
                effective_until=None,
                version=1,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        session.execute(
            EOS_APPROVAL_POLICY_TABLE.insert().values(
                tenant_id=TENANT,
                approval_policy_id=POLICY,
                policy_key="finance.budget.business-formal",
                version=1,
                name="Budget Formal Approval",
                approval_domain="BUSINESS_FORMAL",
                risk_level="MEDIUM",
                minimum_amount=None,
                maximum_amount=None,
                project_id=None,
                account_id=None,
                transaction_type="FINANCE.BUDGET_REQUEST.APPROVE",
                effective_from=NOW,
                effective_until=None,
                status="ACTIVE",
                policy_hash=_hash("budget-policy"),
                created_at=NOW,
                updated_at=NOW,
            )
        )
        session.execute(
            EOS_APPROVAL_POLICY_STAGE_TABLE.insert().values(
                tenant_id=TENANT,
                approval_policy_id=POLICY,
                stage_order=1,
                position_type="TEAM_LEAD",
                routing_mode="ORGANIZATION_LADDER",
                authority_role=None,
                quorum_count=1,
                separation_policy="REQUESTER_EXCLUDED",
            )
        )


def _seed_final_proof(runtime, approval_request) -> None:
    instance_id = approval_request["approval_case_id"]
    stage_id = approval_request["approval_instance"]["stages"][0][
        "approval_stage_id"
    ]
    decision_id = str(uuid.uuid5(uuid.UUID(PROOF), "decision"))
    operation_id = approval_request["operation"]["business_operation_id"]
    with runtime.sessions.begin() as session:
        instance = session.execute(
            select(EOS_APPROVAL_INSTANCE_TABLE).where(
                EOS_APPROVAL_INSTANCE_TABLE.c.tenant_id == TENANT,
                EOS_APPROVAL_INSTANCE_TABLE.c.approval_instance_id == instance_id,
            )
        ).mappings().one()
        policy_hash = instance["policy_hash"]
        payload_hash = instance["payload_hash"]
        session.execute(
            EOS_APPROVAL_INSTANCE_TABLE.update()
            .where(
                EOS_APPROVAL_INSTANCE_TABLE.c.tenant_id == TENANT,
                EOS_APPROVAL_INSTANCE_TABLE.c.approval_instance_id == instance_id,
            )
            .values(
                state="APPROVED",
                active_stage_order=None,
                version=2,
                updated_at=NOW,
            )
        )
        session.execute(
            EOS_APPROVAL_STAGE_TABLE.update()
            .where(
                EOS_APPROVAL_STAGE_TABLE.c.tenant_id == TENANT,
                EOS_APPROVAL_STAGE_TABLE.c.approval_stage_id == stage_id,
            )
            .values(state="APPROVED", version=2, decided_at=NOW, updated_at=NOW)
        )
        session.execute(
            EOS_APPROVAL_DECISION_TABLE.insert().values(
                tenant_id=TENANT,
                approval_decision_id=str(uuid.uuid4()),
                approval_instance_id=instance_id,
                approval_stage_id=stage_id,
                wc_approval_work_item_id=str(uuid.uuid4()),
                wc_decision_id=decision_id,
                decision="APPROVE",
                decision_version=1,
                decided_by_ref_type="oa.user",
                decided_by_id=APPROVER,
                decision_comment="approved in protected checkpoint",
                authorized_by_oa=True,
                oa_decision_ref="oa:budget-approved",
                authorization_revision_hash=_hash("oa-authority"),
                authorization_checked_at=NOW,
                decided_at=NOW,
                decision_hash=_hash("budget-decision"),
                recorded_at=NOW,
            )
        )
        session.execute(
            EOS_APPROVAL_PROOF_TABLE.insert().values(
                tenant_id=TENANT,
                approval_proof_id=PROOF,
                approval_instance_id=instance_id,
                business_operation_id=operation_id,
                final_approval_stage_id=stage_id,
                final_wc_decision_id=decision_id,
                approval_domain="BUSINESS_FORMAL",
                protected_operation_ref=f"eos.budget-request:{REQUEST}:revision:1",
                payload_hash=payload_hash,
                write_intent_hash=instance["write_intent_hash"],
                policy_hash=policy_hash,
                instance_binding_hash=instance["binding_hash"],
                decision_chain_hash=_hash("budget-decision-chain"),
                final_decision_hash=_hash("budget-decision"),
                proof_version=1,
                proof_hash=_hash("budget-proof"),
                issued_at=NOW,
            )
        )


def test_actual_eos_wc_oa_postgres_budget_approval_checkpoint() -> None:
    suffix = uuid.uuid4().hex[:12]
    schemas = {
        "eos": f"w80_ca00s4_eos_{suffix}",
        "wc": f"w80_ca00s4_wc_{suffix}",
        "oa": f"w80_ca00s4_oa_{suffix}",
    }
    databases = {
        "eos": (EOS_DATABASE_URL, ("nex_eos_test", "nex_eos_user")),
        "wc": (WC_DATABASE_URL, ("nex_wc_test", "nex_wc_user")),
        "oa": (OA_DATABASE_URL, ("nex_oa_test", "nex_oa_user")),
    }
    engine = None
    try:
        for owner, (database_url, identity) in databases.items():
            _create_schema(database_url, schemas[owner], identity)
            migration = run_service_migrations(
                f"nex-{owner}",
                database_url=_scoped_url(database_url, schemas[owner]),
                profile="test",
            )
            assert migration.applied

        engine = create_engine(
            _scoped_url(EOS_DATABASE_URL, schemas["eos"]),
            pool_pre_ping=True,
            pool_size=4,
        )
        runtime = _runtime(engine=engine)
        runtime.source = AuthorizationSource()
        runtime.approval_service._authorization = runtime.source
        runtime.approval_service._approval_instances = (
            SqlAlchemyEosApprovalInstanceRepository(
                runtime.sessions, clock=lambda: NOW
            )
        )
        runtime.approval_service._wc = WcAdapter()
        _seed_policy_and_org(runtime)
        _prepare_submitted(runtime)
        approval_request = _request_approval(runtime)
        approval_replay = _request_approval(runtime)
        assert approval_replay["approval_case_id"] == approval_request["approval_case_id"]
        _seed_final_proof(runtime, approval_request)

        created = runtime.approval_service.finalize(
            tenant_id=TENANT,
            request_id=REQUEST,
            revision_no=1,
            approval_proof_id=PROOF,
        )
        replayed = runtime.approval_service.finalize(
            tenant_id=TENANT,
            request_id=REQUEST,
            revision_no=1,
            approval_proof_id=PROOF,
        )
        assert created["idempotency_disposition"] == "CREATED"
        assert replayed["idempotency_disposition"] == "REPLAYED"
        with pytest.raises(EosBudgetRequestApprovalError):
            runtime.approval_service.finalize(
                tenant_id="OTHER",
                request_id=REQUEST,
                revision_no=1,
                approval_proof_id=PROOF,
            )
        with runtime.sessions() as session:
            assert session.scalar(select(func.count()).select_from(EOS_BUDGET_TABLE)) == 1
            assert session.scalar(
                select(func.count()).select_from(EOS_PROJECT_BUDGET_BINDING_TABLE)
            ) == 1
            assert session.scalar(
                select(EOS_BUDGET_REQUEST_TABLE.c.state).where(
                    EOS_BUDGET_REQUEST_TABLE.c.tenant_id == TENANT,
                    EOS_BUDGET_REQUEST_TABLE.c.request_id == REQUEST,
                )
            ) == "APPROVED"
    finally:
        if engine is not None:
            engine.dispose()
        for owner, (database_url, _identity) in reversed(tuple(databases.items())):
            _drop_schema(database_url, schemas[owner])
