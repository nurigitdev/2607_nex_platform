from __future__ import annotations

import os
import uuid
from datetime import timedelta

import psycopg
import pytest
from nex_eos.accounting_account_corrections import (
    EosAccountingAccountCorrectionService,
    accounting_account_correction_payload_hash,
)
from nex_eos.accounts import AccountInput, SqlAlchemyEosAccountRepository
from nex_eos.authorization import EosVoucherAuthorizationClient
from nex_eos.business_transactions import SqlAlchemyEosBusinessTransactionCoordinator
from nex_eos.candidate_review import SqlAlchemyEosCandidateReviewRepository
from nex_runtime import psycopg_database_url
from psycopg import sql
from run_migrations import load_migrations, run_service_migrations
from sqlalchemy import create_engine, make_url
from sqlalchemy.pool import NullPool
from test_nex_eos_mybee_voucher_candidate import (
    BUSINESS_OPERATION_ID,
    CALLER,
    CANDIDATE_ID,
    DEBIT_ID,
    NOW,
    REVIEW_CASE_ID,
    TENANT,
    _candidate_review_fixture,
    _payload,
    _runtime,
)

DATABASE_URLS = {
    "nex-ae-api": os.getenv("NEX_AE_TEST_DATABASE_URL", ""),
    "nex-wc": os.getenv("NEX_WC_TEST_DATABASE_URL", ""),
    "nex-oa": os.getenv("NEX_OA_TEST_DATABASE_URL", ""),
    "nex-eos": os.getenv("NEX_EOS_TEST_DATABASE_URL", ""),
}
EXPECTED_IDENTITIES = {
    "nex-ae-api": ("nex_ae_test", "nex_ae_user"),
    "nex-wc": ("nex_wc_test", "nex_wc_user"),
    "nex-oa": ("nex_oa_test", "nex_oa_user"),
    "nex-eos": ("nex_eos_test", "nex_eos_user"),
}
POSTGRES_SMOKE = os.getenv("NEX_EOS_MYBEE_W80_CA00N6_POSTGRES_SMOKE") == "1"
NEW_ACCOUNT_ID = "32000000-0000-4000-8000-000000000099"
CORRECTION_OPERATION_ID = "32000000-0000-4000-8000-000000000098"
CORRECTION_REVISION_ID = "32000000-0000-4000-8000-000000000097"


@pytest.mark.skipif(
    not all(DATABASE_URLS.values()) or not POSTGRES_SMOKE,
    reason="Protected W80-CA00N.6 AE/WC/OA/EOS PostgreSQL smoke is disabled",
)
def test_actual_postgres_account_only_correction_restart_replay_and_invariants() -> None:
    schemas = {
        service: f"mybee_w80_ca00n6_{service.replace('-', '_')}_{uuid.uuid4().hex}"
        for service in DATABASE_URLS
    }
    scoped_urls: dict[str, str] = {}
    engine = None
    try:
        for service, database_url in DATABASE_URLS.items():
            target = make_url(database_url)
            expected_database, expected_user = EXPECTED_IDENTITIES[service]
            assert (target.database, target.username) == (
                expected_database,
                expected_user,
            )
            postgres_url = psycopg_database_url(database_url)
            with psycopg.connect(postgres_url, autocommit=True) as connection:
                assert connection.execute(
                    "SELECT current_database(), current_user"
                ).fetchone() == (expected_database, expected_user)
                connection.execute(
                    sql.SQL("CREATE SCHEMA {}").format(
                        sql.Identifier(schemas[service])
                    )
                )
            scoped_url = target.update_query_dict(
                {"options": f"-csearch_path={schemas[service]},public"}
            ).render_as_string(hide_password=False)
            scoped_urls[service] = scoped_url
            migration = run_service_migrations(
                service, database_url=scoped_url, profile="test"
            )
            assert migration.applied[-1] == load_migrations(service)[-1].version

        engine = create_engine(
            scoped_urls["nex-eos"], poolclass=NullPool, pool_pre_ping=True
        )
        _, sessions, candidates, command, authorization = _runtime(engine=engine)
        created = command.execute(_payload(), caller=CALLER)
        original = candidates.get(tenant_id=TENANT, candidate_id=CANDIDATE_ID)
        assert original is not None
        reviews = SqlAlchemyEosCandidateReviewRepository(sessions, clock=lambda: NOW)
        case, review, validation = _candidate_review_fixture(sessions, candidates)
        with sessions.begin() as session:
            reviews.submit_in_session(
                session,
                scoped_case=case,
                review=review,
                validation=validation,
            )
        with sessions.begin() as session:
            returned = reviews.return_from_rejection_in_session(
                session,
                tenant_id=TENANT,
                approval_case_id=REVIEW_CASE_ID,
                review=review,
                actor_subject_id="accountant-lead",
                reason="Use the approved expense account.",
                decided_at=NOW + timedelta(minutes=1),
            )
        assert returned is not None
        accounts = SqlAlchemyEosAccountRepository(sessions)
        accounts.create_account(
            AccountInput(
                TENANT,
                NEW_ACCOUNT_ID,
                "OUTSOURCE",
                "Outsourced labor",
                "EXPENSE",
                "GENERAL",
                original["recognition_date"],
            )
        )
        authorization.scopes.append("finance:journal:approve")

        def service():
            return EosAccountingAccountCorrectionService(
                coordinator=SqlAlchemyEosBusinessTransactionCoordinator(
                    sessions,
                    id_factory=lambda: str(uuid.uuid4()),
                    clock=lambda: NOW + timedelta(minutes=2),
                ),
                candidates=candidates,
                reviews=reviews,
                accounts=accounts,
                authorizer=EosVoucherAuthorizationClient(
                    authorization,
                    required_scope="finance:journal:approve",
                    clock=lambda: NOW + timedelta(minutes=2),
                ),
                id_factory=lambda: CORRECTION_REVISION_ID,
                clock=lambda: NOW + timedelta(minutes=2),
            )

        payload = {
            "schema_version": "eos_accounting_account_correction.v1",
            "tenant_id": TENANT,
            "business_operation_id": CORRECTION_OPERATION_ID,
            "idempotency_key": "w80-ca00n6-account-correction",
            "payload_hash": "sha256:" + "0" * 64,
            "actor_subject_id": "accountant-lead",
            "candidate_ref": {
                "type": "eos.voucher_candidate",
                "id": CANDIDATE_ID,
                "expected_version": returned["resulting_version"],
                "expected_revision_no": 1,
                "expected_hash": review["candidate_hash"],
            },
            "return_event_ref": {
                "type": "eos.candidate_review_event",
                "id": returned["event_id"],
            },
            "account_replacements": [
                {"line_no": 1, "account_code": "OUTSOURCE"}
            ],
            "trace": {
                "trace_id": "trace-ca00n6",
                "correlation_id": "correlation-ca00n6",
                "causation_id": "causation-ca00n6",
            },
        }
        payload["payload_hash"] = accounting_account_correction_payload_hash(payload)
        corrected = service().execute(CANDIDATE_ID, payload, caller=CALLER)
        replay = service().execute(CANDIDATE_ID, payload, caller=CALLER)

        assert created["business_operation_id"] == BUSINESS_OPERATION_ID
        assert corrected["idempotency_disposition"] == "CREATED"
        assert replay["idempotency_disposition"] == "REPLAYED"
        assert replay["revision_ref"] == corrected["revision_ref"]
        persisted = candidates.get(tenant_id=TENANT, candidate_id=CANDIDATE_ID)
        assert persisted is not None
        assert persisted["state"] == "DRAFT"
        assert persisted["current_revision_no"] == 2
        assert persisted["lines"][0]["account_id"] == NEW_ACCOUNT_ID
        assert persisted["lines"][0]["debit_original"] == (
            original["lines"][0]["debit_original"]
        )
        assert persisted["lines"][0]["evidence_hash"] == (
            original["lines"][0]["evidence_hash"]
        )
        assert persisted["lines"][1]["account_id"] != DEBIT_ID
    finally:
        if engine is not None:
            engine.dispose()
        for service, database_url in DATABASE_URLS.items():
            with psycopg.connect(
                psycopg_database_url(database_url), autocommit=True
            ) as connection:
                connection.execute(
                    sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(
                        sql.Identifier(schemas[service])
                    )
                )
