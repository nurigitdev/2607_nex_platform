"""Actual three-owner PostgreSQL component proof, not signed OCI/Compose E2E."""

import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from threading import Barrier, Condition
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_eos import electronic_approval_documents as documents_module
from nex_eos.approval_policies import SqlAlchemyEosApprovalPolicyRepository
from nex_eos.electronic_approval_catalog import (
    SqlAlchemyEosElectronicApprovalCatalogRepository,
)
from nex_eos.electronic_approval_documents import (
    ElectronicApprovalDocumentRevisionInput,
    SqlAlchemyEosElectronicApprovalDocumentRepository,
)
from nex_eos.organization_history_admission import (
    EosOrganizationHistoryAdmissionService,
)
from nex_eos.organization_history_admission_api import (
    register_organization_history_admission_routes,
)
from nex_oa.authorization_repository import SqlAlchemyOaAuthorizationRepository
from nex_oa.authorization_resolver import OaEffectiveAuthorizationResolver
from nex_oa.authorization_service import OaAuthorizationService
from nex_oa.memberships import SqlAlchemyOaTenantMembershipRegistry
from nex_oa.subjects import SqlAlchemyOaSubjectRegistry
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref as digest
from nex_wc.approvals import SqlAlchemyApprovalWorkItemRepository
from sqlalchemy import create_engine, event, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker
from test_nex_eos_mybee_w80_ca00za9h2_history_admission import (
    PREFIX,
    OaSource,
    build_runtime,
    call,
    decide,
    prepare_definition,
    service_headers,
    source_input,
    submit,
)
from test_platform_mybee_w80_ca00za9c_postgres import owner_schema

pytestmark = pytest.mark.skipif(
    os.getenv("NEX_MYBEE_W80_CA00ZA9MA_POSTGRES") != "1",
    reason="Explicit actual PostgreSQL draft-concurrency gate is disabled",
)


@pytest.fixture
def owners(record_property):
    record_property(
        "evidence_level", "PUBLIC_AE_ACTUAL_OA_WC_EOS_POSTGRES_COMPONENT_NOT_INSTALLED"
    )
    with ExitStack() as stack:
        values = {
            owner: stack.enter_context(owner_schema(owner, record_property))
            for owner in ("nex-oa", "nex-wc", "nex-eos")
        }
        source = values["nex-eos"][0].url
        bounded = create_engine(
            source.update_query_dict(
                {
                    "options": source.query["options"]
                    + " -cstatement_timeout=20000 -clock_timeout=10000"
                }
            ),
            pool_size=8,
            pool_pre_ping=True,
        )
        try:
            with bounded.connect() as connection:
                assert (
                    connection.exec_driver_sql(
                        "SHOW transaction_isolation"
                    ).scalar_one()
                    == "read committed"
                )
            oa = values["nex-oa"][1]
            memberships = SqlAlchemyOaTenantMembershipRegistry(
                oa, subject_registry=SqlAlchemyOaSubjectRegistry(oa)
            )
            authorization = SqlAlchemyOaAuthorizationRepository(oa)
            wc = SqlAlchemyApprovalWorkItemRepository(values["nex-wc"][1])

            def make(tenant):
                runtime = build_runtime(
                    engine=bounded,
                    memberships=memberships,
                    authorization_repository=authorization,
                    wc_repository=wc,
                    tenant=tenant,
                )
                runtime.restart_authority_url = values["nex-oa"][0].url
                return runtime

            runtime = make("MA" + uuid4().hex[:2].upper())
            yield runtime, make, record_property
        finally:
            bounded.dispose()


def draft_input(runtime, *, people=2):
    definition = prepare_definition(runtime)
    source = source_input(runtime)
    if people == 2:
        source["population_subject_ids"].append("reviewer")
        source["memberships"].append(
            {
                **source["memberships"][0],
                "subject_id": "reviewer",
                "source_record_ref": "input:reviewer:2",
            }
        )
        source.update(
            schema_version="eos.organization-history-input.v2",
            coverage={
                "scope": "EXPLICIT_POPULATION",
                "primary_membership_windows": "EXHAUSTIVE",
            },
        )
    return {
        "company_id": runtime.company,
        "definition_id": definition["definition_id"],
        "document_id": str(uuid4()),
        "revision_id": str(uuid4()),
        "title": "Concurrent unapproved source input",
        "source_input": source,
    }


def stored(runtime, identity):
    with runtime.engine.connect() as connection:
        return {
            "headers": [
                row[0]
                for row in connection.execute(
                    text(
                        "SELECT to_jsonb(h) FROM eos_ea_document h WHERE tenant_id=:tenant AND document_id=:identity"
                    ),
                    {"tenant": runtime.tenant, "identity": identity},
                )
            ],
            "revisions": [
                row[0]
                for row in connection.execute(
                    text(
                        "SELECT to_jsonb(r) FROM eos_ea_document_revision r WHERE tenant_id=:tenant AND document_id=:identity ORDER BY revision_no"
                    ),
                    {"tenant": runtime.tenant, "identity": identity},
                )
            ],
        }


@contextmanager
def held_identity(runtime, identity):
    with runtime.engine.connect() as connection:
        transaction = connection.begin()
        try:
            connection.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:scope,0))"),
                {"scope": f"electronic-approval-document:{runtime.tenant}:{identity}"},
            )
            yield
        finally:
            transaction.rollback()


def wait_for_blocked(runtime, pids, *, timeout=8):
    end = time.monotonic() + timeout
    with runtime.engine.connect() as connection:
        while time.monotonic() < end:
            count = connection.execute(
                text(
                    "SELECT count(*) FROM pg_locks WHERE locktype='advisory' AND NOT granted AND pid=ANY(:pids)"
                ),
                {"pids": pids},
            ).scalar_one()
            if count == len(pids):
                return
            time.sleep(0.02)
    pytest.fail("Expected real PostgreSQL advisory-lock waiters were not observed")


def owner_reconnect(runtime, payload):
    # Reconstruct the owner API/repository, not the test business inputs or grants.
    runtime.engine.dispose()
    replacement = create_engine(runtime.engine.url, pool_pre_ping=True)
    try:
        sessions = sessionmaker(replacement, expire_on_commit=False)
        service = EosOrganizationHistoryAdmissionService(
            sessions,
            runtime.oa,
            catalog=SqlAlchemyEosElectronicApprovalCatalogRepository(sessions),
            documents=SqlAlchemyEosElectronicApprovalDocumentRepository(sessions),
            policies=SqlAlchemyEosApprovalPolicyRepository(sessions),
        )
        app = FastAPI()
        app.state.eos_organization_history_admissions = service
        register_organization_history_admission_routes(app)
        with TestClient(app) as client:
            response = client.post(
                "/internal/v1/organization/history-admissions",
                json=payload,
                headers=service_headers(
                    "nex-ae-api", "nex-eos", runtime.tenant, "custodian"
                ),
            )
        assert response.status_code == 200, response.text
        return response.json()
    finally:
        replacement.dispose()


def owner_process_replay(runtime, payload):
    inputs = {
        "eos_url": runtime.engine.url.render_as_string(hide_password=False),
        "oa_url": runtime.restart_authority_url.render_as_string(hide_password=False),
        "tenant": runtime.tenant,
        "payload": payload,
    }
    result = subprocess.run(
        [sys.executable, __file__],
        input=json.dumps(inputs),
        check=False,
        capture_output=True,
        text=True,
        timeout=40,
        env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)},
    )
    assert result.returncode == 0, (
        f"Owner restart probe failed: exit {result.returncode}"
    )
    replay = json.loads(result.stdout)
    assert replay["process_id"] != os.getpid()
    return replay


def restart_probe():
    # Private DSNs travel over stdin, never command-line arguments or receipts.
    inputs = json.load(sys.stdin)
    eos, oa = create_engine(inputs["eos_url"]), create_engine(inputs["oa_url"])
    try:
        sessions = sessionmaker(oa, expire_on_commit=False)
        repository = SqlAlchemyOaAuthorizationRepository(sessions)
        source = OaSource(
            OaAuthorizationService(
                repository,
                OaEffectiveAuthorizationResolver(repository),
                SqlAlchemyOaTenantMembershipRegistry(
                    sessions, subject_registry=SqlAlchemyOaSubjectRegistry(sessions)
                ),
            )
        )
        runtime = SimpleNamespace(engine=eos, oa=source, tenant=inputs["tenant"])
        print(
            json.dumps(
                {
                    "process_id": os.getpid(),
                    "projection": owner_reconnect(runtime, inputs["payload"]),
                }
            )
        )
    finally:
        eos.dispose()
        oa.dispose()


@pytest.mark.parametrize("people", [1, 2])
def test_actual_public_creation_waits_before_lookup_then_replays_after_reconnect(
    owners, monkeypatch, people
):
    runtime, _, record = owners
    payload = draft_input(runtime, people=people)
    scope = f"electronic-approval-document:{runtime.tenant}:{payload['document_id']}"
    condition, pids, lookups = Condition(), [], []
    lookup = documents_module._document

    def observe_lookup(session, **identity):
        if (
            identity["tenant_id"] == runtime.tenant
            and identity["document_id"] == payload["document_id"]
        ):
            lookups.append(identity)
        return lookup(session, **identity)

    def observe_lock(connection, cursor, statement, parameters, context, many):
        if "pg_advisory_xact_lock" in statement and parameters.get("scope") == scope:
            pid = connection.exec_driver_sql("SELECT pg_backend_pid()").scalar_one()
            with condition:
                pids.append(pid)
                condition.notify_all()

    monkeypatch.setattr(documents_module, "_document", observe_lookup)
    event.listen(runtime.engine, "before_cursor_execute", observe_lock)
    try:
        with ThreadPoolExecutor(max_workers=4) as executor:
            with held_identity(runtime, payload["document_id"]):
                # Do not count the observer's own holder as a product request.
                pids.clear()
                futures = [
                    executor.submit(call, runtime, "POST", PREFIX, payload)
                    for _ in range(4)
                ]
                with condition:
                    assert condition.wait_for(lambda: len(pids) == 4, timeout=8)
                assert len(set(pids)) == 4
                wait_for_blocked(runtime, pids)
                assert not lookups and all(not future.done() for future in futures)
            responses = [future.result(timeout=20) for future in futures]
    finally:
        event.remove(runtime.engine, "before_cursor_execute", observe_lock)
    assert [response.status_code for response in responses] == [200] * 4, [
        response.text for response in responses
    ]
    bodies = [response.json() for response in responses]
    assert all(body == bodies[0] for body in bodies)
    assert bodies[0]["state"] == "DRAFT"
    unapproved = call(runtime, "GET", PREFIX + "/" + payload["document_id"])
    assert unapproved.status_code == 200 and unapproved.json()["admission"] is None
    before = stored(runtime, payload["document_id"])
    assert len(before["headers"]) == len(before["revisions"]) == 1
    assert owner_reconnect(runtime, payload) == bodies[0]
    first_restart = owner_process_replay(runtime, payload)
    second_restart = owner_process_replay(runtime, payload)
    assert first_restart["process_id"] != second_restart["process_id"]
    assert first_restart["projection"] == second_restart["projection"] == bodies[0]
    assert stored(runtime, payload["document_id"]) == before
    assert (
        call(runtime, "POST", PREFIX, {**payload, "revision_id": str(uuid4())}).json()
        == bodies[0]
    )
    for change in ({"title": "Changed replay"},):
        response = call(runtime, "POST", PREFIX, {**payload, **change})
        assert (
            response.status_code == 409
            and response.json()["error_code"] == "EA_DOCUMENT_CONFLICT"
        )
    assert call(runtime, "POST", PREFIX, payload, actor="worker").status_code == 403
    assert (
        call(
            runtime, "POST", PREFIX, {**payload, "owner_subject_id": "reviewer"}
        ).status_code
        == 422
    )
    assert (
        call(
            runtime, "GET", PREFIX + "/" + payload["document_id"], tenant="OTHER"
        ).status_code
        == 404
    )
    command = ElectronicApprovalDocumentRevisionInput(
        runtime.tenant,
        payload["document_id"],
        payload["revision_id"],
        payload["definition_id"],
        runtime.company,
        "reviewer",
        payload["title"],
        bodies[0]["current_revision"]["payload"],
    )
    with pytest.raises(documents_module.EosElectronicApprovalDocumentError) as failure:
        runtime.documents.create_draft(command)
    assert failure.value.error_code == "EA_DOCUMENT_CONFLICT"
    assert stored(runtime, payload["document_id"]) == before
    submitted = submit(runtime, bodies[0])
    result, _ = decide(
        runtime, submitted["approval_receipt"]["wc_publication"]["work_item"]
    )
    assert result.status_code == 200 and result.json()["case_state"] == "APPROVED"
    approved = call(runtime, "GET", PREFIX + "/" + payload["document_id"]).json()
    assert (
        approved["admission"]
        and approved["current_revision"]["content_hash"]
        == bodies[0]["current_revision"]["content_hash"]
    )
    record("concurrent_copy_count", 4)
    record("postgres_blocked_before_header_lookup", True)
    record("source_population_count", people)
    record("reconnect_immutable_snapshot_hash", digest(before))
    record("separate_owner_process_replays", 2)
    record("independent_wc_eos_approval_after_replay", True)


def test_actual_tenant_identity_locks_do_not_serialize_another_tenant(owners):
    first, make, record = owners
    second = make("MB" + uuid4().hex[:2].upper())
    one, two = draft_input(first), draft_input(second)
    two["document_id"] = one["document_id"]
    with ThreadPoolExecutor(max_workers=2) as executor:
        with held_identity(first, one["document_id"]):
            pending = executor.submit(call, first, "POST", PREFIX, one)
            other = executor.submit(call, second, "POST", PREFIX, two).result(
                timeout=15
            )
            assert other.status_code == 200, other.text
            assert not pending.done()
        assert pending.result(timeout=20).status_code == 200
    for runtime, payload in ((first, one), (second, two)):
        result = stored(runtime, payload["document_id"])
        assert len(result["headers"]) == len(result["revisions"]) == 1
        assert result["headers"][0]["tenant_id"] == runtime.tenant
    record("same_document_uuid_independent_tenant_locks", True)


def test_actual_competing_semantics_and_revision_collision_stay_conflicts(owners):
    runtime, _, record = owners
    payload = draft_input(runtime)
    start = Barrier(2)

    def create(title):
        start.wait(timeout=8)
        return call(runtime, "POST", PREFIX, {**payload, "title": title})

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(create, title)
            for title in ("First content", "Other content")
        ]
        results = [future.result(timeout=20) for future in futures]
    assert sorted(response.status_code for response in results) == [200, 409]
    before = stored(runtime, payload["document_id"])
    assert len(before["headers"]) == len(before["revisions"]) == 1
    collision = {**payload, "document_id": str(uuid4())}
    refused = call(runtime, "POST", PREFIX, collision)
    assert (
        refused.status_code == 409
        and refused.json()["error_code"] == "EA_DOCUMENT_CONFLICT"
    )
    assert stored(runtime, collision["document_id"]) == {"headers": [], "revisions": []}
    assert stored(runtime, payload["document_id"]) == before
    record("arbitrary_integrity_error_not_replay", True)


def test_actual_failure_between_header_and_revision_rolls_back_and_releases_lock(
    owners,
):
    runtime, _, record = owners
    payload = draft_input(runtime)
    injected = []

    def fail_revision(connection, cursor, statement, parameters, context, many):
        if (
            statement.startswith("INSERT INTO eos_ea_document_revision")
            and not injected
        ):
            injected.append(True)
            raise SQLAlchemyError("Controlled failure after header insertion")

    event.listen(runtime.engine, "before_cursor_execute", fail_revision)
    try:
        response = call(runtime, "POST", PREFIX, payload)
        assert response.status_code == 503, response.text
    finally:
        event.remove(runtime.engine, "before_cursor_execute", fail_revision)
    assert injected and stored(runtime, payload["document_id"]) == {
        "headers": [],
        "revisions": [],
    }
    with runtime.engine.connect() as connection:
        assert connection.execute(
            text("SELECT pg_try_advisory_xact_lock(hashtextextended(:scope,0))"),
            {
                "scope": f"electronic-approval-document:{runtime.tenant}:{payload['document_id']}"
            },
        ).scalar_one()
    first = call(runtime, "POST", PREFIX, payload)
    assert first.status_code == 200, first.text
    assert owner_reconnect(runtime, payload) == first.json()
    assert len(stored(runtime, payload["document_id"])["revisions"]) == 1
    record("header_revision_atomic_rollback_and_lock_release", True)


def test_actual_lock_timeout_is_unavailable_not_false_replay(owners):
    runtime, _, record = owners
    payload = draft_input(runtime)
    scope = f"electronic-approval-document:{runtime.tenant}:{payload['document_id']}"

    def bounded_lock(connection, cursor, statement, parameters, context, many):
        if "pg_advisory_xact_lock" in statement and parameters.get("scope") == scope:
            connection.exec_driver_sql("SET LOCAL lock_timeout='100ms'")

    with held_identity(runtime, payload["document_id"]):
        event.listen(runtime.engine, "before_cursor_execute", bounded_lock)
        try:
            failed = call(runtime, "POST", PREFIX, payload)
            assert failed.status_code == 503, failed.text
        finally:
            event.remove(runtime.engine, "before_cursor_execute", bounded_lock)
        assert stored(runtime, payload["document_id"]) == {
            "headers": [],
            "revisions": [],
        }
    assert call(runtime, "POST", PREFIX, payload).status_code == 200
    record("database_lock_timeout_fail_closed", True)


if __name__ == "__main__":
    restart_probe()
