"""Actual schema/constraint probes, not installed approval or balance authority."""

import os
from contextlib import ExitStack
from types import SimpleNamespace
from uuid import uuid5

import pytest
import run_migrations
from nex_eos.electronic_approval_catalog import (
    SqlAlchemyEosElectronicApprovalCatalogRepository,
)
from nex_hr.approval_effects import HR_APPROVAL_EFFECT_RECEIPT, _leave_event
from nex_hr.leave_ledger import insert_leave_event
from nex_runtime.hr_leave_cancellation_contracts import HrLeaveCancellationAuthority
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from test_nex_eos_mybee_w80_ca00za9i1_cancellation_catalog import definition_input
from test_nex_runtime_mybee_w80_ca00za9i1_cancellation_contracts import (
    HASH,
    NOW,
    authority_body,
    original_effect,
    uid,
)
from test_platform_mybee_w80_ca00za9c_postgres import owner_schema

pytestmark = pytest.mark.skipif(
    os.getenv("NEX_MYBEE_W80_CA00ZA9I1_POSTGRES") != "1",
    reason="Explicit HR/EOS isolated PostgreSQL constraint verification is disabled",
)
MIGRATION = "2710_hr_leave_cancellation_contract"


def receipt(source, *, cancellation=False):
    return {
        "effect_receipt_id": str(uid(200 if cancellation else 100)),
        "operation_id": str(source.effect_id),
        "tenant_id": source.tenant_id,
        "company_id": str(source.company_id),
        "employee_ref": source.employee_ref,
        "canonical_operation_id": source.canonical_operation_id,
        "approval_case_ref": str(source.case_id),
        "approval_revision": source.document_revision,
        "decision": "APPROVED",
        "approver_ref": source.decisions[-1].decided_by,
        "decided_at": source.decided_at,
        "authority_hash": source.effect_semantic_hash,
        "effect_semantic_hash": source.effect_semantic_hash,
        "materialized_at": NOW,
        "source_schema_version": source.schema_version,
        "effect_id": str(source.effect_id),
        "event_id": str(uid(201 if cancellation else 101)),
        "event_payload_hash": HASH,
        "authority_receipt_json": source.model_dump(mode="json"),
        "leave_class": source.leave_class
        if cancellation
        else source.effect.leave_class,
        "entitlement_period_start": source.entitlement_period_start
        if cancellation
        else NOW.date().replace(month=1, day=1),
        "entitlement_period_end": source.entitlement_period_end
        if cancellation
        else NOW.date().replace(month=12, day=31),
    }


def seed_original(sessions):
    source = original_effect()
    row = receipt(source)
    with sessions.begin() as session:
        session.execute(HR_APPROVAL_EFFECT_RECEIPT.insert().values(**row))
        for kind, day in (
            ("RESERVE", source.effect.reserve_from),
            ("USE", source.effect.effective_date),
        ):
            event = _leave_event(
                {
                    "event_kind": kind,
                    "leave_class": source.effect.leave_class,
                    "quantity_minutes": source.effect.quantity_minutes,
                    "effective_date": day,
                },
                row,
            )
            event["leave_event_id"] = str(uuid5(source.effect_id, kind))
            insert_leave_event(session, event)


def snapshot(sessions):
    with sessions() as session:
        return {
            name: semantic_sha256_hash_ref(
                [
                    row[0]
                    for row in session.execute(
                        text(
                            f"SELECT to_jsonb(t) FROM {name} t ORDER BY to_jsonb(t)::text"
                        )
                    )
                ]
            )
            for name in ("hr_approval_effect_receipt", "hr_leave_balance_event")
        }


@pytest.fixture
def database(monkeypatch, record_testsuite_property):
    inventory = run_migrations.load_migrations("nex-hr")
    versions = [row.version for row in inventory]
    position = versions.index(MIGRATION)
    previous = inventory[:position]
    native_loader = run_migrations.load_migrations
    with ExitStack() as stack:
        with monkeypatch.context() as scoped:
            scoped.setattr(
                run_migrations,
                "load_migrations",
                lambda service, **kwargs: (
                    previous
                    if service == "nex-hr"
                    else native_loader(service, **kwargs)
                ),
            )
            engine, sessions = stack.enter_context(
                owner_schema("nex-hr", record_testsuite_property)
            )
        seed_original(sessions)
        before = snapshot(sessions)
        with sessions() as session:
            tables = tuple(
                session.execute(
                    text(
                        "SELECT tablename FROM pg_tables WHERE schemaname=current_schema() ORDER BY tablename"
                    )
                ).scalars()
            )
            triggers = dict(
                session.execute(
                    text(
                        "SELECT tgname,pg_get_triggerdef(oid) FROM pg_trigger WHERE tgname IN ('trg_hr_approval_effect_receipt_immutable','trg_hr_leave_balance_event_immutable','trg_hr_attendance_exception_immutable') AND tgrelid IN (SELECT oid FROM pg_class WHERE relnamespace=(SELECT oid FROM pg_namespace WHERE nspname=current_schema()))"
                    )
                ).all()
            )

        def upgrade():
            return run_migrations.run_service_migrations(
                "nex-hr",
                database_url=engine.url.render_as_string(hide_password=False),
                profile="test",
            )

        yield SimpleNamespace(
            engine=engine,
            sessions=sessions,
            before=before,
            tables=tables,
            triggers=triggers,
            upgrade=upgrade,
            inventory=inventory,
            pending_versions=tuple(versions[position:]),
        )


def insert_cancellation(sessions, *, change=None, omit=None):
    source = HrLeaveCancellationAuthority.model_validate(authority_body())
    row = receipt(source, cancellation=True)
    with sessions.begin() as session:
        if change is not None and change[0] == "receipt":
            row[change[1]] = change[2]
        session.execute(HR_APPROVAL_EFFECT_RECEIPT.insert().values(**row))
        for target in source.targets:
            for kind in ("RELEASE", "USE_REVERSAL"):
                if kind == omit:
                    continue
                event = {
                    "leave_event_id": str(
                        target.release_event_id
                        if kind == "RELEASE"
                        else target.use_reversal_event_id
                    ),
                    "effect_receipt_id": row["effect_receipt_id"],
                    "tenant_id": source.tenant_id,
                    "company_id": str(source.company_id),
                    "employee_ref": source.employee_ref,
                    "leave_class": source.leave_class,
                    "event_kind": kind,
                    "quantity_minutes": target.quantity_minutes,
                    "effective_date": target.release_effective_date
                    if kind == "RELEASE"
                    else target.use_reversal_effective_date,
                    "prior_event_ref": str(
                        target.original_reserve_event_id
                        if kind == "RELEASE"
                        else target.original_use_event_id
                    ),
                    "semantic_hash": HASH,
                    "recorded_at": NOW,
                }
                if (
                    change is not None
                    and change[0] == "event"
                    and kind == "USE_REVERSAL"
                ):
                    event[change[1]] = change[2]
                insert_leave_event(session, event)
    return source


def test_upgrade_replay_preserves_v2_bytes_tables_and_immutable_triggers(database):
    with pytest.raises(DBAPIError):
        insert_cancellation(database.sessions)
    upgraded = database.upgrade()
    assert upgraded.applied == database.pending_versions
    assert snapshot(database.sessions) == database.before
    replay = database.upgrade()
    assert not replay.applied and replay.skipped == tuple(
        row.version for row in database.inventory
    )
    database.engine.dispose()
    assert snapshot(database.sessions) == database.before
    with database.sessions() as session:
        assert (
            tuple(
                session.execute(
                    text(
                        "SELECT tablename FROM pg_tables WHERE schemaname=current_schema() ORDER BY tablename"
                    )
                ).scalars()
            )
            == database.tables
        )
        for name, definition in database.triggers.items():
            assert (
                session.scalar(
                    text(
                        "SELECT pg_get_triggerdef(oid) FROM pg_trigger WHERE tgname=:name AND tgrelid IN (SELECT oid FROM pg_class WHERE relnamespace=(SELECT oid FROM pg_namespace WHERE nspname=current_schema()))"
                    ),
                    {"name": name},
                )
                == definition
            )


def test_cancel_pairs_commit_together_reconnect_and_cannot_mutate(database):
    database.upgrade()
    source = insert_cancellation(database.sessions)
    before = snapshot(database.sessions)
    database.engine.dispose()
    assert snapshot(database.sessions) == before
    with pytest.raises(DBAPIError):
        insert_cancellation(database.sessions)
    for table, key, identity in (
        ("hr_approval_effect_receipt", "effect_receipt_id", str(uid(100))),
        ("hr_approval_effect_receipt", "effect_receipt_id", str(uid(200))),
        (
            "hr_leave_balance_event",
            "leave_event_id",
            str(source.targets[0].release_event_id),
        ),
        (
            "hr_leave_balance_event",
            "leave_event_id",
            str(source.targets[0].use_reversal_event_id),
        ),
    ):
        for command in (
            f"UPDATE {table} SET {key}={key} WHERE {key}=:identity",
            f"DELETE FROM {table} WHERE {key}=:identity",
        ):
            with pytest.raises(DBAPIError), database.sessions.begin() as session:
                session.execute(text(command), {"identity": identity})
    assert snapshot(database.sessions) == before


@pytest.mark.parametrize(
    "case",
    [
        "no-release",
        "no-reversal",
        "wrong-source",
        "wrong-row-scope",
        "wrong-event-scope",
        "wrong-kind",
        "negative",
        "no-prior",
        "wrong-prior",
        "unknown-event",
        "wrong-date",
        "wrong-quantity",
    ],
)
def test_constraints_reject_incomplete_or_foreign_compensation_without_residue(
    database, case
):
    database.upgrade()
    change = {
        "wrong-source": (
            "receipt",
            "source_schema_version",
            "eos.hr-approved-effect.v2",
        ),
        "wrong-row-scope": ("receipt", "tenant_id", "foreign-tenant"),
        "wrong-event-scope": ("event", "company_id", str(uid(999))),
        "wrong-kind": ("event", "event_kind", "CREDIT"),
        "negative": ("event", "quantity_minutes", -240),
        "no-prior": ("event", "prior_event_ref", None),
        "wrong-prior": ("event", "prior_event_ref", str(uid(999))),
        "unknown-event": ("event", "leave_event_id", str(uid(999))),
        "wrong-date": ("event", "effective_date", NOW.date()),
        "wrong-quantity": ("event", "quantity_minutes", 241),
    }.get(case)
    with pytest.raises(DBAPIError):
        insert_cancellation(
            database.sessions,
            change=change,
            omit={"no-release": "RELEASE", "no-reversal": "USE_REVERSAL"}.get(case),
        )
    assert snapshot(database.sessions) == database.before


def test_use_reversal_cannot_use_a_v2_or_legacy_receipt(database):
    database.upgrade()
    with pytest.raises(DBAPIError), database.sessions.begin() as session:
        insert_leave_event(
            session,
            {
                "leave_event_id": str(uid(900)),
                "effect_receipt_id": str(uid(100)),
                "tenant_id": "contract-tenant",
                "company_id": str(uid(2)),
                "employee_ref": "employee-alpha",
                "leave_class": "ANNUAL_LEAVE",
                "event_kind": "USE_REVERSAL",
                "quantity_minutes": 1,
                "effective_date": NOW.date(),
                "prior_event_ref": str(uid(901)),
                "semantic_hash": HASH,
                "recorded_at": NOW,
            },
        )
    assert snapshot(database.sessions) == database.before


def test_actual_eos_policy_json_is_hash_bound_immutable_and_inactive(
    record_testsuite_property,
):
    with owner_schema("nex-eos", record_testsuite_property) as (engine, sessions):
        catalog = SqlAlchemyEosElectronicApprovalCatalogRepository(sessions)
        command = definition_input()
        first = catalog.append_definition(command)
        engine.dispose()
        assert (
            catalog.get_definition(
                tenant_id=command.tenant_id, definition_id=command.definition_id
            )
            == first
        )
        assert (
            first["template_definition"]["handler_policy"]["allow_retroactive"] is False
        )
        for sql in (
            "UPDATE eos_ea_doc_definition SET template_definition=template_definition",
            "DELETE FROM eos_ea_doc_definition",
        ):
            with pytest.raises(DBAPIError), sessions.begin() as session:
                session.execute(text(sql))
        assert first["activation"]["state"] == "DESIGN_CANDIDATE"
