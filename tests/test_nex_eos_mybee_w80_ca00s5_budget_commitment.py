from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from nex_eos import (
    EOS_BUDGET_BOOK_TABLE,
    EOS_PROJECT_BUDGET_BINDING_TABLE,
    EOS_PROJECT_TABLE,
    BudgetCommitmentReserveInput,
    BudgetCommitmentTransitionInput,
    EosBudgetCommitmentError,
    EosBudgetCommitmentService,
    SqlAlchemyEosBusinessTransactionCoordinator,
)
from nex_eos.budget_commitment_api import register_budget_commitment_routes
from nex_eos.budget_commitments import (
    _CURRENCY,
    _aware_time,
    _database_time,
    _from_domain,
    _money,
    _optional_time,
    _pattern,
    _positive_int,
    _projection,
    _reserve_command,
    _scoped,
    _uuid,
)
from sqlalchemy import update
from sqlalchemy.exc import SQLAlchemyError
from test_nex_eos_mybee_w80_ca00s4_budget_approval import (
    BOOK,
    COMPANY,
    PROOF,
    REQUEST,
    TENANT,
    _prepare_submitted,
    _proof,
    _request_approval,
    _runtime,
)

NOW = datetime(2026, 12, 11, 16, 0, tzinfo=UTC)
HASH = "sha256:" + "c" * 64


def _service_runtime():
    runtime = _runtime()
    runtime.source.scopes.extend(["finance:budget:control", "finance:budget:read"])
    _prepare_submitted(runtime)
    approval = _request_approval(runtime)
    runtime.approval_service._load_approval = lambda *_args: _proof(approval)
    activated = runtime.approval_service.finalize(
        tenant_id=TENANT,
        request_id=REQUEST,
        revision_no=1,
        approval_proof_id=PROOF,
    )
    service = EosBudgetCommitmentService(
        runtime.sessions,
        coordinator=SqlAlchemyEosBusinessTransactionCoordinator(
            runtime.sessions, clock=lambda: NOW
        ),
        authorization_source=runtime.source,
        clock=lambda: NOW,
    )
    return runtime, service, activated


def _reserve_input(activated, **overrides):
    budget = activated["result"]["budgets"][0]
    binding = activated["result"]["bindings"][0]
    values = {
        "tenant_id": TENANT,
        "commitment_id": str(uuid.uuid4()),
        "company_id": COMPANY,
        "budget_book_id": BOOK,
        "expected_book_version": 1,
        "budget_id": budget["budget_id"],
        "expected_budget_version": budget["budget_version"],
        "binding_id": binding["binding_id"],
        "expected_binding_version": binding["binding_version"],
        "project_code": "VO00O260002",
        "account_code": "61010001",
        "currency": "KRW",
        "amount": Decimal("400.0000"),
        "source_kind": "VOUCHER_CANDIDATE",
        "source_ref": f"voucher:{uuid.uuid4()}",
        "source_hash": HASH,
        "requester_subject_id": "employee-requester",
        "business_operation_id": str(uuid.uuid4()),
        "idempotency_key": f"budget-reserve-{uuid.uuid4()}",
        "expires_at": NOW + timedelta(hours=1),
    }
    values.update(overrides)
    return BudgetCommitmentReserveInput(**values)


def _transition(commitment_id, *, version, action, amount=None):
    return BudgetCommitmentTransitionInput(
        tenant_id=TENANT,
        commitment_id=commitment_id,
        expected_version=version,
        actor_subject_id="employee-requester",
        business_operation_id=str(uuid.uuid4()),
        idempotency_key=f"budget-{action.lower()}-{uuid.uuid4()}",
        amount=amount,
    )


def test_reserve_commit_partial_and_full_consumption_with_replay() -> None:
    runtime, service, activated = _service_runtime()
    value = _reserve_input(activated)
    reserved = service.reserve(value)
    replay = service.reserve(value)
    assert reserved["idempotency_disposition"] == "CREATED"
    assert replay["idempotency_disposition"] == "REPLAYED"
    assert reserved["result"]["commitment"]["remaining_amount"] == "400.0000"

    committed = service.commit(
        _transition(value.commitment_id, version=1, action="COMMIT")
    )
    partial = service.consume(
        _transition(
            value.commitment_id,
            version=2,
            action="CONSUME",
            amount=Decimal("125.0000"),
        )
    )
    consumed = service.consume(
        _transition(
            value.commitment_id,
            version=3,
            action="CONSUME",
            amount=Decimal("275.0000"),
        )
    )
    assert committed["result"]["commitment"]["state"] == "COMMITTED"
    assert partial["result"]["commitment"]["state"] == "COMMITTED"
    assert partial["result"]["commitment"]["remaining_amount"] == "275.0000"
    assert consumed["result"]["commitment"]["state"] == "CONSUMED"
    assert service.get(
        tenant_id=TENANT,
        commitment_id=value.commitment_id,
        subject_id="employee-requester",
    )["version"] == 4
    runtime.engine.dispose()


def test_release_and_expiry_return_only_unused_capacity() -> None:
    runtime, service, activated = _service_runtime()
    first = _reserve_input(activated, amount=Decimal("600.0000"))
    service.reserve(first)
    service.commit(_transition(first.commitment_id, version=1, action="COMMIT"))
    service.consume(
        _transition(
            first.commitment_id,
            version=2,
            action="CONSUME",
            amount=Decimal("250.0000"),
        )
    )
    released = service.release(
        _transition(first.commitment_id, version=3, action="RELEASE")
    )
    assert released["result"]["commitment"]["state"] == "RELEASED"

    second = _reserve_input(activated, amount=Decimal("750.0000"))
    service.reserve(second)
    service._clock = lambda: NOW + timedelta(hours=2)
    expired = service.expire(
        _transition(second.commitment_id, version=1, action="EXPIRE")
    )
    assert expired["result"]["commitment"]["state"] == "EXPIRED"
    runtime.engine.dispose()


def test_capacity_identity_and_state_guards_fail_closed() -> None:
    runtime, service, activated = _service_runtime()
    first = _reserve_input(activated, amount=Decimal("700.0000"))
    service.reserve(first)
    with pytest.raises(EosBudgetCommitmentError, match="exceeds"):
        service.reserve(_reserve_input(activated, amount=Decimal("300.0001")))
    with pytest.raises(EosBudgetCommitmentError, match="latest Budget"):
        service.reserve(_reserve_input(activated, expected_budget_version=2))
    with pytest.raises(EosBudgetCommitmentError, match="Book revision"):
        service.reserve(_reserve_input(activated, expected_book_version=2))
    with pytest.raises(EosBudgetCommitmentError, match="binding"):
        service.reserve(_reserve_input(activated, expected_binding_version=2))
    with pytest.raises(EosBudgetCommitmentError, match="stale"):
        service.commit(_transition(first.commitment_id, version=2, action="COMMIT"))
    service.commit(_transition(first.commitment_id, version=1, action="COMMIT"))
    with pytest.raises(EosBudgetCommitmentError, match="RESERVED"):
        service.commit(_transition(first.commitment_id, version=2, action="COMMIT"))
    with pytest.raises(EosBudgetCommitmentError, match="exceeds"):
        service.consume(
            _transition(
                first.commitment_id,
                version=2,
                action="CONSUME",
                amount=Decimal("700.0001"),
            )
        )
    with runtime.sessions.begin() as session:
        session.execute(
            update(EOS_PROJECT_BUDGET_BINDING_TABLE)
            .where(
                EOS_PROJECT_BUDGET_BINDING_TABLE.c.tenant_id == TENANT,
                EOS_PROJECT_BUDGET_BINDING_TABLE.c.binding_id == first.binding_id,
            )
            .values(allocation_limit_amount=Decimal("800.0000"))
        )
    with pytest.raises(EosBudgetCommitmentError, match="binding authority"):
        service.reserve(_reserve_input(activated, amount=Decimal("100.0001")))
    runtime.engine.dispose()


def test_expiry_source_policy_authority_and_missing_guards() -> None:
    runtime, service, activated = _service_runtime()
    value = _reserve_input(activated)
    service.reserve(value)
    with pytest.raises(EosBudgetCommitmentError, match="not reached"):
        service.expire(_transition(value.commitment_id, version=1, action="EXPIRE"))
    with pytest.raises(EosBudgetCommitmentError, match="already bound"):
        service.reserve(
            _reserve_input(
                activated,
                source_kind=value.source_kind,
                source_ref=value.source_ref,
            )
        )
    with pytest.raises(EosBudgetCommitmentError, match="drifted"):
        service.reserve(_reserve_input(activated, project_code="VO00O260001"))
    runtime.source.active = False
    with pytest.raises(EosBudgetCommitmentError) as denied:
        service.get(
            tenant_id=TENANT,
            commitment_id=value.commitment_id,
            subject_id="employee-requester",
        )
    assert denied.value.status_code == 403
    runtime.source.active = True
    with pytest.raises(EosBudgetCommitmentError) as missing:
        service.get(
            tenant_id=TENANT,
            commitment_id=str(uuid.uuid4()),
            subject_id="employee-requester",
        )
    assert missing.value.status_code == 404
    runtime.engine.dispose()


def test_missing_authorities_partition_and_identity_drift_are_rejected() -> None:
    runtime, service, activated = _service_runtime()
    with pytest.raises(EosBudgetCommitmentError, match="Project"):
        service.reserve(_reserve_input(activated, project_code="VO00O269999"))
    with pytest.raises(EosBudgetCommitmentError, match="Account"):
        service.reserve(_reserve_input(activated, account_code="99999999"))
    with runtime.sessions.begin() as session:
        session.execute(
            update(EOS_PROJECT_TABLE)
            .where(
                EOS_PROJECT_TABLE.c.tenant_id == TENANT,
                EOS_PROJECT_TABLE.c.project_code == "VO00O260002",
            )
            .values(parent_project_id=str(uuid.uuid4()))
        )
    with pytest.raises(EosBudgetCommitmentError, match="outside"):
        service.reserve(_reserve_input(activated))
    runtime.engine.dispose()


def test_mother_direct_requires_policy_and_existing_identity_is_immutable() -> None:
    runtime, service, activated = _service_runtime()
    original = _reserve_input(activated)
    service.reserve(original)
    changed = _reserve_input(
        activated,
        commitment_id=original.commitment_id,
        source_ref="voucher:changed",
    )
    with pytest.raises(EosBudgetCommitmentError, match="different semantics"):
        service.reserve(changed)
    with runtime.sessions.begin() as session:
        session.execute(
            update(EOS_PROJECT_BUDGET_BINDING_TABLE)
            .where(
                EOS_PROJECT_BUDGET_BINDING_TABLE.c.tenant_id == TENANT,
                EOS_PROJECT_BUDGET_BINDING_TABLE.c.binding_id == original.binding_id,
            )
            .values(
                project_id="b4000000-0000-4000-8000-000000000002",
                project_code="VO00O260001",
            )
        )
    with pytest.raises(EosBudgetCommitmentError, match="CHILD_ONLY"):
        service.reserve(_reserve_input(activated, project_code="VO00O260001"))
    runtime.engine.dispose()


def test_mother_direct_is_admitted_only_after_explicit_book_policy() -> None:
    runtime, service, activated = _service_runtime()
    budget = activated["result"]["budgets"][0]
    binding = activated["result"]["bindings"][0]
    with runtime.sessions.begin() as session:
        session.execute(
            update(EOS_PROJECT_BUDGET_BINDING_TABLE)
            .where(
                EOS_PROJECT_BUDGET_BINDING_TABLE.c.tenant_id == TENANT,
                EOS_PROJECT_BUDGET_BINDING_TABLE.c.binding_id == binding["binding_id"],
            )
            .values(
                project_id="b4000000-0000-4000-8000-000000000002",
                project_code="VO00O260001",
            )
        )
        session.execute(
            update(EOS_BUDGET_BOOK_TABLE)
            .where(
                EOS_BUDGET_BOOK_TABLE.c.tenant_id == TENANT,
                EOS_BUDGET_BOOK_TABLE.c.budget_book_id == BOOK,
            )
            .values(posting_policy="MOTHER_AND_CHILD")
        )
    result = service.reserve(
        _reserve_input(
            activated,
            budget_id=budget["budget_id"],
            binding_id=binding["binding_id"],
            project_code="VO00O260001",
        )
    )
    assert result["result"]["commitment"]["project_code"] == "VO00O260001"
    runtime.engine.dispose()


def test_malformed_commands_and_expired_commit_are_rejected() -> None:
    runtime, service, activated = _service_runtime()
    with pytest.raises(EosBudgetCommitmentError):
        service.reserve(_reserve_input(activated, amount=Decimal(0)))
    with pytest.raises(EosBudgetCommitmentError):
        service.reserve(_reserve_input(activated, expires_at=NOW - timedelta(seconds=1)))
    value = _reserve_input(activated)
    service.reserve(value)
    service._clock = lambda: NOW + timedelta(hours=2)
    with pytest.raises(EosBudgetCommitmentError, match="Expired"):
        service.commit(_transition(value.commitment_id, version=1, action="COMMIT"))
    with pytest.raises(EosBudgetCommitmentError, match="amount"):
        service.release(
            _transition(
                value.commitment_id,
                version=1,
                action="RELEASE",
                amount=Decimal(1),
            )
        )
    runtime.engine.dispose()


def test_transition_terminal_and_missing_state_guards() -> None:
    runtime, service, activated = _service_runtime()
    missing = str(uuid.uuid4())
    with pytest.raises(EosBudgetCommitmentError) as absent:
        service.commit(_transition(missing, version=1, action="COMMIT"))
    assert absent.value.status_code == 404
    value = _reserve_input(activated, expires_at=None)
    service.reserve(value)
    with pytest.raises(EosBudgetCommitmentError, match="expiring"):
        service.expire(_transition(value.commitment_id, version=1, action="EXPIRE"))
    with pytest.raises(EosBudgetCommitmentError, match="COMMITTED"):
        service.consume(
            _transition(
                value.commitment_id,
                version=1,
                action="CONSUME",
                amount=Decimal(1),
            )
        )
    service.release(_transition(value.commitment_id, version=1, action="RELEASE"))
    with pytest.raises(EosBudgetCommitmentError, match="outstanding"):
        service.release(_transition(value.commitment_id, version=2, action="RELEASE"))
    runtime.engine.dispose()


def test_transaction_persistence_and_validation_helpers_fail_closed() -> None:
    runtime, _service, activated = _service_runtime()

    class NoSessionCoordinator:
        def execute(self, _request, mutation):
            return mutation(None)

    transactionless = EosBudgetCommitmentService(
        runtime.sessions,
        coordinator=NoSessionCoordinator(),
        authorization_source=runtime.source,
    )
    with pytest.raises(EosBudgetCommitmentError, match="transaction"):
        transactionless.reserve(_reserve_input(activated))
    with pytest.raises(EosBudgetCommitmentError, match="transaction"):
        transactionless.commit(
            _transition(str(uuid.uuid4()), version=1, action="COMMIT")
        )

    class BrokenContext:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, *_args):
            raise SQLAlchemyError("offline")

    unavailable = EosBudgetCommitmentService(
        lambda: BrokenContext(),
        coordinator=NoSessionCoordinator(),
        authorization_source=runtime.source,
    )
    with pytest.raises(EosBudgetCommitmentError) as persistence:
        unavailable.get(
            tenant_id=TENANT,
            commitment_id=str(uuid.uuid4()),
            subject_id="employee-requester",
        )
    assert persistence.value.status_code == 503

    with pytest.raises(EosBudgetCommitmentError):
        _positive_int("version", True)
    with pytest.raises(EosBudgetCommitmentError):
        _scoped("scope", "bad value")
    with pytest.raises(EosBudgetCommitmentError):
        _uuid("identity", 1)
    with pytest.raises(EosBudgetCommitmentError):
        _uuid("identity", "bad")
    with pytest.raises(EosBudgetCommitmentError):
        _optional_time(1)
    with pytest.raises(EosBudgetCommitmentError):
        _optional_time("bad")
    with pytest.raises(EosBudgetCommitmentError):
        _database_time("bad")
    with pytest.raises(EosBudgetCommitmentError):
        _money("amount", "bad")
    with pytest.raises(EosBudgetCommitmentError):
        _pattern("currency", "krw", _CURRENCY)
    with pytest.raises(EosBudgetCommitmentError):
        _aware_time(NOW.replace(tzinfo=None))
    assert _optional_time(None) is None
    assert _database_time(None) is None
    assert _projection(
        {
            "commitment_id": uuid.UUID(int=1),
            "authorized_amount": Decimal("2.0000"),
            "consumed_amount": Decimal("1.0000"),
        }
    )["commitment_id"] == str(uuid.UUID(int=1))
    generic = _from_domain(RuntimeError("conflict"))
    assert generic.status_code == 409
    runtime.engine.dispose()


def test_internal_replay_and_unrelated_binding_capacity_branches() -> None:
    runtime, service, activated = _service_runtime()
    value = _reserve_input(activated)
    created = service.reserve(value)
    command = _reserve_command(value)
    with runtime.sessions() as session:
        existing = service._reserve_in_session(
            session,
            command=command,
            semantic_hash=created["payload_hash"],
            authorization_revision="f" * 64,
        )
    assert str(existing["commitment_id"]) == value.commitment_id

    class Rows:
        def mappings(self):
            return [
                {
                    "binding_id": str(uuid.uuid4()),
                    "authorized_amount": Decimal("10.0000"),
                    "consumed_amount": Decimal(0),
                    "state": "RESERVED",
                }
            ]

    class Session:
        def execute(self, _statement):
            return Rows()

    service._require_available_capacity(
        Session(),
        command={
            "tenant_id": TENANT,
            "company_id": COMPANY,
            "budget_id": str(uuid.uuid4()),
            "binding_id": str(uuid.uuid4()),
        },
        budget={"approved_functional_amount": Decimal("100.0000")},
        binding={"allocation_limit_amount": Decimal("10.0000")},
        amount=Decimal("1.0000"),
    )
    runtime.engine.dispose()


def test_budget_commitment_api_routes_and_fail_closed(monkeypatch) -> None:
    class Service:
        def reserve(self, value):
            return {"idempotency_disposition": "CREATED", "commitment_id": value.commitment_id}

        def commit(self, value):
            return {"action": "commit", "version": value.expected_version}

        release = commit
        expire = commit
        consume = commit

        def get(self, **kwargs):
            return kwargs

    from nex_eos import budget_commitment_api

    app = FastAPI()
    app.state.eos_budget_commitment_service = Service()
    register_budget_commitment_routes(app)
    monkeypatch.setattr(budget_commitment_api, "_admit", lambda *args, **kwargs: None)
    client = TestClient(app)
    headers = {"X-NeX-Tenant-Id": TENANT, "X-NeX-Company-Id": COMPANY}
    commitment_id = str(uuid.uuid4())
    payload = {
        "commitment_id": commitment_id,
        "budget_book_id": BOOK,
        "expected_book_version": 1,
        "budget_id": str(uuid.uuid4()),
        "expected_budget_version": 1,
        "binding_id": str(uuid.uuid4()),
        "expected_binding_version": 1,
        "project_code": "VO00O260002",
        "account_code": "61010001",
        "currency": "KRW",
        "amount": "10.0000",
        "source_kind": "VOUCHER_CANDIDATE",
        "source_ref": "voucher:test",
        "source_hash": HASH,
        "requester_subject_id": "employee-requester",
        "business_operation_id": str(uuid.uuid4()),
        "idempotency_key": "reserve-api-test",
        "expires_at": NOW.isoformat(),
    }
    assert client.post(
        "/internal/v2/finance/budget-commitments/reserve", json=payload, headers=headers
    ).status_code == 201
    transition = {
        "expected_version": 1,
        "actor_subject_id": "employee-requester",
        "business_operation_id": str(uuid.uuid4()),
        "idempotency_key": "commit-api-test",
    }
    assert client.post(
        f"/internal/v2/finance/budget-commitments/{commitment_id}/commit",
        json=transition,
        headers=headers,
    ).json()["action"] == "commit"
    for action in ("release", "expire", "consume"):
        body = dict(transition)
        body["business_operation_id"] = str(uuid.uuid4())
        body["idempotency_key"] = f"{action}-api-test"
        if action == "consume":
            body["amount"] = "1.0000"
        assert client.post(
            f"/internal/v2/finance/budget-commitments/{commitment_id}/{action}",
            json=body,
            headers=headers,
        ).status_code == 200
    assert client.get(
        f"/internal/v2/finance/budget-commitments/{commitment_id}",
        params={"subject_id": "employee-requester"},
        headers=headers,
    ).status_code == 200
    assert client.post(
        "/internal/v2/finance/budget-commitments/reserve", json={}, headers=headers
    ).status_code == 422
    assert client.post(
        f"/internal/v2/finance/budget-commitments/{commitment_id}/commit",
        json={},
        headers=headers,
    ).status_code == 422
    del app.state.eos_budget_commitment_service
    assert client.post(
        "/internal/v2/finance/budget-commitments/reserve", json=payload, headers=headers
    ).status_code == 503
    assert client.post(
        f"/internal/v2/finance/budget-commitments/{commitment_id}/commit",
        json=transition,
        headers=headers,
    ).status_code == 503
    assert client.get(
        f"/internal/v2/finance/budget-commitments/{commitment_id}",
        params={"subject_id": "employee-requester"},
        headers=headers,
    ).status_code == 503


def test_budget_commitment_api_typed_failures_and_admission(monkeypatch) -> None:
    class FailingService:
        def reserve(self, _value):
            raise EosBudgetCommitmentError("DENIED", "denied", status_code=403)

        def commit(self, _value):
            raise EosBudgetCommitmentError("CONFLICT", "conflict", status_code=409)

        release = commit
        expire = commit
        consume = commit

        def get(self, **_kwargs):
            raise EosBudgetCommitmentError("MISSING", "missing", status_code=404)

    from nex_eos import budget_commitment_api

    app = FastAPI()
    app.state.eos_budget_commitment_service = FailingService()
    register_budget_commitment_routes(app)
    monkeypatch.setattr(budget_commitment_api, "_admit", lambda *args, **kwargs: None)
    client = TestClient(app)
    headers = {"X-NeX-Tenant-Id": TENANT, "X-NeX-Company-Id": COMPANY}
    commitment_id = str(uuid.uuid4())
    payload = {
        "commitment_id": commitment_id,
        "budget_book_id": BOOK,
        "expected_book_version": 1,
        "budget_id": str(uuid.uuid4()),
        "expected_budget_version": 1,
        "binding_id": str(uuid.uuid4()),
        "expected_binding_version": 1,
        "project_code": "VO00O260002",
        "account_code": "61010001",
        "currency": "KRW",
        "amount": "1.0000",
        "source_kind": "VOUCHER_CANDIDATE",
        "source_ref": "voucher:denied",
        "source_hash": HASH,
        "requester_subject_id": "employee-requester",
        "business_operation_id": str(uuid.uuid4()),
        "idempotency_key": "reserve-denied",
        "expires_at": None,
    }
    assert client.post(
        "/internal/v2/finance/budget-commitments/reserve", json=payload, headers=headers
    ).status_code == 403
    transition = {
        "expected_version": 1,
        "actor_subject_id": "employee-requester",
        "business_operation_id": str(uuid.uuid4()),
        "idempotency_key": "transition-conflict",
    }
    assert client.post(
        f"/internal/v2/finance/budget-commitments/{commitment_id}/commit",
        json=transition,
        headers=headers,
    ).status_code == 409
    assert client.get(
        f"/internal/v2/finance/budget-commitments/{commitment_id}",
        params={"subject_id": "employee-requester"},
        headers=headers,
    ).status_code == 404

    denied_response = JSONResponse({"denied": True}, status_code=401)
    monkeypatch.setattr(
        budget_commitment_api, "_admit", lambda *args, **kwargs: denied_response
    )
    assert client.post(
        "/internal/v2/finance/budget-commitments/reserve", json=payload, headers=headers
    ).status_code == 401
    assert client.post(
        f"/internal/v2/finance/budget-commitments/{commitment_id}/commit",
        json=transition,
        headers=headers,
    ).status_code == 401
    assert client.get(
        f"/internal/v2/finance/budget-commitments/{commitment_id}",
        params={"subject_id": "employee-requester"},
        headers=headers,
    ).status_code == 401


def test_api_timestamp_and_service_admission_helpers(monkeypatch) -> None:
    from nex_eos import budget_commitment_api

    with pytest.raises(TypeError):
        budget_commitment_api._timestamp(1)
    calls = []

    def admit(*args, **kwargs):
        calls.append((args, kwargs))

    monkeypatch.setattr(budget_commitment_api, "admit_service_token_from_request", admit)
    budget_commitment_api._admit(object(), "token")
    budget_commitment_api._admit(object(), "token", write=True)
    assert "route_class" not in calls[0][1]
    assert calls[1][1]["route_class"] == "WRITE"
