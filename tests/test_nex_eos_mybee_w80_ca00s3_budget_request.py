from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from nex_eos import (
    EOS_ACCOUNT_TABLE,
    EOS_BUDGET_BOOK_TABLE,
    EOS_BUDGET_REQUEST_LINE_TABLE,
    EOS_BUDGET_REQUEST_REVISION_TABLE,
    EOS_BUDGET_REQUEST_TABLE,
    EOS_LEGAL_ENTITY_TABLE,
    EOS_PROJECT_COMPANY_BINDING_TABLE,
    EOS_PROJECT_TABLE,
    BudgetRequestLineInput,
    BudgetRequestRevisionInput,
    EosBudgetRequestError,
    EosBudgetRequestService,
    SqlAlchemyEosBudgetRequestRepository,
    budget_request_api,
)
from nex_eos import budget_requests as budget_requests_module
from nex_eos.budget_request_api import register_budget_request_routes
from run_migrations import load_migrations
from sqlalchemy import create_engine, func, select, update
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

TENANT = "VO00"
COMPANY_ID = "a2000000-0000-4000-8000-000000000001"
MOTHER_ID = "a2000000-0000-4000-8000-000000000002"
CHILD_ID = "a2000000-0000-4000-8000-000000000003"
NVT_ID = "a2000000-0000-4000-8000-000000000004"
ACCOUNT_ID = "a2000000-0000-4000-8000-000000000005"
BOOK_ID = "a2000000-0000-4000-8000-000000000006"
REQUEST_ID = "a2000000-0000-4000-8000-000000000007"
REVISION_1 = "a2000000-0000-4000-8000-000000000008"
REVISION_2 = "a2000000-0000-4000-8000-000000000009"
NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
HASH_A = "sha256:" + "a" * 64


class AuthorizationSource:
    def __init__(self, scopes=None, *, active=True):
        self.scopes = scopes or ["finance:budget:request", "finance:budget:submit"]
        self.active = active

    def effective_authorization(self, *, tenant_id, subject_id):
        return {
            "active": self.active,
            "tenant_id": tenant_id,
            "subject_id": subject_id,
            "scopes": self.scopes,
            "revision_hash": "f" * 64,
        }


def _runtime(*, policy="CHILD_ONLY", authorization=None):
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    for table in (
        EOS_LEGAL_ENTITY_TABLE,
        EOS_ACCOUNT_TABLE,
        EOS_PROJECT_TABLE,
        EOS_PROJECT_COMPANY_BINDING_TABLE,
        EOS_BUDGET_BOOK_TABLE,
        EOS_BUDGET_REQUEST_TABLE,
        EOS_BUDGET_REQUEST_REVISION_TABLE,
        EOS_BUDGET_REQUEST_LINE_TABLE,
    ):
        table.create(engine)
    sessions = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    repository = SqlAlchemyEosBudgetRequestRepository(sessions)
    source = authorization or AuthorizationSource()
    runtime = SimpleNamespace(
        engine=engine,
        sessions=sessions,
        repository=repository,
        service=EosBudgetRequestService(
            repository=repository, authorization_source=source
        ),
    )
    _seed(runtime, policy=policy)
    return runtime


def _seed(runtime, *, policy) -> None:
    with runtime.sessions.begin() as session:
        session.execute(
            EOS_LEGAL_ENTITY_TABLE.insert().values(
                tenant_id=TENANT,
                company_id=COMPANY_ID,
                company_code="VO00",
                name="Budget Request Company",
                functional_currency="KRW",
                presentation_currency="KRW",
                business_timezone="Asia/Seoul",
                status="ACTIVE",
                effective_from=date(2026, 1, 1),
                version=1,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        session.execute(
            EOS_ACCOUNT_TABLE.insert().values(
                tenant_id=TENANT,
                account_id=ACCOUNT_ID,
                account_code="61010001",
                name="Employee welfare expense",
                category="EXPENSE",
                account_type="OPERATING_EXPENSE",
                status="ACTIVE",
                effective_from=date(2026, 1, 1),
                effective_until=None,
                version=1,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        for project_id, code, request_code, parent, nvt, depth in (
            (MOTHER_ID, "VO00O260001", "VO00R260001", None, NVT_ID, 1),
            (CHILD_ID, "VO00O260002", "VO00R260002", MOTHER_ID, None, 2),
        ):
            session.execute(
                EOS_PROJECT_TABLE.insert().values(
                    tenant_id=TENANT,
                    project_id=project_id,
                    project_code=code,
                    project_request_code=request_code,
                    purpose_type="O",
                    origin="APPROVED_APPLICATION",
                    approval_evidence_ref="eos.approval:project",
                    approval_evidence_hash=HASH_A,
                    project_owner_subject_id="employee-requester",
                    project_manager_subject_id="employee-manager",
                    agent_sync_state="IN_SYNC",
                    authorization_sync_state="IN_SYNC",
                    authorization_version=1,
                    name=code,
                    parent_project_id=parent,
                    nvt_project_id=nvt,
                    hierarchy_depth=depth,
                    status="ACTIVE",
                    start_date=date(2026, 1, 1),
                    end_date=date(2026, 12, 31),
                    currency="KRW",
                    version=1,
                    created_at=NOW,
                    updated_at=NOW,
                )
            )
            session.execute(
                EOS_PROJECT_COMPANY_BINDING_TABLE.insert().values(
                    tenant_id=TENANT,
                    binding_id=str(uuid.uuid4()),
                    project_id=project_id,
                    company_id=COMPANY_ID,
                    valid_from=date(2026, 1, 1),
                    valid_until=None,
                    approved_proof_hash=HASH_A,
                    state="APPROVED",
                    version=1,
                    created_at=NOW,
                    updated_at=NOW,
                )
            )
        session.execute(
            EOS_BUDGET_BOOK_TABLE.insert().values(
                tenant_id=TENANT,
                company_id=COMPANY_ID,
                budget_book_id=BOOK_ID,
                book_version=1,
                fiscal_year=2026,
                mother_project_id=MOTHER_ID,
                mother_project_code="VO00O260001",
                posting_policy=policy,
                effective_from=date(2026, 1, 1),
                effective_until=None,
                approved_by="employee-approver",
                approved_proof="eos.approval-proof:book",
                source_ref="approved-document:book",
                source_hash=HASH_A,
                book_hash=HASH_A,
                state="ACTIVE",
                business_operation_id=str(uuid.uuid4()),
                created_at=NOW,
            )
        )


def _line(
    *,
    target="CHILD_PROJECT",
    direction="INCREASE",
    project_code="VO00O260002",
    amount="1000.0000",
):
    return BudgetRequestLineInput(
        allocation_target=target,
        change_direction=direction,
        project_code=project_code,
        account_code="61010001",
        currency="KRW",
        amount=Decimal(amount),
    )


def _input(
    *,
    amendment="INITIAL",
    revision_id=REVISION_1,
    rationale="Initial governed Project budget",
    lines=None,
    policy=None,
    requester="employee-requester",
):
    return BudgetRequestRevisionInput(
        tenant_id=TENANT,
        request_id=REQUEST_ID,
        revision_id=revision_id,
        company_id=COMPANY_ID,
        budget_book_id=BOOK_ID,
        amendment_kind=amendment,
        requester_subject_id=requester,
        expected_book_version=1,
        effective_date=date(2026, 7, 1),
        rationale=rationale,
        lines=[_line()] if lines is None else lines,
        requested_posting_policy=policy,
        attachment_manifest=[
            {
                "object_ref": "s3://private/budget/request.pdf",
                "size": 123,
                "media_type": "application/pdf",
                "content_hash": HASH_A,
            }
        ],
    )


def _api_payload(value, **extra):
    return {
        "request_id": value.request_id,
        "revision_id": value.revision_id,
        "budget_book_id": value.budget_book_id,
        "amendment_kind": value.amendment_kind,
        "requester_subject_id": value.requester_subject_id,
        "expected_book_version": value.expected_book_version,
        "effective_date": value.effective_date.isoformat(),
        "rationale": value.rationale,
        "requested_posting_policy": value.requested_posting_policy,
        "attachment_manifest": list(value.attachment_manifest),
        "lines": [
            {
                "allocation_target": line.allocation_target,
                "change_direction": line.change_direction,
                "project_code": line.project_code,
                "account_code": line.account_code,
                "currency": line.currency,
                "amount": str(line.amount),
                "current_budget_id": line.current_budget_id,
                "expected_budget_version": line.expected_budget_version,
                "current_binding_id": line.current_binding_id,
                "expected_binding_version": line.expected_binding_version,
            }
            for line in value.lines
        ],
        **extra,
    }


def test_ca00s3_migration_and_openapi_contract() -> None:
    migration = next(
        item
        for item in load_migrations("nex-eos")
        if item.version == "2568_eos_budget_request_revision"
    )
    compact = " ".join(migration.sql.lower().split())
    for table in (
        "eos_budget_request",
        "eos_budget_request_revision",
        "eos_budget_request_line",
    ):
        assert f"create table if not exists {table}" in compact
    assert "budget request revisions and lines are immutable" in compact
    spec = yaml.safe_load(
        Path("contracts/openapi/nex-eos.openapi.yaml").read_text(encoding="utf-8")
    )
    assert (
        spec["paths"]["/internal/v2/finance/budget-requests"]["post"][
            "operationId"
        ]
        == "FINANCE.BUDGET_REQUEST.CREATE"
    )


def test_budget_request_create_revise_submit_replay_and_restart() -> None:
    runtime = _runtime()
    created = runtime.service.create_draft(_input())
    replay = runtime.service.create_draft(_input())
    revised = runtime.service.revise_draft(
        _input(revision_id=REVISION_2, rationale="Updated governed budget"),
        expected_version=1,
        expected_revision=1,
        actor_subject_id="employee-requester",
    )
    submitted = runtime.service.submit(
        tenant_id=TENANT,
        request_id=REQUEST_ID,
        requester_subject_id="employee-requester",
        expected_version=2,
        expected_revision=2,
        revision_hash=revised["current_revision"]["revision_hash"],
    )
    replayed_submit = runtime.service.submit(
        tenant_id=TENANT,
        request_id=REQUEST_ID,
        requester_subject_id="employee-requester",
        expected_version=2,
        expected_revision=2,
        revision_hash=revised["current_revision"]["revision_hash"],
    )
    restarted = EosBudgetRequestService(
        repository=SqlAlchemyEosBudgetRequestRepository(runtime.sessions),
        authorization_source=AuthorizationSource(),
    ).get(tenant_id=TENANT, request_id=REQUEST_ID)
    assert created == replay
    assert revised["current_revision_no"] == 2
    assert submitted["state"] == "SUBMITTED"
    assert replayed_submit["state"] == "SUBMITTED"
    assert restarted["current_revision"]["revision_hash"] == revised[
        "current_revision"
    ]["revision_hash"]
    assert len(runtime.service.list_for_owner(
        tenant_id=TENANT, requester_subject_id="employee-requester"
    )) == 1
    with runtime.sessions() as session:
        assert session.scalar(
            select(func.count()).select_from(EOS_BUDGET_REQUEST_REVISION_TABLE)
        ) == 2
        assert session.scalar(
            select(func.count()).select_from(EOS_BUDGET_REQUEST_LINE_TABLE)
        ) == 2
    runtime.engine.dispose()


def test_budget_request_policy_and_transfer_semantics() -> None:
    policy = _runtime()
    result = policy.service.create_draft(
        _input(
            amendment="POLICY_CHANGE",
            lines=[],
            policy="MOTHER_AND_CHILD",
        )
    )
    assert result["current_revision"]["requested_posting_policy"] == "MOTHER_AND_CHILD"
    policy.engine.dispose()

    transfer = _runtime()
    result = transfer.service.create_draft(
        _input(
            amendment="TRANSFER",
            lines=[
                _line(direction="DECREASE", amount="250.0000"),
                _line(direction="INCREASE", amount="250.0000"),
            ],
        )
    )
    assert len(result["current_revision"]["lines"]) == 2
    transfer.engine.dispose()


@pytest.mark.parametrize(
    ("runtime_policy", "value", "error"),
    [
        (
            "CHILD_ONLY",
            _input(
                lines=[
                    _line(
                        target="MOTHER_DIRECT",
                        project_code="VO00O260001",
                    )
                ]
            ),
            "CHILD_ONLY",
        ),
        (
            "CHILD_ONLY",
            _input(amendment="TRANSFER", lines=[_line(direction="INCREASE")]),
            "INCREASE and DECREASE",
        ),
        (
            "CHILD_ONLY",
            _input(
                amendment="POLICY_CHANGE",
                lines=[],
                policy="CHILD_ONLY",
            ),
            "different posting policy",
        ),
    ],
)
def test_budget_request_partition_and_amendment_guards(
    runtime_policy, value, error
) -> None:
    runtime = _runtime(policy=runtime_policy)
    with pytest.raises(EosBudgetRequestError, match=error):
        runtime.service.create_draft(value)
    runtime.engine.dispose()


def test_budget_request_owner_stale_and_authority_guards() -> None:
    denied = _runtime(authorization=AuthorizationSource(scopes=["finance:other"]))
    with pytest.raises(EosBudgetRequestError) as exc:
        denied.service.create_draft(_input())
    assert exc.value.status_code == 403
    denied.engine.dispose()

    runtime = _runtime()
    runtime.service.create_draft(_input())
    with pytest.raises(EosBudgetRequestError, match="Only the Budget requester"):
        runtime.service.revise_draft(
            _input(revision_id=REVISION_2),
            expected_version=1,
            expected_revision=1,
            actor_subject_id="employee-other",
        )
    with pytest.raises(EosBudgetRequestError, match="stale"):
        runtime.service.submit(
            tenant_id=TENANT,
            request_id=REQUEST_ID,
            requester_subject_id="employee-requester",
            expected_version=2,
            expected_revision=1,
            revision_hash=runtime.service.get(
                tenant_id=TENANT, request_id=REQUEST_ID
            )["current_revision"]["revision_hash"],
        )
    runtime.engine.dispose()


def test_budget_request_api_create_revise_submit_get_and_list(monkeypatch) -> None:
    runtime = _runtime()
    app = FastAPI()
    app.state.eos_budget_request_service = runtime.service
    register_budget_request_routes(app)
    monkeypatch.setattr(budget_request_api, "_admit", lambda *args, **kwargs: None)
    client = TestClient(app)
    headers = {"X-NeX-Tenant-Id": TENANT, "X-NeX-Company-Id": COMPANY_ID}

    response = client.post(
        "/internal/v2/finance/budget-requests",
        json=_api_payload(_input()),
        headers=headers,
    )
    assert response.status_code == 201
    created = response.json()
    response = client.post(
        f"/internal/v2/finance/budget-requests/{REQUEST_ID}/revisions",
        json=_api_payload(
            _input(revision_id=REVISION_2, rationale="API revision"),
            expected_version=1,
            expected_revision=1,
            actor_subject_id="employee-requester",
        ),
        headers=headers,
    )
    assert response.status_code == 200
    revised = response.json()
    response = client.post(
        f"/internal/v2/finance/budget-requests/{REQUEST_ID}/submit",
        json={
            "requester_subject_id": "employee-requester",
            "expected_version": 2,
            "expected_revision": 2,
            "revision_hash": revised["current_revision"]["revision_hash"],
        },
        headers=headers,
    )
    assert response.status_code == 200
    assert client.get(
        f"/internal/v2/finance/budget-requests/{REQUEST_ID}", headers=headers
    ).status_code == 200
    listed = client.get(
        "/internal/v2/finance/budget-requests",
        params={"requester_subject_id": "employee-requester"},
        headers=headers,
    )
    assert listed.status_code == 200
    assert len(listed.json()["items"]) == 1
    assert created["state"] == "DRAFT"
    runtime.engine.dispose()


def test_budget_request_identity_revision_and_submit_conflicts() -> None:
    runtime = _runtime()
    created = runtime.service.create_draft(_input())
    with pytest.raises(EosBudgetRequestError, match="other semantics"):
        runtime.service.create_draft(_input(rationale="Conflicting semantics"))
    assert runtime.service.revise_draft(
        _input(),
        expected_version=1,
        expected_revision=1,
        actor_subject_id="employee-requester",
    ) == created
    with pytest.raises(EosBudgetRequestError, match="revision is stale"):
        runtime.service.revise_draft(
            _input(revision_id=REVISION_2, rationale="Late revision"),
            expected_version=2,
            expected_revision=1,
            actor_subject_id="employee-requester",
        )
    with pytest.raises(EosBudgetRequestError, match="identity fields are immutable"):
        runtime.service.revise_draft(
            replace(
                _input(revision_id=REVISION_2),
                amendment_kind="INCREASE",
            ),
            expected_version=1,
            expected_revision=1,
            actor_subject_id="employee-requester",
        )
    submitted = runtime.service.submit(
        tenant_id=TENANT,
        request_id=REQUEST_ID,
        requester_subject_id="employee-requester",
        expected_version=1,
        expected_revision=1,
        revision_hash=created["current_revision"]["revision_hash"],
    )
    with pytest.raises(EosBudgetRequestError, match="submitted differently"):
        runtime.service.submit(
            tenant_id=TENANT,
            request_id=REQUEST_ID,
            requester_subject_id="employee-requester",
            expected_version=2,
            expected_revision=1,
            revision_hash="sha256:" + "b" * 64,
        )
    with pytest.raises(EosBudgetRequestError, match="reviewable"):
        runtime.service.revise_draft(
            _input(revision_id=REVISION_2),
            expected_version=submitted["version"],
            expected_revision=1,
            actor_subject_id="employee-requester",
        )
    with runtime.sessions.begin() as session:
        session.execute(
            update(EOS_BUDGET_REQUEST_TABLE)
            .where(EOS_BUDGET_REQUEST_TABLE.c.request_id == REQUEST_ID)
            .values(state="APPROVED")
        )
    with pytest.raises(EosBudgetRequestError, match="Only a DRAFT"):
        runtime.service.submit(
            tenant_id=TENANT,
            request_id=REQUEST_ID,
            requester_subject_id="employee-requester",
            expected_version=2,
            expected_revision=1,
            revision_hash=created["current_revision"]["revision_hash"],
        )
    with pytest.raises(EosBudgetRequestError, match="not found"):
        runtime.service.get(tenant_id=TENANT, request_id=str(uuid.uuid4()))
    runtime.engine.dispose()


def test_budget_request_book_policy_and_amount_semantic_guards() -> None:
    runtime = _runtime()
    cases = [
        (replace(_input(), budget_book_id=str(uuid.uuid4())), "Book revision"),
        (replace(_input(), effective_date=date(2027, 1, 1)), "outside"),
        (
            _input(policy="MOTHER_AND_CHILD"),
            "Only POLICY_CHANGE",
        ),
        (
            _input(lines=[]),
            "at least one line",
        ),
        (
            _input(
                amendment="POLICY_CHANGE",
                policy="MOTHER_AND_CHILD",
                lines=[_line()],
            ),
            "cannot contain amount lines",
        ),
        (
            _input(amendment="INCREASE", lines=[_line(direction="DECREASE")]),
            "only INCREASE",
        ),
        (
            _input(amendment="DECREASE", lines=[_line(direction="INCREASE")]),
            "only DECREASE",
        ),
        (
            _input(
                amendment="TRANSFER",
                lines=[
                    _line(direction="DECREASE", amount="100"),
                    _line(direction="INCREASE", amount="99"),
                ],
            ),
            "balance by currency",
        ),
    ]
    for value, message in cases:
        with pytest.raises(EosBudgetRequestError, match=message):
            runtime.service.create_draft(value)
    with runtime.sessions.begin() as session:
        session.execute(
            update(EOS_BUDGET_BOOK_TABLE)
            .where(EOS_BUDGET_BOOK_TABLE.c.budget_book_id == BOOK_ID)
            .values(state="CLOSED")
        )
    with pytest.raises(EosBudgetRequestError, match="ACTIVE Budget Book"):
        runtime.service.create_draft(_input())
    runtime.engine.dispose()


def test_budget_request_project_account_binding_and_revision_pair_guards() -> None:
    runtime = _runtime(policy="MOTHER_AND_CHILD")
    cases = [
        (
            _input(lines=[_line(project_code="VO00O269999")]),
            "Project was not found",
        ),
        (
            _input(
                lines=[
                    _line(
                        target="MOTHER_DIRECT",
                        project_code="VO00O260002",
                    )
                ]
            ),
            "annual Mother Project",
        ),
        (
            _input(
                lines=[
                    replace(
                        _line(),
                        account_code="99999999",
                    )
                ]
            ),
            "COA Account",
        ),
        (
            _input(
                lines=[
                    replace(
                        _line(),
                        current_budget_id=str(uuid.uuid4()),
                    )
                ]
            ),
            "identity and version",
        ),
    ]
    for value, message in cases:
        with pytest.raises(EosBudgetRequestError, match=message):
            runtime.service.create_draft(value)
    with runtime.sessions.begin() as session:
        session.execute(
            update(EOS_PROJECT_TABLE)
            .where(EOS_PROJECT_TABLE.c.project_id == CHILD_ID)
            .values(parent_project_id=NVT_ID)
        )
    with pytest.raises(EosBudgetRequestError, match="direct child"):
        runtime.service.create_draft(_input())
    with runtime.sessions.begin() as session:
        session.execute(
            update(EOS_PROJECT_TABLE)
            .where(EOS_PROJECT_TABLE.c.project_id == CHILD_ID)
            .values(parent_project_id=MOTHER_ID)
        )
        session.execute(
            update(EOS_PROJECT_COMPANY_BINDING_TABLE)
            .where(EOS_PROJECT_COMPANY_BINDING_TABLE.c.project_id == CHILD_ID)
            .values(state="REVOKED")
        )
    with pytest.raises(EosBudgetRequestError, match="Company binding"):
        runtime.service.create_draft(_input())
    runtime.engine.dispose()


@pytest.mark.parametrize(
    ("manifest", "message"),
    [
        ([{"object_ref": "missing-fields"}], "malformed"),
        (
            [
                {
                    "object_ref": "s3://private/same",
                    "size": 1,
                    "media_type": "text/plain",
                    "content_hash": HASH_A,
                },
                {
                    "object_ref": "s3://private/same",
                    "size": 2,
                    "media_type": "text/plain",
                    "content_hash": HASH_A,
                },
            ],
            "must be unique",
        ),
        (
            [
                {
                    "object_ref": "s3://private/bad-size",
                    "size": -1,
                    "media_type": "text/plain",
                    "content_hash": HASH_A,
                }
            ],
            "non-negative",
        ),
    ],
)
def test_budget_request_attachment_guards(manifest, message) -> None:
    runtime = _runtime()
    with pytest.raises(EosBudgetRequestError, match=message):
        runtime.service.create_draft(replace(_input(), attachment_manifest=manifest))
    runtime.engine.dispose()


def test_budget_request_authority_and_helper_fail_closed_paths() -> None:
    inactive = _runtime(authorization=AuthorizationSource(active=False))
    with pytest.raises(EosBudgetRequestError, match="inactive"):
        inactive.service.create_draft(_input())
    inactive.engine.dispose()

    class BrokenAuthorization:
        def effective_authorization(self, **kwargs):
            raise RuntimeError("OA unavailable")

    unavailable = _runtime(authorization=BrokenAuthorization())
    with pytest.raises(EosBudgetRequestError) as exc:
        unavailable.service.create_draft(_input())
    assert exc.value.status_code == 503
    unavailable.engine.dispose()

    helper_cases = [
        lambda: budget_requests_module._instant(
            datetime(2026, 1, 1, tzinfo=UTC).replace(tzinfo=None)
        ),
        lambda: budget_requests_module._date("effective", datetime.now(UTC)),
        lambda: budget_requests_module._money("amount", True),
        lambda: budget_requests_module._money("amount", "bad"),
        lambda: budget_requests_module._money("amount", 0),
        lambda: budget_requests_module._positive_int("version", False),
        lambda: budget_requests_module._uuid("identity", 1),
        lambda: budget_requests_module._uuid("identity", "bad"),
        lambda: budget_requests_module._pattern(
            "project_code", "bad", budget_requests_module._PROJECT_CODE
        ),
        lambda: budget_requests_module._text("rationale", " bad", 20),
        lambda: budget_requests_module._choice("state", "BAD", frozenset({"GOOD"})),
        lambda: budget_requests_module._hash_ref("hash", "bad"),
    ]
    for helper in helper_cases:
        with pytest.raises(EosBudgetRequestError):
            helper()


def test_budget_request_api_fail_closed_boundaries(monkeypatch) -> None:
    runtime = _runtime()
    app = FastAPI()
    app.state.eos_budget_request_service = runtime.service
    register_budget_request_routes(app)
    client = TestClient(app)
    headers = {"X-NeX-Tenant-Id": TENANT, "X-NeX-Company-Id": COMPANY_ID}

    monkeypatch.setattr(
        budget_request_api,
        "_admit",
        lambda *args, **kwargs: JSONResponse({"error": "denied"}, status_code=401),
    )
    assert client.post(
        "/internal/v2/finance/budget-requests",
        json=_api_payload(_input()),
        headers=headers,
    ).status_code == 401
    assert client.get(
        f"/internal/v2/finance/budget-requests/{REQUEST_ID}", headers=headers
    ).status_code == 401
    assert client.post(
        f"/internal/v2/finance/budget-requests/{REQUEST_ID}/revisions",
        json=_api_payload(_input()),
        headers=headers,
    ).status_code == 401
    assert client.post(
        f"/internal/v2/finance/budget-requests/{REQUEST_ID}/submit",
        json={},
        headers=headers,
    ).status_code == 401
    assert client.get(
        "/internal/v2/finance/budget-requests",
        params={"requester_subject_id": "employee-requester"},
        headers=headers,
    ).status_code == 401

    monkeypatch.setattr(budget_request_api, "_admit", lambda *args, **kwargs: None)
    malformed = _api_payload(_input())
    malformed["lines"][0]["amount"] = "not-a-number"
    assert client.post(
        "/internal/v2/finance/budget-requests", json=malformed, headers=headers
    ).status_code == 422
    assert client.post(
        f"/internal/v2/finance/budget-requests/{REQUEST_ID}/revisions",
        json={**_api_payload(_input()), "request_id": str(uuid.uuid4())},
        headers=headers,
    ).status_code == 422
    assert client.post(
        f"/internal/v2/finance/budget-requests/{REQUEST_ID}/revisions",
        json={
            **_api_payload(_input()),
            "expected_version": 0,
            "expected_revision": 1,
            "actor_subject_id": "employee-requester",
        },
        headers=headers,
    ).status_code == 422
    assert client.post(
        f"/internal/v2/finance/budget-requests/{REQUEST_ID}/submit",
        json={"requester_subject_id": "employee-requester", "expected_version": 0},
        headers=headers,
    ).status_code == 422
    assert client.get(
        f"/internal/v2/finance/budget-requests/{uuid.uuid4()}", headers=headers
    ).status_code == 404

    missing = FastAPI()
    register_budget_request_routes(missing)
    missing_client = TestClient(missing)
    monkeypatch.setattr(budget_request_api, "_admit", lambda *args, **kwargs: None)
    assert missing_client.post(
        "/internal/v2/finance/budget-requests",
        json=_api_payload(_input()),
        headers=headers,
    ).status_code == 503
    assert missing_client.post(
        f"/internal/v2/finance/budget-requests/{REQUEST_ID}/revisions",
        json=_api_payload(_input()),
        headers=headers,
    ).status_code == 503
    assert missing_client.post(
        f"/internal/v2/finance/budget-requests/{REQUEST_ID}/submit",
        json={},
        headers=headers,
    ).status_code == 503
    assert missing_client.get(
        f"/internal/v2/finance/budget-requests/{REQUEST_ID}", headers=headers
    ).status_code == 503
    assert missing_client.get(
        "/internal/v2/finance/budget-requests",
        params={"requester_subject_id": "employee-requester"},
        headers=headers,
    ).status_code == 503
    runtime.engine.dispose()


def test_budget_request_api_list_error_and_admission_options(monkeypatch) -> None:
    class FailingListService:
        def list_for_owner(self, **kwargs):
            raise EosBudgetRequestError(
                "EOS_BUDGET_REQUEST_UNAVAILABLE",
                "list unavailable",
                status_code=503,
                retryable=True,
            )

    app = FastAPI()
    app.state.eos_budget_request_service = FailingListService()
    register_budget_request_routes(app)
    monkeypatch.setattr(budget_request_api, "_admit", lambda *args, **kwargs: None)
    response = TestClient(app).get(
        "/internal/v2/finance/budget-requests",
        params={"requester_subject_id": "employee-requester"},
        headers={"X-NeX-Tenant-Id": TENANT},
    )
    assert response.status_code == 503
    with pytest.raises(EosBudgetRequestError):
        budget_request_api._text("actor", "")

    calls = []

    def fake_admission(request, authorization, **options):
        calls.append((authorization, options))

    monkeypatch.undo()
    monkeypatch.setattr(
        budget_request_api, "admit_service_token_from_request", fake_admission
    )
    request = SimpleNamespace()
    assert budget_request_api._admit(request, "Bearer read") is None
    assert budget_request_api._admit(request, "Bearer write", write=True) is None
    assert "route_class" not in calls[0][1]
    assert calls[1][1]["route_class"] == "WRITE"
