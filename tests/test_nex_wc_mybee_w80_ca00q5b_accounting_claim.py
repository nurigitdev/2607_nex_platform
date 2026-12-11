from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_runtime import issue_mock_service_token
from nex_wc.approval_api import register_approval_routes
from nex_wc.approval_claims import (
    ApprovalClaimError,
    ApprovalClaimService,
    InMemoryApprovalClaimRepository,
    SqlAlchemyApprovalClaimRepository,
    _validate_claim,
)
from nex_wc.approvals import (
    ApprovalDecisionAuthorizationError,
    ApprovalDecisionAuthorizer,
    ApprovalDecisionService,
    ApprovalInboxService,
    InMemoryApprovalWorkItemRepository,
    SqlAlchemyApprovalWorkItemRepository,
)
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

TENANT = "tenant-q5b"
WORK_ID = "85000000-0000-4000-8000-000000000001"
NOW = datetime(2026, 12, 9, 9, 0, tzinfo=UTC)


def _work_item(**overrides):
    value = {
        "schema_version": "wc_approval_work_item.v1",
        "tenant_id": TENANT,
        "approval_work_item_id": WORK_ID,
        "approval_domain": "BUSINESS_FORMAL",
        "source_ref": "eos.accounting-case:q5b:stage:1",
        "semantic_hash": "sha256:" + "5" * 64,
        "title": "전표 회계 승인",
        "display_safe_summary": '{"purpose":"ACCOUNTING_POSTING","stage_order":1,"stage_count":1}',
        "approval_provider_type": "EOS",
        "approval_target_ref": "eos.scoped-approval-case:q5b",
        "routing_mode": "AUTHORITY_ROLE_POOL",
        "required_authority_role_ref": "finance_approver",
        "requester_subject_ref": "requester-q5b",
        "target_approver_ref": None,
        "target_role_ref": "finance_approver",
        "target_org_scope_ref": None,
        "target_project_scope_ref": None,
        "agent_execution_id": None,
        "executable_step_id": None,
        "nsl_execution_id": None,
        "business_operation_id": "operation-q5b",
        "approval_request_id": "case-q5b",
        "protected_request_ref": "eos.voucher-candidate:q5b",
        "resume_target_ref": "eos.accounting-case:q5b:stage:1",
        "state": "PENDING",
        "created_at": "2026-12-09T08:00:00Z",
        "expires_at": "2026-12-10T08:00:00Z",
        "version": 1,
    }
    value.update(overrides)
    return value


class Authority:
    def __init__(self) -> None:
        self.revoked: set[str] = set()

    def effective_authorization(self, *, tenant_id: str, subject_id: str):
        return {
            "active": subject_id not in self.revoked,
            "tenant_id": tenant_id,
            "subject_id": subject_id,
            "scopes": ["approval:read", "approval:decide"],
            "roles": ["finance_approver"],
            "revision_hash": "a" * 64,
            "decision_ref": f"oa:{subject_id}:fresh",
        }


def _runtime():
    work_items = InMemoryApprovalWorkItemRepository()
    work_items.insert(_work_item())
    claims = InMemoryApprovalClaimRepository()
    authority = Authority()
    service = ApprovalClaimService(
        work_items,
        claims,
        authorization_source=authority,
        clock=lambda: NOW,
    )
    return work_items, claims, authority, service


def _claim_record(**overrides):
    value = {
        "tenant_id": TENANT,
        "approval_work_item_id": WORK_ID,
        "claim_id": "85200000-0000-4000-8000-000000000001",
        "claimed_by": "finance-a",
        "client_command_id": "85300000-0000-4000-8000-000000000001",
        "authority_role_ref": "finance_approver",
        "oa_decision_ref": "oa:finance-a:fresh",
        "authorization_revision_hash": "sha256:" + "a" * 64,
        "authorization_checked_at": NOW,
        "claimed_at": NOW,
    }
    value.update(overrides)
    return value


def test_role_pool_claim_is_atomic_and_same_principal_replay_is_idempotent() -> None:
    _work_items, _claims, _authority, service = _runtime()

    def attempt(principal: str, command: str):
        try:
            return service.claim(
                tenant_id=TENANT,
                approval_work_item_id=WORK_ID,
                claimed_by=principal,
                client_command_id=command,
            )
        except ApprovalClaimError as exc:
            return exc.error_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(
            executor.map(
                lambda args: attempt(*args),
                (
                    ("finance-a", "85100000-0000-4000-8000-000000000001"),
                    ("finance-b", "85100000-0000-4000-8000-000000000002"),
                ),
            )
        )
    winners = [value for value in results if isinstance(value, dict)]
    losers = [value for value in results if isinstance(value, str)]
    assert len(winners) == 1
    assert losers == ["wc.approval_claim_conflict"]
    winner = winners[0]["claim"]["claimed_by"]

    replay = attempt(winner, "85100000-0000-4000-8000-000000000003")
    assert replay["created"] is False
    assert replay["claim"]["claimed_by"] == winner


def test_claim_api_serializes_persisted_timestamps() -> None:
    work_items, claims, authority, service = _runtime()
    app = FastAPI()
    register_approval_routes(
        app,
        inbox_service=ApprovalInboxService(
            work_items,
            authorization_source=authority,
            claim_source=claims,
            clock=lambda: NOW,
        ),
        claim_service=service,
    )
    token = issue_mock_service_token(service_id="nex-ae-api", audience="nex-wc")
    response = TestClient(app).post(
        f"/api/v1/approval-gates/{WORK_ID}/claim",
        json={
            "schema_version": "wc_approval_claim_request.v1",
            "client_command_id": "85100000-0000-4000-8000-000000000007",
        },
        headers={
            "Authorization": f"Bearer {token.access_token}",
            "X-NeX-Tenant-Id": TENANT,
            "X-NeX-Subject-Id": "finance-a",
        },
    )

    assert response.status_code == 201
    assert response.json()["claimed_at"] == "2026-12-09T09:00:00+00:00"
    assert (
        response.json()["authorization_checked_at"]
        == "2026-12-09T09:00:00+00:00"
    )


def test_claim_api_fails_closed_for_missing_dependency_bad_request_and_sod() -> None:
    work_items, claims, authority, service = _runtime()
    token = issue_mock_service_token(service_id="nex-ae-api", audience="nex-wc")
    headers = {
        "Authorization": f"Bearer {token.access_token}",
        "X-NeX-Tenant-Id": TENANT,
        "X-NeX-Subject-Id": "finance-a",
    }
    app = FastAPI()
    register_approval_routes(
        app,
        inbox_service=ApprovalInboxService(
            work_items, authorization_source=authority, claim_source=claims
        ),
    )
    unavailable = TestClient(app).post(
        f"/api/v1/approval-gates/{WORK_ID}/claim",
        json={},
        headers=headers,
    )
    assert unavailable.status_code == 503
    unauthorized = TestClient(app).post(
        f"/api/v1/approval-gates/{WORK_ID}/claim",
        json={},
        headers={
            "X-NeX-Tenant-Id": TENANT,
            "X-NeX-Subject-Id": "finance-a",
        },
    )
    assert unauthorized.status_code == 401

    app = FastAPI()
    register_approval_routes(
        app,
        inbox_service=ApprovalInboxService(
            work_items, authorization_source=authority, claim_source=claims
        ),
        claim_service=service,
    )
    invalid = TestClient(app).post(
        f"/api/v1/approval-gates/{WORK_ID}/claim",
        json={},
        headers=headers,
    )
    assert invalid.status_code == 422
    assert invalid.json()["error_code"] == "wc.approval_claim_request_invalid"

    sod_work_items = InMemoryApprovalWorkItemRepository()
    sod_work_items.insert(_work_item(requester_subject_ref="finance-a"))
    sod_service = ApprovalClaimService(
        sod_work_items,
        InMemoryApprovalClaimRepository(),
        authorization_source=authority,
    )
    app = FastAPI()
    register_approval_routes(
        app,
        inbox_service=ApprovalInboxService(
            sod_work_items, authorization_source=authority
        ),
        claim_service=sod_service,
    )
    denied = TestClient(app).post(
        f"/api/v1/approval-gates/{WORK_ID}/claim",
        json={
            "schema_version": "wc_approval_claim_request.v1",
            "client_command_id": "85100000-0000-4000-8000-000000000008",
        },
        headers=headers,
    )
    assert denied.status_code == 403


def test_in_memory_claim_repository_rejects_identity_drift_and_bad_records() -> None:
    repository = InMemoryApprovalClaimRepository()
    saved, created = repository.create_or_get(_claim_record())
    assert created is True
    assert repository.get(
        tenant_id=TENANT, approval_work_item_id=WORK_ID
    ) == saved
    assert repository.get(tenant_id=TENANT, approval_work_item_id="missing") is None

    with pytest.raises(ApprovalClaimError) as claimant_drift:
        repository.create_or_get(_claim_record(claimed_by="finance-b"))
    assert claimant_drift.value.error_code == "wc.approval_claim_conflict"
    assert str(claimant_drift.value)

    with pytest.raises(ApprovalClaimError) as command_reuse:
        repository.create_or_get(
            _claim_record(
                approval_work_item_id="85000000-0000-4000-8000-000000000002",
                claim_id="85200000-0000-4000-8000-000000000002",
            )
        )
    assert command_reuse.value.error_code == "wc.approval_claim_conflict"

    invalid_records = (
        {},
        _claim_record(tenant_id="bad tenant"),
        _claim_record(claim_id="not-a-uuid"),
        _claim_record(authorization_revision_hash="sha256:bad"),
        _claim_record(claimed_at=NOW.replace(tzinfo=None)),
    )
    for invalid in invalid_records:
        with pytest.raises(ApprovalClaimError) as error:
            _validate_claim(invalid)
        assert error.value.status_code == 422


def _sql_factory(*execute_results):
    session = MagicMock()
    session.execute.side_effect = execute_results
    factory = MagicMock()
    factory.return_value.__enter__.return_value = session
    return factory, session


def _selected(value):
    selected = MagicMock()
    selected.mappings.return_value.first.return_value = value
    return selected


def test_sql_claim_repository_round_trip_and_fail_closed_boundaries() -> None:
    record = _claim_record()
    factory, session = _sql_factory(SimpleNamespace(rowcount=1), _selected(record))
    saved, created = SqlAlchemyApprovalClaimRepository(factory).create_or_get(record)
    assert created is True
    assert saved == record
    session.commit.assert_called_once()

    get_factory, _ = _sql_factory(_selected(record))
    assert SqlAlchemyApprovalClaimRepository(get_factory).get(
        tenant_id=TENANT, approval_work_item_id=WORK_ID
    ) == record

    missing_factory, _ = _sql_factory(SimpleNamespace(rowcount=1), _selected(None))
    with pytest.raises(ApprovalClaimError) as missing:
        SqlAlchemyApprovalClaimRepository(missing_factory).create_or_get(record)
    assert missing.value.error_code == "wc.approval_claim_write_conflict"

    unavailable_factory, _ = _sql_factory(SQLAlchemyError("database down"))
    with pytest.raises(ApprovalClaimError) as unavailable:
        SqlAlchemyApprovalClaimRepository(unavailable_factory).get(
            tenant_id=TENANT, approval_work_item_id=WORK_ID
        )
    assert unavailable.value.error_code == "wc.approval_claim_unavailable"

    conflict_factory, _ = _sql_factory(
        IntegrityError("insert", {}, RuntimeError("unique"))
    )
    with pytest.raises(ApprovalClaimError) as conflict:
        SqlAlchemyApprovalClaimRepository(conflict_factory).create_or_get(record)
    assert conflict.value.error_code == "wc.approval_claim_conflict"


@pytest.mark.parametrize(
    ("item_overrides", "authority", "clock", "expected"),
    (
        ({"state": "APPROVED"}, Authority(), lambda: NOW, "wc.approval_claim_conflict"),
        (
            {"routing_mode": "LEGACY_TARGETS", "required_authority_role_ref": None},
            Authority(),
            lambda: NOW,
            "wc.approval_claim_not_required",
        ),
        (
            {"requester_subject_ref": "finance-a"},
            Authority(),
            lambda: NOW,
            "wc.approval_claim_authorization_denied",
        ),
    ),
)
def test_claim_service_rejects_ineligible_work_items(
    item_overrides, authority, clock, expected
) -> None:
    work_items = InMemoryApprovalWorkItemRepository()
    work_items.insert(_work_item(**item_overrides))
    service = ApprovalClaimService(
        work_items,
        InMemoryApprovalClaimRepository(),
        authorization_source=authority,
        clock=clock,
    )
    with pytest.raises(ApprovalClaimError) as error:
        service.claim(
            tenant_id=TENANT,
            approval_work_item_id=WORK_ID,
            claimed_by="finance-a",
            client_command_id="85300000-0000-4000-8000-000000000009",
        )
    assert error.value.error_code == expected


def test_claim_service_fails_closed_for_missing_item_and_oa_contract_drift() -> None:
    empty = ApprovalClaimService(
        InMemoryApprovalWorkItemRepository(),
        InMemoryApprovalClaimRepository(),
        authorization_source=Authority(),
    )
    with pytest.raises(ApprovalClaimError) as missing:
        empty.claim(
            tenant_id=TENANT,
            approval_work_item_id=WORK_ID,
            claimed_by="finance-a",
            client_command_id="85300000-0000-4000-8000-000000000010",
        )
    assert missing.value.status_code == 404

    class ContractAuthority:
        def __init__(self, result=None, error=None):
            self.result = result
            self.error = error

        def effective_authorization(self, *, tenant_id: str, subject_id: str):
            if self.error is not None:
                raise self.error
            return self.result

    valid = Authority().effective_authorization(
        tenant_id=TENANT, subject_id="finance-a"
    )
    cases = (
        (
            ContractAuthority({**valid, "active": False}),
            "wc.approval_claim_authorization_denied",
        ),
        (
            ContractAuthority(error=RuntimeError("oa down")),
            "wc.approval_claim_authorization_unavailable",
        ),
        (
            ContractAuthority({**valid, "tenant_id": "other"}),
            "wc.approval_claim_authorization_denied",
        ),
        (
            ContractAuthority({**valid, "roles": ["reader"]}),
            "wc.approval_claim_authorization_denied",
        ),
        (
            ContractAuthority({**valid, "revision_hash": "bad"}),
            "wc.approval_claim_authorization_denied",
        ),
    )
    for index, (authority, expected) in enumerate(cases, start=11):
        work_items = InMemoryApprovalWorkItemRepository()
        work_items.insert(_work_item())
        service = ApprovalClaimService(
            work_items,
            InMemoryApprovalClaimRepository(),
            authorization_source=authority,
            clock=lambda: NOW,
        )
        with pytest.raises(ApprovalClaimError) as error:
            service.claim(
                tenant_id=TENANT,
                approval_work_item_id=WORK_ID,
                claimed_by="finance-a",
                client_command_id=f"85300000-0000-4000-8000-{index:012d}",
            )
        assert error.value.error_code == expected


def test_claim_service_rejects_invalid_clock_after_authorization() -> None:
    work_items = InMemoryApprovalWorkItemRepository()
    work_items.insert(_work_item())
    clock_values = iter((NOW, NOW.replace(tzinfo=None)))
    service = ApprovalClaimService(
        work_items,
        InMemoryApprovalClaimRepository(),
        authorization_source=Authority(),
        clock=lambda: next(clock_values),
    )
    with pytest.raises(ApprovalClaimError) as error:
        service.claim(
            tenant_id=TENANT,
            approval_work_item_id=WORK_ID,
            claimed_by="finance-a",
            client_command_id="85300000-0000-4000-8000-000000000099",
        )
    assert error.value.error_code == "wc.approval_claim_unavailable"


def test_claim_service_accepts_prefixed_revision_and_rejects_auth_clock() -> None:
    class PrefixedAuthority:
        def effective_authorization(self, *, tenant_id: str, subject_id: str):
            return {
                "active": True,
                "tenant_id": tenant_id,
                "subject_id": subject_id,
                "scopes": ["approval:decide"],
                "roles": ["finance_approver"],
                "revision_hash": "sha256:" + "b" * 64,
            }

    work_items = InMemoryApprovalWorkItemRepository()
    work_items.insert(_work_item())
    service = ApprovalClaimService(
        work_items,
        InMemoryApprovalClaimRepository(),
        authorization_source=PrefixedAuthority(),
        clock=lambda: NOW,
    )
    saved = service.claim(
        tenant_id=TENANT,
        approval_work_item_id=WORK_ID,
        claimed_by="finance-a",
        client_command_id="85300000-0000-4000-8000-000000000100",
    )["claim"]
    assert saved["oa_decision_ref"] == "oa-authz:" + "b" * 64

    work_items = InMemoryApprovalWorkItemRepository()
    work_items.insert(_work_item())
    invalid_clock = ApprovalClaimService(
        work_items,
        InMemoryApprovalClaimRepository(),
        authorization_source=PrefixedAuthority(),
        clock=lambda: NOW.replace(tzinfo=None),
    )
    with pytest.raises(ApprovalClaimError) as error:
        invalid_clock.claim(
            tenant_id=TENANT,
            approval_work_item_id=WORK_ID,
            claimed_by="finance-a",
            client_command_id="85300000-0000-4000-8000-000000000101",
        )
    assert error.value.error_code == "wc.approval_claim_unavailable"


def test_pool_inbox_assignment_and_decision_require_fresh_role_and_claim() -> None:
    work_items, claims, authority, service = _runtime()
    claim = service.claim(
        tenant_id=TENANT,
        approval_work_item_id=WORK_ID,
        claimed_by="finance-a",
        client_command_id="85100000-0000-4000-8000-000000000004",
    )["claim"]
    inbox_a = ApprovalInboxService(
        work_items,
        authorization_source=authority,
        claim_source=claims,
        clock=lambda: NOW,
    ).list_pending(tenant_id=TENANT, subject_id="finance-a")
    inbox_b = ApprovalInboxService(
        work_items,
        authorization_source=authority,
        claim_source=claims,
        clock=lambda: NOW,
    ).list_pending(tenant_id=TENANT, subject_id="finance-b")
    assert inbox_a["gates"][0]["assignment"] == {
        "routing_mode": "AUTHORITY_ROLE_POOL",
        "required_role": "finance_approver",
        "claim_state": "CLAIMED",
        "claimed_by": "finance-a",
        "claimed_at": claim["claimed_at"],
    }
    assert inbox_b["gates"] == []

    decisions = ApprovalDecisionService(
        work_items,
        authorizer=ApprovalDecisionAuthorizer(
            authority, claim_source=claims, clock=lambda: NOW
        ),
        clock=lambda: NOW,
    )
    with pytest.raises(ApprovalDecisionAuthorizationError):
        decisions.decide(
            tenant_id=TENANT,
            approval_work_item_id=WORK_ID,
            decision="APPROVE",
            decided_by="finance-b",
        )
    authority.revoked.add("finance-a")
    with pytest.raises(ApprovalDecisionAuthorizationError):
        decisions.decide(
            tenant_id=TENANT,
            approval_work_item_id=WORK_ID,
            decision="APPROVE",
            decided_by="finance-a",
        )
    authority.revoked.clear()
    saved = decisions.decide(
        tenant_id=TENANT,
        approval_work_item_id=WORK_ID,
        decision="REJECT",
        decision_comment="증빙 보완이 필요합니다.",
        decided_by="finance-a",
    )
    assert saved["created"] is True


def test_rejected_item_is_terminal_and_resubmission_uses_a_new_claim_identity() -> None:
    work_items, claims, authority, service = _runtime()
    service.claim(
        tenant_id=TENANT,
        approval_work_item_id=WORK_ID,
        claimed_by="finance-a",
        client_command_id="85100000-0000-4000-8000-000000000005",
    )
    ApprovalDecisionService(
        work_items,
        authorizer=ApprovalDecisionAuthorizer(
            authority,
            claim_source=claims,
            clock=lambda: NOW,
        ),
        clock=lambda: NOW,
    ).decide(
        tenant_id=TENANT,
        approval_work_item_id=WORK_ID,
        decision="REJECT",
        decision_comment="영수증을 보완해 주세요.",
        decided_by="finance-a",
    )
    next_id = "85000000-0000-4000-8000-000000000002"
    work_items.insert(
        _work_item(
            approval_work_item_id=next_id,
            source_ref="eos.accounting-case:q5b-revision-2:stage:1",
            approval_target_ref="eos.scoped-approval-case:q5b-revision-2",
            approval_request_id="case-q5b-revision-2",
            protected_request_ref="eos.voucher-candidate:q5b-revision-2",
            resume_target_ref="eos.accounting-case:q5b-revision-2:stage:1",
        )
    )
    claimed = service.claim(
        tenant_id=TENANT,
        approval_work_item_id=next_id,
        claimed_by="finance-b",
        client_command_id="85100000-0000-4000-8000-000000000006",
    )
    assert claimed["created"] is True
    assert claimed["claim"]["approval_work_item_id"] == next_id


@pytest.mark.skipif(
    not os.getenv("NEX_WC_TEST_DATABASE_URL"),
    reason="NEX_WC_TEST_DATABASE_URL is required for protected PostgreSQL claim smoke",
)
def test_postgres_concurrent_claim_and_restart_projection() -> None:
    engine = create_engine(os.environ["NEX_WC_TEST_DATABASE_URL"], poolclass=NullPool)
    factory = sessionmaker(engine, expire_on_commit=False)
    work_id = "85000000-0000-4000-8000-000000000099"
    tenant = "tenant-q5b-pg"
    command_ids = (
        "85100000-0000-4000-8000-000000000091",
        "85100000-0000-4000-8000-000000000092",
    )
    try:
        work_items = SqlAlchemyApprovalWorkItemRepository(factory)
        work_items.insert(
            _work_item(
                tenant_id=tenant,
                approval_work_item_id=work_id,
                source_ref="eos.accounting-case:q5b-pg:stage:1",
                approval_target_ref="eos.scoped-approval-case:q5b-pg",
                approval_request_id="case-q5b-pg",
                protected_request_ref="eos.voucher-candidate:q5b-pg",
                resume_target_ref="eos.accounting-case:q5b-pg:stage:1",
            )
        )

        def attempt(index: int):
            service = ApprovalClaimService(
                SqlAlchemyApprovalWorkItemRepository(factory),
                SqlAlchemyApprovalClaimRepository(factory),
                authorization_source=Authority(),
                clock=lambda: NOW,
            )
            try:
                return service.claim(
                    tenant_id=tenant,
                    approval_work_item_id=work_id,
                    claimed_by=f"finance-{index}",
                    client_command_id=command_ids[index],
                )
            except ApprovalClaimError as exc:
                return exc.error_code

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(attempt, (0, 1)))
        assert len([value for value in results if isinstance(value, dict)]) == 1
        assert [value for value in results if isinstance(value, str)] == [
            "wc.approval_claim_conflict"
        ]
        restored = SqlAlchemyApprovalClaimRepository(factory).get(
            tenant_id=tenant, approval_work_item_id=work_id
        )
        assert restored is not None
        assert restored["claimed_by"] in {"finance-0", "finance-1"}
    finally:
        with engine.begin() as connection:
            connection.execute(
                text("DELETE FROM wc_approval_claim WHERE tenant_id = :tenant"),
                {"tenant": tenant},
            )
            connection.execute(
                text(
                    "DELETE FROM wc_approval_work_item WHERE tenant_id = :tenant"
                ),
                {"tenant": tenant},
            )
        engine.dispose()
