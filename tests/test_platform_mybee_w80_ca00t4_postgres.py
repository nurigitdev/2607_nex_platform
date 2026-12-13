from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import pytest
from nex_eos import (
    ApprovalLineEntryInput,
    ApprovalLineRevisionInput,
    ApprovalLineWcRoutingRequest,
    ApprovalPolicyInput,
    ApprovalPolicyStageInput,
    EosApprovalLineWcRouter,
    SqlAlchemyEosApprovalLineRevisionRepository,
    SqlAlchemyEosApprovalPolicyRepository,
)
from nex_wc.approval_claims import (
    ApprovalClaimError,
    ApprovalClaimService,
    SqlAlchemyApprovalClaimRepository,
)
from nex_wc.approvals import (
    ApprovalWorkItemService,
    SqlAlchemyApprovalWorkItemRepository,
)
from run_migrations import load_migrations
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

TENANT = "tenant-ca00t4-pg"
POLICY_ID = "ca00a004-0000-4000-8000-000000000101"
REVISION_ID = "ca00a004-0000-4000-8000-000000000102"
OPERATION_ID = "ca00a004-0000-4000-8000-000000000103"
NOW = datetime(2026, 12, 13, 10, 0, tzinfo=UTC)
HASH_A = "sha256:" + "a" * 64
HASH_B = "sha256:" + "b" * 64
HASH_C = "sha256:" + "c" * 64
DATABASES = {
    "nex-eos": os.getenv("NEX_EOS_TEST_DATABASE_URL", ""),
    "nex-wc": os.getenv("NEX_WC_TEST_DATABASE_URL", ""),
    "nex-oa": os.getenv("NEX_OA_TEST_DATABASE_URL", ""),
}

postgres_smoke = pytest.mark.skipif(
    os.getenv("NEX_MYBEE_W80_CA00T4_POSTGRES_SMOKE") != "1"
    or not all(DATABASES.values()),
    reason="W80-CA00T.4 protected PostgreSQL smoke is disabled",
)


class _Progress:
    def __init__(self, revision_hash: str) -> None:
        self.revision_hash = revision_hash

    def load_progress(self, **_kwargs):
        return {
            "state": "PENDING",
            "active_execution_order": 2,
            "line_revision_hash": self.revision_hash,
        }


class _Authority:
    def effective_authorization(self, *, tenant_id: str, subject_id: str):
        return {
            "active": True,
            "tenant_id": tenant_id,
            "subject_id": subject_id,
            "scopes": ["approval:read", "approval:decide"],
            "roles": ["finance_approver"],
            "revision_hash": "d" * 64,
            "decision_ref": f"oa:{subject_id}:ca00t4",
        }


def _assert_identity_and_migrations(service_id: str, engine) -> None:
    url = make_url(DATABASES[service_id])
    expected_database = service_id.replace("-", "_") + "_test"
    expected_user = service_id.replace("-", "_") + "_user"
    assert url.database == expected_database
    assert url.username == expected_user
    with engine.connect() as connection:
        assert tuple(
            connection.execute(text("SELECT current_database(), current_user")).one()
        ) == (expected_database, expected_user)
        applied = set(
            connection.execute(text("SELECT version FROM schema_migrations")).scalars()
        )
    assert applied == {item.version for item in load_migrations(service_id)}


def _cleanup_wc(wc_engine) -> None:
    with wc_engine.begin() as connection:
        connection.execute(
            text("DELETE FROM wc_approval_claim WHERE tenant_id = :tenant"),
            {"tenant": TENANT},
        )
        connection.execute(
            text("DELETE FROM wc_approval_outbox WHERE tenant_id = :tenant"),
            {"tenant": TENANT},
        )
        connection.execute(
            text("DELETE FROM wc_approval_decision WHERE tenant_id = :tenant"),
            {"tenant": TENANT},
        )
        connection.execute(
            text("DELETE FROM wc_approval_work_item WHERE tenant_id = :tenant"),
            {"tenant": TENANT},
        )


@postgres_smoke
def test_ca00t4_actual_postgres_policy_delivery_claim_replay_and_restart() -> None:
    engines = {
        service_id: create_engine(url, poolclass=NullPool)
        for service_id, url in DATABASES.items()
    }
    eos_engine = engines["nex-eos"]
    wc_engine = engines["nex-wc"]
    eos_sessions = sessionmaker(eos_engine, expire_on_commit=False)
    wc_sessions = sessionmaker(wc_engine, expire_on_commit=False)
    try:
        for service_id, engine in engines.items():
            _assert_identity_and_migrations(service_id, engine)
        _cleanup_wc(wc_engine)

        policies = SqlAlchemyEosApprovalPolicyRepository(eos_sessions)
        policy = policies.register_policy(
            ApprovalPolicyInput(
                tenant_id=TENANT,
                approval_policy_id=POLICY_ID,
                policy_key="mybee.document.ca00t4.pg",
                name="CA00T4 protected organizational line",
                approval_domain="BUSINESS_FORMAL",
                effective_from=NOW,
                transaction_type="MYBEE.DOCUMENT.SUBMIT",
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
        revisions = SqlAlchemyEosApprovalLineRevisionRepository(eos_sessions)
        frozen = revisions.freeze(
            ApprovalLineRevisionInput(
                tenant_id=TENANT,
                line_revision_id=REVISION_ID,
                idempotency_key="ca00t4-pg-revision-1",
                document_kind="BUSINESS.PROPOSAL",
                document_id="proposal-ca00t4-pg",
                document_revision=1,
                document_hash=HASH_A,
                approval_policy_id=POLICY_ID,
                policy_version=1,
                policy_hash=policy["policy_hash"],
                requester_subject_id="requester-ca00t4",
                requester_org_authority_hash=HASH_B,
                entries=(
                    ApprovalLineEntryInput(
                        line_type="APPROVAL",
                        line_order=1,
                        execution_order=1,
                        routing_mode="ORGANIZATION_LADDER",
                        position_type="TEAM_LEAD",
                        principal_ref="team-lead-ca00t4",
                        authority_hash=HASH_B,
                    ),
                    ApprovalLineEntryInput(
                        line_type="CONSENT",
                        line_order=1,
                        execution_order=2,
                        routing_mode="AUTHORITY_ROLE",
                        authority_role="finance_approver",
                        authority_hash=HASH_C,
                    ),
                    ApprovalLineEntryInput(
                        line_type="REFERENCE",
                        line_order=1,
                        routing_mode="REFERENCE",
                        principal_ref="reference-ca00t4",
                        mandatory=False,
                        authority_hash=HASH_A,
                    ),
                ),
                created_by="requester-ca00t4",
            )
        )
        wc_client = ApprovalWorkItemService(
            SqlAlchemyApprovalWorkItemRepository(wc_sessions)
        )
        router = EosApprovalLineWcRouter(
            line_revisions=revisions,
            progress=_Progress(frozen["semantic_hash"]),
            wc_client=wc_client,
        )
        request = ApprovalLineWcRoutingRequest(
            tenant_id=TENANT,
            line_revision_id=REVISION_ID,
            business_operation_id=OPERATION_ID,
            protected_request_ref="eos.proposal:proposal-ca00t4-pg",
            title="Protected proposal review",
            display_safe_summary={"purpose": "DOCUMENT_SIGNOFF"},
            target_org_scope_ref="org-ca00t4",
            target_project_scope_ref="VO00D260001",
            created_at=NOW,
        )
        routed = router.route(request)
        replay = router.route(request)
        work_id = routed["active_gate"]["work_item"]["approval_work_item_id"]
        assert routed["active_gate"]["work_item"]["routing_mode"] == (
            "AUTHORITY_ROLE_POOL"
        )
        assert routed["references"][0]["work_item"]["routing_mode"] == "REFERENCE"
        assert replay["active_gate"]["created"] is False
        assert replay["references"][0]["created"] is False

        command_ids = (
            "ca00a004-0000-4000-8000-000000000111",
            "ca00a004-0000-4000-8000-000000000112",
        )

        def attempt(index: int):
            service = ApprovalClaimService(
                SqlAlchemyApprovalWorkItemRepository(wc_sessions),
                SqlAlchemyApprovalClaimRepository(wc_sessions),
                authorization_source=_Authority(),
                id_factory=lambda: (f"ca00a004-0000-4000-8000-00000000012{index}"),
                clock=lambda: NOW,
            )
            try:
                return service.claim(
                    tenant_id=TENANT,
                    approval_work_item_id=work_id,
                    claimed_by=f"finance-ca00t4-{index}",
                    client_command_id=command_ids[index],
                )
            except ApprovalClaimError as exc:
                return exc.error_code

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(attempt, (0, 1)))
        winners = [result for result in results if isinstance(result, dict)]
        losers = [result for result in results if isinstance(result, str)]
        assert len(winners) == 1
        assert losers == ["wc.approval_claim_conflict"]

        restored = SqlAlchemyApprovalClaimRepository(wc_sessions).get(
            tenant_id=TENANT,
            approval_work_item_id=work_id,
        )
        assert restored is not None
        assert restored["claimed_by"] == winners[0]["claim"]["claimed_by"]
        with wc_engine.connect() as connection:
            assert (
                connection.execute(
                    text(
                        "SELECT count(*) FROM wc_approval_work_item "
                        "WHERE tenant_id = :tenant"
                    ),
                    {"tenant": TENANT},
                ).scalar_one()
                == 2
            )
        with eos_engine.connect() as connection:
            assert (
                connection.execute(
                    text(
                        "SELECT count(*) FROM eos_approval_line_revision "
                        "WHERE tenant_id = :tenant AND line_revision_id = :revision"
                    ),
                    {"tenant": TENANT, "revision": REVISION_ID},
                ).scalar_one()
                == 1
            )
            assert (
                connection.execute(
                    text(
                        "SELECT count(*) FROM eos_approval_line_entry "
                        "WHERE tenant_id = :tenant AND line_revision_id = :revision"
                    ),
                    {"tenant": TENANT, "revision": REVISION_ID},
                ).scalar_one()
                == 3
            )
    finally:
        _cleanup_wc(wc_engine)
        for engine in engines.values():
            engine.dispose()
