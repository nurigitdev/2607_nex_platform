from __future__ import annotations

import uuid
from decimal import Decimal

import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from nex_eos import EOS_ACCOUNT_TABLE
from nex_eos.budget_commitments import EOS_BUDGET_COMMITMENT_TABLE
from nex_eos.budget_execution import (
    EOS_BUDGET_EXECUTION_PROJECTION_TABLE,
    EOS_BUDGET_JOURNAL_CONSUMPTION_TABLE,
    EosBudgetExecutionError,
    EosBudgetExecutionService,
    _projection,
    _views,
)
from nex_eos.budget_execution_api import register_budget_execution_routes
from nex_eos.candidate_review import SqlAlchemyEosCandidateReviewRepository
from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError
from test_nex_eos_mybee_voucher_candidate import (
    CALLER,
    CANDIDATE_ID,
    _payload,
    _prepare_atomic_posting,
    _runtime,
)
from test_nex_eos_mybee_w80_ca00s5_budget_commitment import (
    NOW,
    TENANT,
    _reserve_input,
    _service_runtime,
    _transition,
)


def _committed_runtime(*, amount=Decimal("400.0000")):
    runtime, commitments, activated = _service_runtime()
    value = _reserve_input(activated, amount=amount)
    commitments.reserve(value)
    commitments.commit(_transition(value.commitment_id, version=1, action="COMMIT"))
    with runtime.sessions() as session:
        row = (
            session.execute(
                select(EOS_BUDGET_COMMITMENT_TABLE).where(
                    EOS_BUDGET_COMMITMENT_TABLE.c.tenant_id == TENANT,
                    EOS_BUDGET_COMMITMENT_TABLE.c.commitment_id == value.commitment_id,
                )
            )
            .mappings()
            .one()
        )
    return runtime, value, dict(row)


def _line(commitment, *, commitment_id=None, amount=Decimal("400.0000")):
    return {
        "line_no": 1,
        "account_id": str(commitment["account_id"]),
        "project_id": str(commitment["project_id"]),
        "project_code": str(commitment["project_code"]),
        "debit_original": amount,
        "credit_original": Decimal("0.0000"),
        "original_currency": str(commitment["currency"]),
        "budget_commitment_id": commitment_id,
    }


def test_atomic_consumption_and_rebuild_are_deterministic() -> None:
    runtime, value, commitment = _committed_runtime()
    service = EosBudgetExecutionService(runtime.sessions)
    journal_id = str(uuid.uuid4())
    candidate_id = str(uuid.uuid4())
    with runtime.sessions.begin() as session:
        admitted = service.validate_submission_in_session(
            session,
            tenant_id=TENANT,
            company_id=str(commitment["company_id"]),
            recognition_date=NOW.date(),
            lines=[_line(commitment, commitment_id=value.commitment_id)],
        )
        assert admitted[0]["amount"] == Decimal("400.0000")
        consumed = service.consume_posting_in_session(
            session,
            tenant_id=TENANT,
            company_id=str(commitment["company_id"]),
            candidate_id=candidate_id,
            candidate_revision=1,
            journal_id=journal_id,
            recognition_date=NOW.date(),
            lines=[_line(commitment, commitment_id=value.commitment_id)],
            posted_at=NOW,
        )
        assert len(consumed) == 1

    projection = service.get(tenant_id=TENANT, company_id=str(commitment["company_id"]))
    assert projection["lines"][0]["posted_amount"] == "400.0000"
    assert projection["lines"][0]["available_amount"] == "600.0000"
    assert projection["views"]["CHILDREN"]["posted"] == "400.0000"
    watermark = projection["lines"][0]["watermark_hash"]
    rebuilt = service.rebuild(
        tenant_id=TENANT,
        company_id=str(commitment["company_id"]),
        rebuilt_at=NOW,
    )
    assert rebuilt["lines"][0]["watermark_hash"] == watermark
    with runtime.sessions() as session:
        assert (
            session.execute(select(EOS_BUDGET_JOURNAL_CONSUMPTION_TABLE))
            .mappings()
            .one()["journal_id"]
            == journal_id
        )
        assert session.execute(
            select(EOS_BUDGET_EXECUTION_PROJECTION_TABLE)
        ).mappings().one()["posted_amount"] == Decimal("400.0000")
    runtime.engine.dispose()


def test_partial_consumption_and_exact_line_guards() -> None:
    runtime, value, commitment = _committed_runtime()
    service = EosBudgetExecutionService(runtime.sessions)
    with runtime.sessions.begin() as session:
        service.consume_posting_in_session(
            session,
            tenant_id=TENANT,
            company_id=str(commitment["company_id"]),
            candidate_id=str(uuid.uuid4()),
            candidate_revision=1,
            journal_id=str(uuid.uuid4()),
            recognition_date=NOW.date(),
            lines=[
                _line(
                    commitment,
                    commitment_id=value.commitment_id,
                    amount=Decimal("125.0000"),
                )
            ],
            posted_at=NOW,
        )
    projection = service.get(tenant_id=TENANT, company_id=str(commitment["company_id"]))
    assert projection["lines"][0]["committed_amount"] == "275.0000"
    assert projection["lines"][0]["posted_amount"] == "125.0000"

    with runtime.sessions.begin() as session:
        with pytest.raises(EosBudgetExecutionError, match="exact commitment"):
            service.validate_submission_in_session(
                session,
                tenant_id=TENANT,
                company_id=str(commitment["company_id"]),
                recognition_date=NOW.date(),
                lines=[_line(commitment, commitment_id=None)],
            )
        with pytest.raises(EosBudgetExecutionError, match="differs"):
            bad = _line(commitment, commitment_id=value.commitment_id)
            bad["project_code"] = "VO00O269999"
            service.validate_submission_in_session(
                session,
                tenant_id=TENANT,
                company_id=str(commitment["company_id"]),
                recognition_date=NOW.date(),
                lines=[bad],
            )
    runtime.engine.dispose()


def test_reserved_commitment_rebuild_projects_reserved_partition() -> None:
    runtime, commitments, activated = _service_runtime()
    value = _reserve_input(activated, amount=Decimal("250.0000"))
    commitments.reserve(value)
    service = EosBudgetExecutionService(runtime.sessions)
    result = service.rebuild(tenant_id=TENANT, company_id=value.company_id)
    assert result["lines"][0]["reserved_amount"] == "250.0000"
    assert result["lines"][0]["committed_amount"] == "0.0000"
    runtime.engine.dispose()


def test_submission_guards_duplicate_credit_and_nonexpense_binding() -> None:
    runtime, value, commitment = _committed_runtime()
    service = EosBudgetExecutionService(runtime.sessions)
    with runtime.sessions.begin() as session:
        duplicate = _line(commitment, commitment_id=value.commitment_id)
        duplicate["line_no"] = 2
        with pytest.raises(EosBudgetExecutionError, match="multiple"):
            service.validate_submission_in_session(
                session,
                tenant_id=TENANT,
                company_id=str(commitment["company_id"]),
                recognition_date=NOW.date(),
                lines=[_line(commitment, commitment_id=value.commitment_id), duplicate],
            )
        with pytest.raises(EosBudgetExecutionError, match="debit"):
            credit = _line(commitment, commitment_id=value.commitment_id)
            credit["debit_original"] = Decimal("0.0000")
            credit["credit_original"] = Decimal("1.0000")
            service.validate_submission_in_session(
                session,
                tenant_id=TENANT,
                company_id=str(commitment["company_id"]),
                recognition_date=NOW.date(),
                lines=[credit],
            )
        session.execute(
            update(EOS_ACCOUNT_TABLE)
            .where(EOS_ACCOUNT_TABLE.c.account_id == commitment["account_id"])
            .values(category="ASSET")
        )
        with pytest.raises(EosBudgetExecutionError, match="Only EXPENSE"):
            service.validate_submission_in_session(
                session,
                tenant_id=TENANT,
                company_id=str(commitment["company_id"]),
                recognition_date=NOW.date(),
                lines=[_line(commitment, commitment_id=value.commitment_id)],
            )
        assert (
            service.validate_submission_in_session(
                session,
                tenant_id=TENANT,
                company_id=str(commitment["company_id"]),
                recognition_date=NOW.date(),
                lines=[_line(commitment, commitment_id=None)],
            )
            == ()
        )
        unknown = _line(commitment, commitment_id=None)
        unknown["account_id"] = str(uuid.uuid4())
        with pytest.raises(EosBudgetExecutionError, match="unknown Account"):
            service.validate_submission_in_session(
                session,
                tenant_id=TENANT,
                company_id=str(commitment["company_id"]),
                recognition_date=NOW.date(),
                lines=[unknown],
            )
        session.execute(
            update(EOS_ACCOUNT_TABLE)
            .where(EOS_ACCOUNT_TABLE.c.account_id == commitment["account_id"])
            .values(category="EXPENSE")
        )
        with pytest.raises(EosBudgetExecutionError, match="not found"):
            service.validate_submission_in_session(
                session,
                tenant_id=TENANT,
                company_id=str(commitment["company_id"]),
                recognition_date=NOW.date(),
                lines=[_line(commitment, commitment_id=str(uuid.uuid4()))],
            )
    runtime.engine.dispose()


def test_legacy_company_without_active_book_and_view_aggregation() -> None:
    runtime, _value, commitment = _committed_runtime()
    service = EosBudgetExecutionService(runtime.sessions)
    with runtime.sessions.begin() as session:
        assert (
            service.validate_submission_in_session(
                session,
                tenant_id="OTHER",
                company_id=str(uuid.uuid4()),
                recognition_date=NOW.date(),
                lines=[],
            )
            == ()
        )
    views = _views(
        [
            {
                "partition_kind": "MOTHER_DIRECT",
                "approved_amount": "100.0000",
                "reserved_amount": "10.0000",
                "committed_amount": "20.0000",
                "posted_amount": "30.0000",
                "available_amount": "40.0000",
            },
            {
                "partition_kind": "CHILD_PROJECT",
                "approved_amount": "200.0000",
                "reserved_amount": "20.0000",
                "committed_amount": "30.0000",
                "posted_amount": "40.0000",
                "available_amount": "110.0000",
            },
        ]
    )
    assert views["DIRECT"]["posted"] == "30.0000"
    assert views["CHILDREN"]["posted"] == "40.0000"
    assert views["CONSOLIDATED"]["available"] == "150.0000"
    with pytest.raises(EosBudgetExecutionError) as unavailable:
        EosBudgetExecutionService(None).get(
            tenant_id=TENANT, company_id=str(commitment["company_id"])
        )
    assert unavailable.value.status_code == 503
    with pytest.raises(EosBudgetExecutionError):
        EosBudgetExecutionService(None).rebuild(
            tenant_id=TENANT, company_id=str(commitment["company_id"])
        )
    assert _projection(
        {
            "projection_id": uuid.UUID(int=1),
            "posted_amount": Decimal("1.0000"),
            "rebuilt_at": NOW,
        }
    ) == {
        "schema_version": "eos_budget_execution_projection.v1",
        "projection_id": str(uuid.UUID(int=1)),
        "posted_amount": "1.0000",
        "rebuilt_at": NOW.isoformat(),
    }
    runtime.engine.dispose()


def test_budget_execution_api_get_rebuild_and_fail_closed(monkeypatch) -> None:
    class Service:
        def get(self, **kwargs):
            return {"action": "get", **kwargs}

        def rebuild(self, **kwargs):
            return {"action": "rebuild", **kwargs}

    from nex_eos import budget_execution_api

    real_admit = budget_execution_api._admit
    app = FastAPI()
    app.state.eos_budget_execution_service = Service()
    register_budget_execution_routes(app)
    monkeypatch.setattr(budget_execution_api, "_admit", lambda *args, **kwargs: None)
    client = TestClient(app)
    headers = {"X-NeX-Tenant-Id": TENANT, "X-NeX-Company-Id": str(uuid.uuid4())}
    assert (
        client.get("/internal/v2/finance/budget-execution", headers=headers).json()[
            "action"
        ]
        == "get"
    )
    assert (
        client.post(
            "/internal/v2/finance/budget-execution/rebuild", headers=headers
        ).json()["action"]
        == "rebuild"
    )

    app.state.eos_budget_execution_service = None
    missing = client.get("/internal/v2/finance/budget-execution", headers=headers)
    assert missing.status_code == 503
    assert (
        client.post(
            "/internal/v2/finance/budget-execution/rebuild", headers=headers
        ).status_code
        == 503
    )
    monkeypatch.setattr(
        budget_execution_api,
        "_admit",
        lambda *args, **kwargs: JSONResponse({"denied": True}, status_code=401),
    )
    assert (
        client.get("/internal/v2/finance/budget-execution", headers=headers).status_code
        == 401
    )

    class FailingService:
        def get(self, **_kwargs):
            raise EosBudgetExecutionError("GET_FAILED", "get failed", status_code=409)

        def rebuild(self, **_kwargs):
            raise EosBudgetExecutionError(
                "REBUILD_FAILED", "rebuild failed", status_code=409
            )

    monkeypatch.setattr(budget_execution_api, "_admit", lambda *args, **kwargs: None)
    app.state.eos_budget_execution_service = FailingService()
    assert (
        client.get("/internal/v2/finance/budget-execution", headers=headers).status_code
        == 409
    )
    assert (
        client.post(
            "/internal/v2/finance/budget-execution/rebuild", headers=headers
        ).status_code
        == 409
    )
    monkeypatch.setattr(budget_execution_api, "_admit", real_admit)
    assert (
        client.get("/internal/v2/finance/budget-execution", headers=headers).status_code
        == 401
    )
    assert (
        client.post(
            "/internal/v2/finance/budget-execution/rebuild", headers=headers
        ).status_code
        == 401
    )


def test_posting_rejects_authority_drift_after_submission_validation() -> None:
    class DriftedService(EosBudgetExecutionService):
        def validate_submission_in_session(self, *_args, **_kwargs):
            return (
                {
                    "commitment_id": str(uuid.uuid4()),
                    "line_no": 1,
                    "amount": Decimal("1.0000"),
                    "authorized_amount": Decimal("1.0000"),
                    "consumed_amount": Decimal("0.0000"),
                    "state": "RELEASED",
                    "version": 2,
                    "binding_id": str(uuid.uuid4()),
                    "binding_version": 1,
                    "currency": "KRW",
                },
            )

    service = DriftedService(None)
    with pytest.raises(EosBudgetExecutionError, match="insufficient remaining"):
        service.consume_posting_in_session(
            object(),
            tenant_id=TENANT,
            company_id=str(uuid.uuid4()),
            candidate_id=str(uuid.uuid4()),
            candidate_revision=1,
            journal_id=str(uuid.uuid4()),
            recognition_date=NOW.date(),
            lines=[],
            posted_at=NOW,
        )


def test_posting_rejects_commitment_cas_loss_after_validation() -> None:
    class Result:
        rowcount = 0

    class Session:
        def execute(self, _statement):
            return Result()

    class DriftedService(EosBudgetExecutionService):
        def validate_submission_in_session(self, *_args, **_kwargs):
            return (
                {
                    "commitment_id": str(uuid.uuid4()),
                    "line_no": 1,
                    "amount": Decimal("1.0000"),
                    "authorized_amount": Decimal("1.0000"),
                    "consumed_amount": Decimal("0.0000"),
                    "state": "COMMITTED",
                    "version": 2,
                    "binding_id": str(uuid.uuid4()),
                    "binding_version": 1,
                    "currency": "KRW",
                },
            )

    service = DriftedService(None)
    with pytest.raises(EosBudgetExecutionError, match="changed before Journal"):
        service.consume_posting_in_session(
            Session(),
            tenant_id=TENANT,
            company_id=str(uuid.uuid4()),
            candidate_id=str(uuid.uuid4()),
            candidate_revision=1,
            journal_id=str(uuid.uuid4()),
            recognition_date=NOW.date(),
            lines=[],
            posted_at=NOW,
        )


def test_projection_persistence_failures_are_typed() -> None:
    class BeginContext:
        def __enter__(self):
            raise SQLAlchemyError("rebuild unavailable")

        def __exit__(self, *_args):
            return False

    class GetContext:
        def __enter__(self):
            raise SQLAlchemyError("projection unavailable")

        def __exit__(self, *_args):
            return False

    class FailingFactory:
        def begin(self):
            return BeginContext()

        def __call__(self):
            return GetContext()

    service = EosBudgetExecutionService(FailingFactory())
    with pytest.raises(EosBudgetExecutionError, match="rebuild failed") as rebuild:
        service.rebuild(tenant_id=TENANT, company_id=str(uuid.uuid4()))
    assert rebuild.value.status_code == 503
    with pytest.raises(EosBudgetExecutionError, match="projection is unavailable") as get:
        service.get(tenant_id=TENANT, company_id=str(uuid.uuid4()))
    assert get.value.status_code == 503


def test_rebuild_preserves_typed_domain_failure() -> None:
    runtime, _value, commitment = _committed_runtime()

    class FailingService(EosBudgetExecutionService):
        def _rebuild_binding(self, *_args, **_kwargs):
            raise EosBudgetExecutionError("DOMAIN_FAILURE", "domain failure", status_code=409)

    with pytest.raises(EosBudgetExecutionError, match="domain failure") as failure:
        FailingService(runtime.sessions).rebuild(
            tenant_id=TENANT,
            company_id=str(commitment["company_id"]),
            rebuilt_at=NOW,
        )
    assert failure.value.status_code == 409
    runtime.engine.dispose()


def test_candidate_review_invokes_budget_submission_guard(monkeypatch) -> None:
    from nex_eos import candidate_review

    class Result:
        def mappings(self):
            return self

        def all(self):
            return []

    class Session:
        def execute(self, _statement):
            return Result()

    class BudgetGuard:
        called = False

        def validate_submission_in_session(self, *_args, **kwargs):
            self.called = True
            assert kwargs["tenant_id"] == TENANT

    guard = BudgetGuard()
    reviews = SqlAlchemyEosCandidateReviewRepository(
        None, clock=lambda: NOW, budget_execution=guard
    )
    monkeypatch.setattr(reviews, "_event_by_id", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        reviews,
        "_locked_candidate",
        lambda *_args, **_kwargs: {
            "state": "DRAFT",
            "company_id": str(uuid.uuid4()),
            "recognition_date": NOW.date(),
            "current_revision_no": 1,
        },
    )
    monkeypatch.setattr(reviews, "_advance_candidate", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(reviews, "_insert_event", lambda *_args, **_kwargs: None)
    for name in (
        "_require_case_binding",
        "_require_candidate_version",
        "_require_validation_binding",
    ):
        monkeypatch.setattr(candidate_review, name, lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        candidate_review,
        "_event_record",
        lambda **_kwargs: {"event_id": str(uuid.uuid4()), "transition_kind": "SUBMIT"},
    )
    monkeypatch.setattr(candidate_review, "_event_projection", dict)
    monkeypatch.setattr(candidate_review, "_review_hash", lambda _review: "hash")

    result = reviews.submit_in_session(
        Session(),
        scoped_case={
            "tenant_id": TENANT,
            "case_id": str(uuid.uuid4()),
            "requester_ref": {"id": "requester"},
        },
        review={
            "schema_version": candidate_review.ACCOUNTING_REVIEW_CONTEXT_V3,
            "candidate_id": str(uuid.uuid4()),
            "candidate_hash": "sha256:" + "1" * 64,
            "validation_hash": "sha256:" + "2" * 64,
        },
        validation={},
    )
    assert guard.called is True
    assert result["transition_kind"] == "SUBMIT"


def test_journal_posting_invokes_budget_consumption_boundary() -> None:
    _engine, sessions, candidates, command, _authorization = _runtime()
    command.execute(_payload(), caller=CALLER)
    service, payload = _prepare_atomic_posting(sessions, candidates)

    class BudgetExecution:
        called = False

        def consume_posting_in_session(self, *_args, **_kwargs):
            self.called = True
            return ({"consumption_id": str(uuid.uuid4())},)

    budget = BudgetExecution()
    service._budget_execution = budget
    result = service.execute(CANDIDATE_ID, payload)
    assert budget.called is True
    assert len(result["result"]["budget_consumption_ids"]) == 1
