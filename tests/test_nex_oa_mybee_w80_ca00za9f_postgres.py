"""Protected owner repository/constraint proof, separate from installed UI proof."""

import os
import re
import secrets
import time
from pathlib import Path

import pytest
import run_mybee_w80_ca00za9f_installed_trust as runner
from nex_oa.canonical_service_principal_provisioning import (
    canonical_service_principal_specs,
    provision_canonical_service_principals,
)
from nex_oa.service_principal_boundary import KNOWN_SERVICE_IDS
from nex_oa.service_principal_repository import SqlAlchemyOaServicePrincipalRepository
from nex_oa.service_principal_service import OaServicePrincipalService
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "database/nex-oa/migrations/2561_oa_service_principal_hr.sql"


def test_hr_principal_and_revocation_constraints_match_known_service_inventory():
    admitted = re.findall(r"'(nex-[a-z-]+)'", MIGRATION.read_text())
    assert set(admitted) == KNOWN_SERVICE_IDS
    assert all(admitted.count(service) == 2 for service in KNOWN_SERVICE_IDS)


@pytest.mark.skipif(
    os.getenv("NEX_MYBEE_W80_CA00ZA9F_POSTGRES_SMOKE") != "1",
    reason="Protected 9F owner PostgreSQL admission requires explicit opt-in",
)
def test_actual_principal_provisioning_revocation_constraint_and_zero_residue():
    oa = next(row for row in runner.current_test_databases() if row[0] == "nex-oa")
    env, isolation = runner.administration._prepare_test_database_isolation(
        dict(os.environ), schema_prefix="w80_ca00za9f_oa", test_databases=(oa,)
    )
    engine = create_engine(env["NEX_OA_DATABASE_URL"], poolclass=NullPool)
    try:
        service = OaServicePrincipalService(
            SqlAlchemyOaServicePrincipalRepository(
                sessionmaker(engine, expire_on_commit=False)
            )
        )
        specs = canonical_service_principal_specs()
        values = provision_canonical_service_principals(
            service,
            generation="v1",
            now_epoch=int(time.time()),
            client_secrets={spec.owner: secrets.token_urlsafe(36) for spec in specs},
        )
        assert values.created_principal_count == len(specs)
        assert (
            service.get_principal("canonical-hr")["principal"]["service_id"] == "nex-hr"
        )
        service.upsert_principal(
            {
                "principal_id": "hr-collector",
                "service_id": "nex-hr-attendance-collector",
                "display_name": "Protected collector admission",
                "expected_revision": 0,
                "allowed_audiences": ["nex-hr"],
                "allowed_scopes": ["service:call"],
            }
        )
        statement = text(
            "INSERT INTO oa_token_revocations "
            "(revocation_id, jti_digest, subject_ref, audience, reason_code, revoked_at, expires_at) "
            "VALUES (:id, :digest, 'nex.service:nex-hr', :audience, 'OPERATOR', now(), now() + interval '1 hour')"
        )
        for index, audience in enumerate(sorted(KNOWN_SERVICE_IDS), start=1):
            with engine.begin() as connection:
                connection.execute(
                    statement,
                    {
                        "id": f"rev-{index}",
                        "digest": f"{index:064x}",
                        "audience": audience,
                    },
                )
        with pytest.raises(IntegrityError), engine.begin() as connection:
            connection.execute(
                statement,
                {
                    "id": "rev-invalid",
                    "digest": "f" * 64,
                    "audience": "nex-unknown",
                },
            )
        with pytest.raises(IntegrityError), engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO oa_service_principals "
                    "(principal_id, service_id, display_name, status, allowed_audiences, allowed_scopes, revision) "
                    "VALUES ('unknown-principal', 'nex-unknown', 'Rejected', 'ACTIVE', '[\"nex-hr\"]', '[\"service:call\"]', 1)"
                )
            )
    finally:
        engine.dispose()
        assert runner.administration._drop_isolated_schemas(isolation["handles"])[
            "zero_residue"
        ]
