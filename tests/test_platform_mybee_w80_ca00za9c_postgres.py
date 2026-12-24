"""Four-owner actual PostgreSQL component gate, not installed Compose/Web E2E."""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from datetime import timedelta
from uuid import uuid4

import psycopg
import pytest
from nex_eos.hr_approval_effects import EosHrEffectSource
from nex_runtime import psycopg_database_url
from nex_runtime.hr_effect_contracts import HrEffectDelivery
from nex_runtime.postgres_targets import resolve_postgres_test_targets
from nex_wc.approval_claims import (
    ApprovalClaimService,
    SqlAlchemyApprovalClaimRepository,
)
from nex_wc.approvals import (
    ApprovalDecisionAuthorizer,
    ApprovalDecisionService,
    SqlAlchemyApprovalWorkItemRepository,
)
from psycopg import sql
from run_migrations import run_service_migrations
from sqlalchemy import create_engine, make_url, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker
from test_nex_eos_mybee_document_signoff_finalization import (
    NOW,
    TENANT,
    RepositoryWcClient,
)
from test_nex_eos_mybee_w80_ca00za9c_terminal_effect import (
    effect_rows,
    setup_product,
    submit_document,
)
from test_nex_hr_mybee_w80_ca00za9c_verified_effects import count, event, wire
from test_nex_oa_eos_mybee_w80_ca00ya7_postgres import (
    OaAuthorizationAdapter,
    _oa_runtime,
)

pytestmark = pytest.mark.skipif(
    os.getenv("NEX_MYBEE_W80_CA00ZA9C_POSTGRES_SMOKE") != "1",
    reason="Four-owner HR effect PostgreSQL gate is opt-in",
)


@contextmanager
def owner_schema(service_id, record):
    target = resolve_postgres_test_targets(os.environ, service_ids=(service_id,))[0]
    schema = "w80_za9c_" + uuid4().hex
    dsn = psycopg_database_url(target.database_url)
    with psycopg.connect(dsn, autocommit=True) as connection:
        identity = connection.execute(
            "SELECT current_database(),current_user"
        ).fetchone()
        assert identity == (
            target.target.expected_database_name,
            target.target.expected_role_name,
        )
        record(service_id + "_identity", ":".join(identity))
        connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    engine = None
    try:
        url = (
            make_url(target.database_url)
            .update_query_dict({"options": f"-csearch_path={schema},public"})
            .render_as_string(hide_password=False)
        )
        result = run_service_migrations(service_id, database_url=url, profile="test")
        replay = run_service_migrations(service_id, database_url=url, profile="test")
        assert result.applied == replay.skipped and not replay.applied
        record(service_id + "_migration_count", len(result.applied))
        engine = create_engine(make_url(url).set(drivername="postgresql+psycopg"))
        yield engine, sessionmaker(engine, expire_on_commit=False)
    finally:
        if engine is not None:
            engine.dispose()
        with psycopg.connect(dsn, autocommit=True) as connection:
            connection.execute(
                sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema))
            )
            assert connection.execute(
                "SELECT to_regnamespace(%s)", (schema,)
            ).fetchone() == (None,)
            record(service_id + "_schema_residue", 0)


def persisted_wc_delivery(
    wc_repo, claim_service, decision_service, item, principal, *, tenant_id=TENANT
):
    if item.get("routing_mode") == "AUTHORITY_ROLE_POOL":
        claim_service.claim(
            tenant_id=tenant_id,
            approval_work_item_id=item["approval_work_item_id"],
            claimed_by=principal,
            client_command_id=str(uuid4()),
        )
    result = decision_service.decide(
        tenant_id=tenant_id,
        approval_work_item_id=item["approval_work_item_id"],
        decision="APPROVE",
        decided_by=principal,
        decision_comment="Component approved input",
    )
    terminal = wc_repo.get(
        tenant_id=tenant_id, approval_work_item_id=item["approval_work_item_id"]
    )
    outbox = next(
        row
        for row in wc_repo.list_pending_approval_events(limit=100)
        if row["decision_id"] == result["decision"]["decision_id"]
    )
    return {
        "schema_version": "wc_approval_delivery.v1",
        "outbox_id": outbox["outbox_id"],
        "work_item": terminal,
        "decision": result["decision"],
        "event": outbox["event_payload"],
    }


def test_actual_oa_wc_eos_hr_approval_effect_concurrent_replay_and_zero_residue(
    record_testsuite_property,
):
    record = record_testsuite_property
    record("evidence_level", "ACTUAL_FOUR_OWNER_POSTGRES_COMPONENT_NOT_INSTALLED_E2E")
    with ExitStack() as stack:
        owners = {
            service: stack.enter_context(owner_schema(service, record))
            for service in ("nex-oa", "nex-wc", "nex-eos", "nex-hr")
        }
        _, memberships, auth_service = _oa_runtime(owners["nex-oa"][1])
        for subject, roles, scopes in (
            ("employee-1004", ["EMPLOYEE"], ["document:leave:submit"]),
            ("approver-2001", ["TEAM_LEAD"], ["approval:decide"]),
            ("hr-reviewer", ["hr_approver"], ["approval:decide"]),
        ):
            memberships.ensure_membership(
                {
                    "tenant_id": TENANT,
                    "subject_id": subject,
                    "tenant_display_name": "HR component input",
                    "subject_display_name": subject,
                    "roles": roles,
                    "scopes": scopes,
                }
            )
        auth = OaAuthorizationAdapter(auth_service)
        wc_repo = SqlAlchemyApprovalWorkItemRepository(owners["nex-wc"][1])
        runtime = setup_product(
            engine=owners["nex-eos"][0], auth=auth, wc=RepositoryWcClient(wc_repo)
        )
        submitted = submit_document(runtime)
        claims = SqlAlchemyApprovalClaimRepository(owners["nex-wc"][1])
        claim_service = ApprovalClaimService(
            wc_repo,
            claims,
            authorization_source=auth,
            clock=lambda: NOW + timedelta(minutes=1),
        )
        decision_service = ApprovalDecisionService(
            wc_repo,
            authorizer=ApprovalDecisionAuthorizer(
                auth, claims, clock=lambda: NOW + timedelta(minutes=1)
            ),
            clock=lambda: NOW + timedelta(minutes=1),
        )

        def decide(item, principal):
            return persisted_wc_delivery(
                wc_repo, claim_service, decision_service, item, principal
            )

        first = runtime.finalizer.ingest_wc_delivery(
            decide(
                submitted["approval_receipt"]["wc_publication"]["work_item"],
                "approver-2001",
            )
        )
        assert first["case_state"] == "PENDING" and effect_rows(runtime) == []
        final_delivery = decide(
            first["next_stage_publication"]["work_item"], "hr-reviewer"
        )
        terminal = runtime.finalizer.ingest_wc_delivery(final_delivery)
        assert terminal["case_state"] == "APPROVED" and len(effect_rows(runtime)) == 1
        current = memberships.get_membership(tenant_id=TENANT, subject_id="hr-reviewer")
        memberships.replace_authority(
            tenant_id=TENANT,
            subject_id="hr-reviewer",
            payload={
                "expected_revision": current["membership"]["revision"],
                "roles": ["EMPLOYEE"],
                "scopes": ["workspace:use"],
            },
        )
        assert runtime.finalizer.ingest_wc_delivery(final_delivery)["created"] is False
        hr_sessions = owners["nex-hr"][1]
        wired = wire(runtime, hr_sessions)
        message = event(effect_rows(runtime)[0])
        delivery = HrEffectDelivery.model_validate(
            {key: getattr(message, key) for key in HrEffectDelivery.model_fields}
        )
        with ThreadPoolExecutor(max_workers=4) as pool:
            acks = list(
                pool.map(
                    lambda _: wired.service.apply(delivery.model_dump(mode="json")),
                    range(8),
                )
            )
        assert all(ack == acks[0] for ack in acks)
        assert (
            count(hr_sessions, "hr_approval_effect_receipt")
            == count(hr_sessions, "hr_attendance_exception")
            == 1
        )
        owners["nex-hr"][0].dispose()
        assert wired.service.apply(delivery.model_dump(mode="json")) == acks[0]
        assert (
            EosHrEffectSource(runtime.sessions)
            .get(tenant_id=TENANT, effect_id=delivery.business_operation_id)
            .delivery
            == delivery
        )
        with pytest.raises(DBAPIError), runtime.sessions.begin() as session:
            session.execute(
                text(
                    "UPDATE eos_business_operation SET result_json='{}' WHERE business_operation_id=:id"
                ),
                {"id": str(delivery.business_operation_id)},
            )
        with pytest.raises(DBAPIError), hr_sessions.begin() as session:
            session.execute(text("DELETE FROM hr_approval_effect_receipt"))
        record("concurrent_identical_deliveries", 8)
        record("durable_hr_effect_count", 1)
