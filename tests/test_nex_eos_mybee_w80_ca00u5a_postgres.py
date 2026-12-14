from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime
from decimal import Decimal

import psycopg
import pytest
from nex_eos import (
    ApprovalLineAuthorityRequest,
    ApprovalLineReferenceSelection,
    ApprovalLineRevisionInput,
    ApprovalPolicyInput,
    ApprovalPolicyStageInput,
    EosApprovalLineAuthorityService,
    SqlAlchemyEosApprovalLineRevisionRepository,
    SqlAlchemyEosApprovalPolicyRepository,
    build_eos_database_runtime,
)
from nex_runtime import psycopg_database_url
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from psycopg import sql
from run_migrations import run_service_migrations
from sqlalchemy import make_url, text

DATABASE_URL = os.getenv("NEX_EOS_TEST_DATABASE_URL", "")
SMOKE_ENABLED = os.getenv("NEX_MYBEE_W80_CA00U5A_POSTGRES_SMOKE") == "1"
TENANT = "U5A0"
POLICY_ID = "ca00a05b-0000-4000-8000-000000000001"
LINE_ID = "ca00a05b-0000-4000-8000-000000000002"
NOW = datetime(2026, 12, 14, 2, 0, tzinfo=UTC)


class _Candidates:
    def __init__(self, values):
        self.values = values

    def list_eligible_candidates(self, *, position_type, **_kwargs):
        return self.values.get(position_type, ())


class _Authorization:
    def effective_authorization(self, *, tenant_id, subject_id):
        return {
            "tenant_id": tenant_id,
            "subject_id": subject_id,
            "active": True,
            "roles": ["employee"],
            "scopes": ["approval:read", "approval:decide"],
            "revision_hash": semantic_sha256_hash_ref(
                {"authority": subject_id}
            ).removeprefix("sha256:"),
        }


def _candidate(subject_id: str, role: str):
    return {
        "subject_id": subject_id,
        "display_name": subject_id,
        "position_type": role,
        "authority_role": role,
        "active": True,
        "authority_hash": semantic_sha256_hash_ref({"candidate": subject_id}),
    }


@pytest.mark.skipif(
    not (DATABASE_URL and SMOKE_ENABLED),
    reason="Protected W80-CA00U.5A PostgreSQL smoke is disabled",
)
def test_actual_postgres_freezes_business_proposal_three_line_without_new_store():
    schema = f"w80_ca00u5a_{uuid.uuid4().hex[:12]}"
    database = None
    with psycopg.connect(
        psycopg_database_url(DATABASE_URL), autocommit=True
    ) as connection:
        assert connection.execute(
            "SELECT current_database(), current_user"
        ).fetchone() == ("nex_eos_test", "nex_eos_user")
        connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    try:
        scoped_url = (
            make_url(DATABASE_URL)
            .update_query_dict({"options": f"-csearch_path={schema}"})
            .render_as_string(hide_password=False)
        )
        run_service_migrations("nex-eos", database_url=scoped_url, profile="test")
        database = build_eos_database_runtime(
            environ={"NEX_EOS_TEST_DATABASE_URL": scoped_url},
            database_env="NEX_EOS_TEST_DATABASE_URL",
        )
        policy = SqlAlchemyEosApprovalPolicyRepository(
            database.session_factory
        ).create_policy(
            ApprovalPolicyInput(
                tenant_id=TENANT,
                approval_policy_id=POLICY_ID,
                policy_key="mybee.proposal.ca00u5a.postgres",
                name="CA00U.5A PostgreSQL policy",
                approval_domain="BUSINESS_FORMAL",
                effective_from=NOW,
                transaction_type="OPERATING_EXPENSE",
                minimum_amount=Decimal(0),
                maximum_amount=Decimal(2000000),
                stages=(
                    ApprovalPolicyStageInput("TEAM_LEAD"),
                    ApprovalPolicyStageInput(
                        routing_mode="AUTHORITY_ROLE",
                        authority_role="finance_approver",
                        line_type="CONSENT",
                    ),
                ),
            )
        )
        authority = EosApprovalLineAuthorityService(
            organization_candidates=_Candidates(
                {"TEAM_LEAD": (_candidate("team-lead", "TEAM_LEAD"),)}
            ),
            role_candidates=_Candidates(
                {
                    "finance_approver": (
                        _candidate("finance-1", "finance_approver"),
                    )
                }
            ),
            effective_authorization=_Authorization(),
        )
        resolution = authority.resolve(
            ApprovalLineAuthorityRequest(
                tenant_id=TENANT,
                company_id="company-u5a",
                project_ids=("project-u5a",),
                requester_subject_id="requester-u5a",
                policy=policy,
                effective_at=NOW,
                references=(
                    ApprovalLineReferenceSelection(subject_id="reference-u5a"),
                ),
            )
        )
        frozen = SqlAlchemyEosApprovalLineRevisionRepository(
            database.session_factory
        ).freeze(
            ApprovalLineRevisionInput(
                tenant_id=TENANT,
                line_revision_id=LINE_ID,
                idempotency_key="business-proposal:u5a:revision:1:line",
                document_kind="BUSINESS_PROPOSAL",
                document_id="proposal-u5a",
                document_revision=1,
                document_hash=semantic_sha256_hash_ref({"proposal": "u5a"}),
                approval_policy_id=POLICY_ID,
                policy_version=1,
                policy_hash=policy["policy_hash"],
                requester_subject_id="requester-u5a",
                requester_org_authority_hash=resolution.requester_authority_hash,
                entries=resolution.entries,
                created_by="requester-u5a",
            )
        )

        with database.engine.connect() as connection:
            counts = connection.execute(
                text(
                    "SELECT line_type, count(*) FROM eos_approval_line_entry "
                    "WHERE tenant_id = :tenant GROUP BY line_type ORDER BY line_type"
                ),
                {"tenant": TENANT},
            ).all()
            table_count = connection.execute(
                text(
                    "SELECT count(*) FROM information_schema.tables "
                    "WHERE table_schema = :schema "
                    "AND table_name LIKE 'eos_business_proposal%line%'"
                ),
                {"schema": schema},
            ).scalar_one()
        assert frozen["replay"] is False
        assert counts == [("APPROVAL", 1), ("CONSENT", 1), ("REFERENCE", 1)]
        assert table_count == 0
    finally:
        if database is not None:
            database.engine.dispose()
        with psycopg.connect(
            psycopg_database_url(DATABASE_URL), autocommit=True
        ) as connection:
            connection.execute(
                sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                    sql.Identifier(schema)
                )
            )
            assert connection.execute(
                "SELECT to_regnamespace(%s)", (schema,)
            ).fetchone() == (None,)
