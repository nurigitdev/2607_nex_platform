from __future__ import annotations

import uuid
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest
import test_nex_eos_mybee_project_pnl as pnl_fixture
import yaml
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from nex_eos import (
    EOS_PROJECT_COMPANY_BINDING_TABLE,
    LegalEntityInput,
    SqlAlchemyEosLegalEntityRepository,
    project_expense_api,
)
from nex_eos.pnl_privacy import EosPnlPrivacyError
from nex_eos.project_authorization import EosProjectAuthorizationError
from nex_eos.project_expense_api import register_project_expense_routes
from nex_eos.project_expense_query import (
    EosProjectExpenseQueryError,
    EosProjectExpenseQueryService,
    SqlAlchemyEosProjectExpenseQueryRepository,
    _lineage,
    _operational_amounts,
)
from nex_eos.project_pnl import EosProjectPnlPersistenceError
from sqlalchemy.exc import SQLAlchemyError
from test_nex_eos_mybee_voucher_candidate import (
    CANDIDATE_ID,
    NOW,
    PROJECT_CODE,
    _prepare_atomic_posting,
)
from test_nex_eos_mybee_voucher_candidate import (
    COMPANY_ID as FIXTURE_COMPANY_ID,
)
from test_nex_eos_mybee_voucher_candidate import (
    PROJECT_ID as FIXTURE_PROJECT_ID,
)
from test_nex_eos_mybee_w80_ca00l6_journal_numbering import _strict_runtime

PROJECT_ID = "d1d9c8c9-4d39-44f1-bfca-e6d8982b923c"
COMPANY_ID = "f1d9c8c9-4d39-44f1-bfca-e6d8982b923c"


class Repository:
    def __init__(self, *, missing=False, failure=None):
        self.missing = missing
        self.failure = failure
        self.calls = []

    def resolve_scope(self, **kwargs):
        self.calls.append(("resolve", kwargs))
        if self.failure:
            raise self.failure
        if self.missing:
            return None
        return {
            "project_id": PROJECT_ID,
            "project_code": "VO00D260001",
            "project_name": "제품 개발",
            "company_id": COMPANY_ID,
        }

    def read(self, **kwargs):
        self.calls.append(("read", kwargs))
        return {
            "period": {
                "period_id": "a1d9c8c9-4d39-44f1-bfca-e6d8982b923c",
                "fiscal_year": 2026,
                "period_no": 11,
                "start_date": "2026-11-01",
                "end_date": "2026-11-30",
                "state": "OPEN",
            },
            "operational_amounts": [
                {
                    "currency": "KRW",
                    "approved_amount": "1000.0000",
                    "available_approval_amount": "400.0000",
                    "executed_unposted_amount": "600.0000",
                    "shared_approval_count": 1,
                }
            ],
            "lineage": [{"proposal_no": "VO00-NVT0-BP-2026-000001"}],
        }


class Authorizer:
    def __init__(self, failure=None):
        self.failure = failure
        self.calls = []

    def authorize(self, **kwargs):
        self.calls.append(kwargs)
        if self.failure:
            raise self.failure
        return SimpleNamespace(project_code="VO00D260001")


class PnlRepository:
    def get(self, **_kwargs):
        return {
            "functional_currency": "KRW",
            "posted_direct_cost": "500.0000",
            "posted_allocated_cost": "100.0000",
            "operating_unallocated_cost": "20.0000",
            "posted_revenue": "1200.0000",
            "posted_operating_result": "600.0000",
            "freshness_status": "FRESH",
            "reconciliation_status": "MATCHED",
            "as_of": "2026-11-30T00:00:00+00:00",
        }


class MissingPnlRepository:
    def get(self, **_kwargs):
        return None


class FailingPnlRepository:
    def get(self, **_kwargs):
        raise EosProjectPnlPersistenceError(
            "PROJECT_PNL_UNAVAILABLE", "offline", status_code=503
        )


class PrivacyGuard:
    def __init__(self):
        self.calls = []

    def protect(self, projection, **kwargs):
        self.calls.append((projection, kwargs))
        return projection


def _service(repository=None, authorizer=None, privacy=None):
    return EosProjectExpenseQueryService(
        repository=repository or Repository(),
        pnl_repository=PnlRepository(),
        project_authorizer=authorizer or Authorizer(),
        privacy_guard=privacy or PrivacyGuard(),
    )


def test_operational_amounts_keep_shared_authority_and_unposted_distinct() -> None:
    proposals = [
        {
            "approved_envelope_id": "env-1",
            "envelope_state": "ACTIVE",
            "approved_amount": "1000",
            "approved_currency": "KRW",
            "scope_type": "PROJECT",
        },
        {
            "approved_envelope_id": "env-2",
            "envelope_state": "ACTIVE",
            "approved_amount": "900",
            "approved_currency": "KRW",
            "scope_type": "PROJECT_SET",
        },
        {
            "approved_envelope_id": "env-3",
            "envelope_state": "REVOKED",
            "approved_amount": "10",
            "approved_currency": "USD",
            "scope_type": "PROJECT",
        },
    ]
    executions = [
        {
            "envelope_id": "env-1",
            "execution_state": "VOUCHER_LINKED",
            "original_currency": "KRW",
            "allocated_amount": "600",
        },
        {
            "envelope_id": "env-1",
            "execution_state": "CANCELLED",
            "original_currency": "KRW",
            "allocated_amount": "100",
        },
    ]
    assert _operational_amounts(proposals, executions) == [
        {
            "currency": "KRW",
            "approved_amount": "1000.0000",
            "available_approval_amount": "400.0000",
            "executed_unposted_amount": "600.0000",
            "shared_approval_count": 1,
        }
    ]


def test_lineage_search_uses_only_canonical_business_numbers() -> None:
    proposals = [
        {
            "approved_envelope_id": "env-1",
            "proposal_no": "VO00-NVT0-BP-2026-000001",
            "approved_amount": "1000",
            "approved_currency": "KRW",
        },
        {
            "approved_envelope_id": "env-2",
            "proposal_no": "VO00-NVT0-BP-2026-000002",
            "approved_amount": "300",
            "approved_currency": "KRW",
        },
    ]
    executions = [
        {
            "envelope_id": "env-1",
            "spend_execution_no": "VO00-NVT0-SE-2026-000001",
            "voucher_no": "VO00-NVT0-VC-2026-000001",
            "journal_no": "VO00-NVT0-JE-2026-000001",
            "execution_state": "POSTED",
            "allocated_amount": "600",
            "original_currency": "KRW",
            "posted_at": None,
        }
    ]
    found = _lineage(proposals, executions, "VO00-NVT0-VC-2026-000001")
    assert len(found) == 1
    assert found[0]["journal_no"] == "VO00-NVT0-JE-2026-000001"
    assert _lineage(proposals, executions, "VO00-NVT0-BP-2026-000002")[0][
        "state"
    ] == "APPROVED"
    assert len(_lineage(proposals, executions, None)) == 2


def test_service_authorizes_by_project_code_and_removes_internal_ids() -> None:
    repository = Repository()
    authorizer = Authorizer()
    privacy = PrivacyGuard()
    result = _service(repository, authorizer, privacy).get(
        tenant_id="VO00",
        project_code="vo00d260001",
        requester_subject_id="employee-1",
        correlation_id="w80-ca00l7",
        fiscal_year=2026,
        period_no=11,
        business_number="vo00-nvt0-bp-2026-000001",
    )
    assert result["schema_version"] == "eos_project_expense_query.v1"
    assert result["project_code"] == "VO00D260001"
    assert "period_id" not in result["period"]
    assert result["accounting_actuals"]["posted_direct_amount"] == "500.0000"
    assert authorizer.calls[0]["expected_project_code"] == "VO00D260001"
    assert repository.calls[1][1]["business_number"] == (
        "VO00-NVT0-BP-2026-000001"
    )
    assert privacy.calls[0][1]["subject_id"] == "employee-1"


def test_service_supports_operational_only_query_without_pnl_projection() -> None:
    repository = Repository()
    original_read = repository.read

    def read_without_period(**kwargs):
        value = original_read(**kwargs)
        value["period"] = None
        return value

    repository.read = read_without_period
    result = _service(repository).get(
        tenant_id="VO00",
        project_code="VO00D260001",
        requester_subject_id="employee-1",
        correlation_id="w80-ca00l7",
    )
    assert result["period"] is None
    assert result["accounting_actuals"] is None


def test_service_fails_closed_on_missing_or_private_pnl_projection() -> None:
    service = EosProjectExpenseQueryService(
        repository=Repository(),
        pnl_repository=MissingPnlRepository(),
        project_authorizer=Authorizer(),
        privacy_guard=PrivacyGuard(),
    )
    with pytest.raises(EosProjectExpenseQueryError) as missing:
        service.get(
            tenant_id="VO00",
            project_code="VO00D260001",
            requester_subject_id="employee-1",
            correlation_id="w80-ca00l7",
        )
    assert missing.value.error_code == "PROJECT_EXPENSE_PNL_NOT_FOUND"

    class DeniedPrivacy:
        def protect(self, *_args, **_kwargs):
            raise EosPnlPrivacyError(
                "PAYROLL_PRIVACY_DENIED", "denied", status_code=403
            )

    denied_service = EosProjectExpenseQueryService(
        repository=Repository(),
        pnl_repository=PnlRepository(),
        project_authorizer=Authorizer(),
        privacy_guard=DeniedPrivacy(),
    )
    with pytest.raises(EosProjectExpenseQueryError) as denied:
        denied_service.get(
            tenant_id="VO00",
            project_code="VO00D260001",
            requester_subject_id="employee-1",
            correlation_id="w80-ca00l7",
        )
    assert denied.value.status_code == 403

    unavailable_service = EosProjectExpenseQueryService(
        repository=Repository(),
        pnl_repository=FailingPnlRepository(),
        project_authorizer=Authorizer(),
        privacy_guard=PrivacyGuard(),
    )
    with pytest.raises(EosProjectExpenseQueryError) as unavailable:
        unavailable_service.get(
            tenant_id="VO00",
            project_code="VO00D260001",
            requester_subject_id="employee-1",
            correlation_id="w80-ca00l7",
        )
    assert unavailable.value.error_code == "PROJECT_PNL_UNAVAILABLE"


@pytest.mark.parametrize(
    "overrides",
    [
        {"project_code": "bad"},
        {"requester_subject_id": ""},
        {"fiscal_year": True},
        {"fiscal_year": "bad"},
        {"period_no": 0},
        {"business_number": "bad"},
    ],
)
def test_service_rejects_invalid_public_query(overrides) -> None:
    values = {
        "tenant_id": "VO00",
        "project_code": "VO00D260001",
        "requester_subject_id": "employee-1",
        "correlation_id": "w80-ca00l7",
    }
    values.update(overrides)
    with pytest.raises(EosProjectExpenseQueryError) as caught:
        _service().get(**values)
    assert caught.value.status_code == 400


def test_service_maps_missing_and_authorization_denial() -> None:
    with pytest.raises(EosProjectExpenseQueryError) as missing:
        _service(Repository(missing=True)).get(
            tenant_id="VO00",
            project_code="VO00D260001",
            requester_subject_id="employee-1",
            correlation_id="w80-ca00l7",
        )
    assert missing.value.status_code == 404

    denied = EosProjectAuthorizationError("DENIED", "denied", status_code=403)
    with pytest.raises(EosProjectExpenseQueryError) as caught:
        _service(authorizer=Authorizer(denied)).get(
            tenant_id="VO00",
            project_code="VO00D260001",
            requester_subject_id="employee-1",
            correlation_id="w80-ca00l7",
        )
    assert caught.value.error_code == "DENIED"


def test_api_is_protected_no_store_and_fail_closed(monkeypatch) -> None:
    app = FastAPI()
    calls = []
    app.state.eos_project_expense_query_service = SimpleNamespace(
        get=lambda **kwargs: calls.append(kwargs)
        or {"schema_version": "eos_project_expense_query.v1"}
    )
    monkeypatch.setattr(
        project_expense_api,
        "admit_service_token_from_request",
        lambda *_args, **_kwargs: object(),
    )
    register_project_expense_routes(app)
    client = TestClient(app)
    headers = {
        "X-NeX-Tenant-Id": "VO00",
        "X-NeX-Subject-Id": "employee-1",
        "X-NeX-Correlation-Id": "w80-ca00l7",
    }
    response = client.get(
        "/internal/v2/finance/projects/by-code/VO00D260001/expense-lineage",
        params={"fiscal_year": 2026, "period_no": 11},
        headers=headers,
    )
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store, max-age=0"
    assert calls[0]["project_code"] == "VO00D260001"

    app.state.eos_project_expense_query_service = None
    assert client.get(
        "/internal/v2/finance/projects/by-code/VO00D260001/expense-lineage",
        headers=headers,
    ).status_code == 503
    rejected = JSONResponse({"detail": "bad token"}, status_code=401)
    monkeypatch.setattr(
        project_expense_api,
        "admit_service_token_from_request",
        lambda *_args, **_kwargs: rejected,
    )
    denied_response = client.get(
        "/internal/v2/finance/projects/by-code/VO00D260001/expense-lineage",
        headers=headers,
    )
    assert denied_response.status_code == 401
    assert denied_response.headers["pragma"] == "no-cache"


def test_openapi_publishes_project_code_and_business_number_boundary() -> None:
    spec = yaml.safe_load(
        Path("contracts/openapi/nex-eos.openapi.yaml").read_text(encoding="utf-8")
    )
    operation = spec["paths"][
        "/internal/v2/finance/projects/by-code/{project_code}/expense-lineage"
    ]["get"]
    assert operation["operationId"] == "FINANCE.PROJECT_EXPENSE_LINEAGE.GET"
    assert operation["x-nex-business-scope"] == "project:pnl:read"
    assert operation["x-nex-user-facing-identity"] == (
        "PROJECT_CODE_AND_BUSINESS_NUMBERS"
    )
    assert spec["components"]["schemas"]["ProjectExpenseQuery"][
        "x-nex-canonical-json-schema"
    ].endswith("project_expense_query.v1.schema.json")


def test_sql_repository_resolves_scope_and_reads_posted_lineage() -> None:
    engine, sessions, candidate_repository, numbers = _strict_runtime()
    with sessions.begin() as session:
        session.execute(
            EOS_PROJECT_COMPANY_BINDING_TABLE.insert().values(
                tenant_id="VO00",
                binding_id=str(uuid.uuid4()),
                project_id=FIXTURE_PROJECT_ID,
                company_id=FIXTURE_COMPANY_ID,
                valid_from=date(2026, 1, 1),
                valid_until=None,
                approved_proof_hash="sha256:" + "7" * 64,
                state="APPROVED",
                version=1,
                created_at=NOW,
                updated_at=NOW,
            )
        )
    posting, payload = _prepare_atomic_posting(
        sessions,
        candidate_repository,
        business_numbers=numbers,
        posting_write_policy="SPEND_BOUND_NUMBERED",
    )
    journal_no = posting.execute(CANDIDATE_ID, payload)["result"]["journal_no"]
    repository = SqlAlchemyEosProjectExpenseQueryRepository(sessions)
    assert repository.resolve_scope(
        tenant_id="VO00", project_code="VO00D269999"
    ) is None
    scope = repository.resolve_scope(tenant_id="VO00", project_code=PROJECT_CODE)
    assert scope is not None
    result = repository.read(
        tenant_id="VO00",
        project_id=scope["project_id"],
        project_code=PROJECT_CODE,
        company_id=scope["company_id"],
        fiscal_year=None,
        period_no=None,
        business_number=journal_no,
    )
    assert result["lineage"][0]["journal_no"] == journal_no
    assert result["lineage"][0]["state"] == "POSTED"
    assert result["period"] is None
    with pytest.raises(EosProjectExpenseQueryError) as incomplete:
        repository.read(
            tenant_id="VO00",
            project_id=scope["project_id"],
            project_code=PROJECT_CODE,
            company_id=scope["company_id"],
            fiscal_year=2026,
            period_no=None,
            business_number=None,
        )
    assert incomplete.value.error_code == "PROJECT_EXPENSE_PERIOD_INCOMPLETE"
    with pytest.raises(EosProjectExpenseQueryError) as missing_period:
        repository.read(
            tenant_id="VO00",
            project_id=scope["project_id"],
            project_code=PROJECT_CODE,
            company_id=scope["company_id"],
            fiscal_year=2026,
            period_no=11,
            business_number=None,
        )
    assert missing_period.value.error_code == "PROJECT_EXPENSE_PERIOD_NOT_FOUND"
    second_company = "32000000-0000-4000-8000-000000000099"
    SqlAlchemyEosLegalEntityRepository(sessions).create_legal_entity(
        LegalEntityInput(
            "VO00",
            second_company,
            "NUR2",
            "Second Company",
            "KRW",
            "KRW",
            "Asia/Seoul",
            date(2026, 1, 1),
        )
    )
    with sessions.begin() as session:
        session.execute(
            EOS_PROJECT_COMPANY_BINDING_TABLE.insert().values(
                tenant_id="VO00",
                binding_id=str(uuid.uuid4()),
                project_id=FIXTURE_PROJECT_ID,
                company_id=second_company,
                valid_from=date(2026, 2, 1),
                valid_until=None,
                approved_proof_hash="sha256:" + "8" * 64,
                state="APPROVED",
                version=1,
                created_at=NOW,
                updated_at=NOW,
            )
        )
    with pytest.raises(EosProjectExpenseQueryError) as ambiguous:
        repository.resolve_scope(tenant_id="VO00", project_code=PROJECT_CODE)
    assert ambiguous.value.error_code == "PROJECT_EXPENSE_COMPANY_BINDING_AMBIGUOUS"
    engine.dispose()


def test_sql_repository_resolves_latest_user_facing_period() -> None:
    runtime = pnl_fixture._runtime()
    runtime.repository.append(pnl_fixture._draft(), pnl_fixture._components())
    repository = SqlAlchemyEosProjectExpenseQueryRepository(runtime.sessions)
    with runtime.sessions() as session:
        period = repository._period(
            session,
            tenant_id=pnl_fixture.TENANT,
            company_id=pnl_fixture.COMPANY_ID,
            project_id=pnl_fixture.PROJECT_ID,
            fiscal_year=None,
            period_no=None,
        )
    assert period == {
        "period_id": pnl_fixture.PERIOD_ID,
        "fiscal_year": 2026,
        "period_no": 11,
        "start_date": "2026-11-01",
        "end_date": "2026-11-30",
        "state": "OPEN",
    }
    runtime.engine.dispose()


def test_sql_repository_maps_database_failures() -> None:
    class BrokenSessionFactory:
        def __call__(self):
            raise SQLAlchemyError("offline")

    repository = SqlAlchemyEosProjectExpenseQueryRepository(BrokenSessionFactory())
    with pytest.raises(EosProjectExpenseQueryError) as resolve_failure:
        repository.resolve_scope(tenant_id="VO00", project_code="VO00D260001")
    assert resolve_failure.value.retryable is True
    with pytest.raises(EosProjectExpenseQueryError) as read_failure:
        repository.read(
            tenant_id="VO00",
            project_id=PROJECT_ID,
            project_code="VO00D260001",
            company_id=COMPANY_ID,
            fiscal_year=None,
            period_no=None,
            business_number=None,
        )
    assert read_failure.value.error_code == "PROJECT_EXPENSE_QUERY_UNAVAILABLE"
