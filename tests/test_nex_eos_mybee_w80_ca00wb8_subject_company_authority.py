from __future__ import annotations

from datetime import UTC, date, datetime

import pytest
from fastapi.testclient import TestClient
from nex_eos.app import create_eos_app
from nex_eos.business_transactions import EOS_METADATA
from nex_eos.legal_entities import EOS_LEGAL_ENTITY_TABLE
from nex_eos.organization import (
    EOS_ORG_MEMBERSHIP_TABLE,
    EOS_ORG_UNIT_TABLE,
    EosOrganizationError,
    SqlAlchemyEosOrganizationRepository,
)
from nex_runtime import issue_mock_service_token
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

TENANT = "VO00"
SUBJECT = "41063541"
COMPANY_ID = "73000000-0000-4000-8000-000000000001"
COMPANY_UNIT_ID = "73000000-0000-4000-8000-000000000002"
TEAM_UNIT_ID = "73000000-0000-4000-8000-000000000003"
MEMBERSHIP_ID = "73000000-0000-4000-8000-000000000004"
NOW = datetime(2026, 12, 16, 1, tzinfo=UTC)


@pytest.fixture
def runtime():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    EOS_METADATA.create_all(
        engine,
        tables=[EOS_LEGAL_ENTITY_TABLE, EOS_ORG_UNIT_TABLE, EOS_ORG_MEMBERSHIP_TABLE],
    )
    sessions = sessionmaker(engine, expire_on_commit=False)
    return sessions, SqlAlchemyEosOrganizationRepository(sessions)


def _seed(
    sessions,
    *,
    include_company: bool = True,
    include_membership: bool = True,
    team_parent_id: str | None = COMPANY_UNIT_ID,
) -> None:
    with sessions.begin() as session:
        if include_company:
            session.execute(
                EOS_LEGAL_ENTITY_TABLE.insert().values(
                    tenant_id=TENANT,
                    company_id=COMPANY_ID,
                    company_code="NURI",
                    name="Nurivoice",
                    functional_currency="KRW",
                    presentation_currency="KRW",
                    business_timezone="Asia/Seoul",
                    status="ACTIVE",
                    effective_from=date(2026, 1, 1),
                    version=2,
                    created_at=NOW,
                    updated_at=NOW,
                )
            )
            session.execute(
                EOS_ORG_UNIT_TABLE.insert().values(
                    tenant_id=TENANT,
                    org_unit_id=COMPANY_UNIT_ID,
                    org_unit_code="NURI",
                    name="Nurivoice",
                    org_unit_type="COMPANY",
                    parent_org_unit_id=None,
                    status="ACTIVE",
                    effective_from=NOW,
                    effective_until=None,
                    version=4,
                    created_at=NOW,
                    updated_at=NOW,
                )
            )
        session.execute(
            EOS_ORG_UNIT_TABLE.insert().values(
                tenant_id=TENANT,
                org_unit_id=TEAM_UNIT_ID,
                org_unit_code="RND",
                name="Research",
                org_unit_type="TEAM",
                parent_org_unit_id=team_parent_id,
                status="ACTIVE",
                effective_from=NOW,
                effective_until=None,
                version=5,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        if include_membership:
            session.execute(
                EOS_ORG_MEMBERSHIP_TABLE.insert().values(
                    tenant_id=TENANT,
                    org_membership_id=MEMBERSHIP_ID,
                    org_unit_id=TEAM_UNIT_ID,
                    principal_ref_type="oa.user",
                    principal_id=SUBJECT,
                    membership_kind="PRIMARY",
                    status="ACTIVE",
                    effective_from=NOW,
                    effective_until=None,
                    version=3,
                    created_at=NOW,
                    updated_at=NOW,
                )
            )


def _headers() -> dict[str, str]:
    token = issue_mock_service_token(service_id="nex-ae-api", audience="nex-eos")
    return {
        "Authorization": f"Bearer {token.access_token}",
        "X-NeX-Tenant-Id": TENANT,
        "X-NeX-Subject-Id": SUBJECT,
    }


def test_subject_company_authority_walks_active_organization_ancestry(runtime) -> None:
    sessions, repository = runtime
    _seed(sessions)

    result = repository.resolve_subject_company_context(
        tenant_id=TENANT, subject_id=SUBJECT, effective_at=NOW
    )

    assert result["company_id"] == COMPANY_ID
    assert result["company_code"] == "NURI"
    assert [item["org_unit_type"] for item in result["organization_lineage"]] == [
        "TEAM",
        "COMPANY",
    ]
    assert result["authority_hash"] == semantic_sha256_hash_ref(
        {key: value for key, value in result.items() if key != "authority_hash"}
    )


@pytest.mark.parametrize("case", ("membership", "ancestor", "legal_entity"))
def test_subject_company_authority_rejects_missing_or_unbound_context(
    runtime, case: str
) -> None:
    sessions, repository = runtime
    if case == "membership":
        _seed(sessions, include_membership=False)
    elif case == "ancestor":
        _seed(sessions, include_company=False, team_parent_id=None)
    else:
        _seed(sessions)
        with sessions.begin() as session:
            session.execute(EOS_LEGAL_ENTITY_TABLE.delete())

    with pytest.raises(EosOrganizationError) as raised:
        repository.resolve_subject_company_context(
            tenant_id=TENANT, subject_id=SUBJECT, effective_at=NOW
        )
    assert raised.value.error_code in {
        "EOS_SUBJECT_COMPANY_AUTHORITY_AMBIGUOUS",
        "EOS_SUBJECT_COMPANY_AUTHORITY_MISSING",
    }


def test_subject_company_context_api_is_service_protected_and_owner_scoped(
    runtime,
) -> None:
    sessions, repository = runtime
    _seed(sessions)
    app = create_eos_app(
        environ={
            "NEX_EOS_SERVICE_ID": "nex-eos",
            "NEX_PROFILE": "test",
            "NEX_VERSION": "2.1.0-w80-ca00wb8",
            "NEX_BUILD_SHA": "w80ca00wb8",
            "NEX_SERVICE_TOKEN_ROLLOUT_PROFILE": "TEST_MOCK",
        }
    )
    app.state.eos_organization = repository
    client = TestClient(app)
    path = "/internal/v1/organization/subject-company-context"

    assert client.get(path).status_code == 422
    response = client.get(path, headers=_headers())
    assert response.status_code == 200
    body = response.json()
    assert body["response_schema_version"] == "eos.subject-company-context.v1"
    assert body["context"]["subject_id"] == SUBJECT

    denied = client.get(
        path,
        headers={**_headers(), "X-NeX-Subject-Id": "missing"},
    )
    assert denied.status_code == 409
    assert denied.json()["error_code"] == "EOS_SUBJECT_COMPANY_AUTHORITY_AMBIGUOUS"
