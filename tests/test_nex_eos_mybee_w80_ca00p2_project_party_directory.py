from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from nex_eos.business_transactions import EOS_METADATA
from nex_eos.organization import EOS_ORG_MEMBERSHIP_TABLE, EOS_ORG_UNIT_TABLE
from nex_eos.project_applications import SqlAlchemyEosProjectApplicationRepository
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

TENANT = "VO00"
APPLICANT = "employee-1001"


def test_eos_directory_context_returns_only_active_primary_memberships() -> None:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    EOS_METADATA.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    now = datetime.now(UTC)
    unit_id = str(uuid4())
    with factory.begin() as session:
        session.execute(
            EOS_ORG_UNIT_TABLE.insert(),
            [{
                "tenant_id": TENANT,
                "org_unit_id": unit_id,
                "org_unit_code": "DEV",
                "name": "개발팀",
                "org_unit_type": "TEAM",
                "parent_org_unit_id": None,
                "status": "ACTIVE",
                "effective_from": now,
                "effective_until": None,
                "version": 1,
                "created_at": now,
                "updated_at": now,
            }],
        )
        session.execute(
            EOS_ORG_MEMBERSHIP_TABLE.insert(),
            [
                {
                    "tenant_id": TENANT,
                    "org_membership_id": str(uuid4()),
                    "org_unit_id": unit_id,
                    "principal_ref_type": "oa.user",
                    "principal_id": APPLICANT,
                    "membership_kind": "PRIMARY",
                    "status": "ACTIVE",
                    "effective_from": now,
                    "effective_until": None,
                    "version": 1,
                    "created_at": now,
                    "updated_at": now,
                },
                {
                    "tenant_id": TENANT,
                    "org_membership_id": str(uuid4()),
                    "org_unit_id": unit_id,
                    "principal_ref_type": "oa.user",
                    "principal_id": "employee-secondary",
                    "membership_kind": "SECONDARY",
                    "status": "ACTIVE",
                    "effective_from": now,
                    "effective_until": None,
                    "version": 1,
                    "created_at": now,
                    "updated_at": now,
                },
            ],
        )
    items = SqlAlchemyEosProjectApplicationRepository(factory).list_active_directory_contexts(
        tenant_id=TENANT
    )
    assert items == [{
        "subject_id": APPLICANT,
        "department_code": "DEV",
        "department_name": "개발팀",
    }]

