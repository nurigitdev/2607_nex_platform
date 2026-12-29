"""Actual OA/WC/EOS/HR commands and signed TLS read, not installed activation."""

import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from nex_eos import (
    PositionAssignmentInput,
    PositionInput,
    SqlAlchemyEosOrganizationRepository,
)
from nex_eos.business_proposal_approval import EosOrganizationApprovalAuthoritySource
from nex_eos.business_transactions import SqlAlchemyEosBusinessTransactionCoordinator
from nex_eos.document_signoff import EosDocumentSignoffError
from nex_eos.electronic_approval_catalog import (
    SqlAlchemyEosElectronicApprovalCatalogRepository,
)
from nex_eos.electronic_approval_workflow import ElectronicApprovalWorkflowError
from nex_eos.employee_directory import SqlAlchemyEosEmployeeDirectoryRepository
from nex_eos.hr_approval_effects import (
    EosHrApprovalEffectObserver,
    EosHrApprovalEffectSource,
    EosHrCancellationSource,
    EosHrEffectSource,
)
from nex_eos.hr_leave_cancellation import EosHrLeaveCancellationService
from nex_eos.hr_leave_cancellation_basis import EosHrLeaveBasisError
from nex_eos.hr_workforce_api import register_hr_workforce_routes
from nex_hr.leave_cancellation_basis import HrLeaveCancellationBasisSource
from nex_runtime.hr_effect_contracts import HR_EFFECT_READ_SCOPE, HrEffectSource
from nex_runtime.hr_leave_cancellation_contracts import HrLeaveCancellationSource
from nex_runtime.service_token_admission import ServiceTokenAdmissionRuntime
from sqlalchemy import text
from test_nex_eos_mybee_document_signoff_finalization import (
    NOW,
    POLICY_ID,
    TENANT,
)
from test_nex_eos_mybee_w80_ca00za9h4a_requester_authority import (
    ComponentMembershipAuthority,
)
from test_nex_eos_mybee_w80_ca00za9i1_cancellation_catalog import definition_input
from test_nex_hr_mybee_w80_ca00za9cb_postgres import opening, public
from test_nex_hr_mybee_w80_ca00za9cb_postgres import owner_component as _owner_component
from test_nex_hr_mybee_w80_ca00za9i2a_basis_api import signed_app
from test_nex_hr_mybee_w80_ca00za9i2a_postgres import (
    approve_original,
    authorize_reader,
    make_resolver,
    owner_https,
    request_for,
)
from test_nex_runtime_mybee_w80_ca00za9i1_cancellation_contracts import policy
from test_nex_runtime_service_token_admission import _token, _verifier
from test_nex_runtime_service_token_admission import signing_runtime as _signing_runtime
from test_platform_mybee_w80_ca00za9c_postgres import persisted_wc_delivery

owner_component = _owner_component
signing_runtime = _signing_runtime
pytestmark = pytest.mark.skipif(
    os.getenv("NEX_MYBEE_W80_CA00ZA9I2_POSTGRES") != "1",
    reason="Explicit four-owner cancellation gate is disabled",
)
SELECTED = [{"stage_order": 1, "subject_id": "approver-2001"}]


def candidates_source(runtime):
    org = SqlAlchemyEosOrganizationRepository(runtime.eos.sessions)
    team = SqlAlchemyEosEmployeeDirectoryRepository(runtime.eos.sessions).get_profile(
        tenant_id=TENANT, subject_id="employee-1004"
    )["org_unit_id"]
    position = str(uuid4())
    org.create_position(PositionInput(TENANT, position, "TEAM_LEAD", team))
    org.assign_position(
        PositionAssignmentInput(
            TENANT,
            str(uuid4()),
            position,
            {"type": "oa.user", "id": "approver-2001"},
            NOW - timedelta(days=1),
        )
    )
    membership = ComponentMembershipAuthority(
        SimpleNamespace(memberships=runtime.memberships, oa=runtime.eos.auth)
    )
    return EosOrganizationApprovalAuthoritySource(
        org, membership, effective_authorization_source=runtime.eos.auth
    )


@contextmanager
def product(runtime, signing, directory, *, applied=True, days=1):
    assert public(runtime, opening()).status_code == 200
    candidates = candidates_source(runtime)
    messages = approve_original(runtime, days=days, candidates=candidates)
    authorize_reader(runtime)
    source, request = request_for(runtime, messages)
    if applied:
        for message in messages:
            runtime.wired.transport.publish(message)
    state = SimpleNamespace(now=NOW + timedelta(hours=2))
    hr = HrLeaveCancellationBasisSource(
        runtime.owners["nex-hr"][1], clock=lambda: state.now
    )
    app = signed_app(SimpleNamespace(source=hr), signing)
    with owner_https(app, directory) as (address, context):
        basis = make_resolver(runtime, address, context, signing, state)
        service = EosHrLeaveCancellationService(
            runtime.eos.sessions,
            basis,
            candidates,
            runtime.eos.scoped,
            clock=lambda: state.now,
        )
        runtime.eos.finalizer._electronic_terminal_observer = (
            EosHrApprovalEffectObserver(
                SqlAlchemyEosBusinessTransactionCoordinator(
                    runtime.eos.sessions, clock=lambda: state.now
                ),
                cancellation=service,
            )
        )
        rules = policy(approval_policy_id=POLICY_ID)
        catalog = SqlAlchemyEosElectronicApprovalCatalogRepository(runtime.eos.sessions)
        definition = catalog.append_definition(
            replace(definition_input(rules=rules), activation_blockers=()),
            created_at=NOW,
        )
        for status in ("REVIEWED", "ADMITTED_INACTIVE"):
            definition = catalog.transition(
                tenant_id=TENANT,
                definition_id=definition["definition_id"],
                expected_version=definition["activation"]["version"],
                target_state=status,
                actor_subject_id="catalog-owner",
                remaining_blockers=(),
                changed_at=NOW,
            )
        yield SimpleNamespace(
            service=service,
            definition=definition,
            request=request,
            source=source,
            messages=messages,
            state=state,
            catalog=catalog,
        )


def draft(product, **changes):
    return product.service.create_draft(
        tenant_id=TENANT,
        actor_subject_id="employee-1004",
        document_id=str(uuid4()),
        revision_id=str(uuid4()),
        definition_id=product.definition["definition_id"],
        title="Cancel selected leave",
        request={**product.request, **changes},
    )


def submit(product, document):
    value = product.service.preview(
        tenant_id=TENANT,
        actor_subject_id="employee-1004",
        document_id=document["document_id"],
        selected_approvers=SELECTED,
    )
    return product.service.submit(
        tenant_id=TENANT,
        actor_subject_id="employee-1004",
        document_id=document["document_id"],
        selected_approvers=SELECTED,
        preview_hash=value["preview"].preview_hash,
        expected_version=document["version"],
        expected_revision=document["current_revision_no"],
        content_hash=document["current_revision"]["content_hash"],
    )


def approve(runtime, submitted):
    first = runtime.eos.finalizer.ingest_wc_delivery(
        persisted_wc_delivery(
            runtime.wc,
            runtime.claims,
            runtime.decisions,
            submitted["approval_receipt"]["wc_publication"]["work_item"],
            "approver-2001",
        )
    )
    terminal = persisted_wc_delivery(
        runtime.wc,
        runtime.claims,
        runtime.decisions,
        first["next_stage_publication"]["work_item"],
        "hr-reviewer",
    )
    return terminal


def test_actual_preview_submit_independent_consent_source_replay_and_unchanged_hr(
    owner_component, signing_runtime, tmp_path, monkeypatch
):
    runtime = owner_component
    with product(runtime, signing_runtime, tmp_path) as p:
        document = draft(p)
        preview = p.service.preview(
            tenant_id=TENANT,
            actor_subject_id="employee-1004",
            document_id=document["document_id"],
            selected_approvers=SELECTED,
        )["preview"]
        assert preview.ready_to_submit and preview.entitlement_period_start.year == 2026
        before = p.source.get(
            tenant_id=TENANT, effect_id=p.messages[0].business_operation_id
        )
        with runtime.owners["nex-hr"][1]() as session:
            ledger_before = session.scalar(
                text("SELECT count(*) FROM hr_leave_balance_event")
            )
        submitted = submit(p, document)
        terminal = approve(runtime, submitted)
        result = runtime.eos.finalizer.ingest_wc_delivery(terminal)
        assert result["case_state"] == "APPROVED"
        from nex_runtime.hr_leave_cancellation_contracts import (
            hr_leave_cancellation_identity,
        )

        effect_id = hr_leave_cancellation_identity(TENANT, document["document_id"], 1)
        reader = EosHrCancellationSource(runtime.eos.sessions)
        source = reader.get(tenant_id=TENANT, effect_id=effect_id)
        app = FastAPI()
        app.state.service_token_admission = ServiceTokenAdmissionRuntime(
            expected_audience="nex-eos",
            rollout_profile="SIGNED_ONLY",
            signed_verifier=_verifier(signing_runtime),
            clock=lambda: 600,
        )
        app.state.eos_hr_approval_effect_source = EosHrApprovalEffectSource(
            runtime.eos.sessions
        )
        register_hr_workforce_routes(app)
        directory = tmp_path / "eos-source"
        directory.mkdir()
        with (
            owner_https(app, directory) as (address, tls),
            httpx.Client(verify=tls, timeout=5) as client,
        ):
            token = _token(
                signing_runtime,
                aud="nex-eos",
                sub="service:nex-hr",
                service_id="nex-hr",
                scope="service:call " + HR_EFFECT_READ_SCOPE,
            )
            headers = {"Authorization": "Bearer " + token, "X-NeX-Tenant-Id": TENANT}
            path = "/internal/v1/hr/approval-effects/" + str(effect_id)
            response = client.get(address + path, headers=headers)
            assert response.status_code == 200, response.text
            assert HrLeaveCancellationSource.model_validate(response.json()) == source
            assert response.headers["Cache-Control"] == "no-store"
            assert (
                client.get(
                    address + path, headers={**headers, "X-NeX-Tenant-Id": "foreign"}
                ).status_code
                == 404
            )
            original_response = client.get(
                address
                + "/internal/v1/hr/approval-effects/"
                + p.messages[0].business_operation_id,
                headers=headers,
            )
            assert original_response.status_code == 200
            assert HrEffectSource.model_validate(original_response.json()) == before
        assert [row.line_type for row in source.authority.decisions] == [
            "APPROVAL",
            "CONSENT",
        ]
        assert source.authority.targets[0].quantity_minutes == 100
        assert source.delivery.event_payload.effect_id == effect_id
        runtime.eos.finalizer.ingest_wc_delivery(terminal)
        assert reader.get(tenant_id=TENANT, effect_id=effect_id) == source
        from nex_eos.approval_policies import SqlAlchemyEosApprovalPolicyRepository

        repository = SqlAlchemyEosApprovalPolicyRepository(runtime.eos.sessions)
        approved_policy = repository.get_policy(
            tenant_id=TENANT, approval_policy_id=POLICY_ID
        )
        for mode in ("missing", "decisions", "hash"):
            broken = {**approved_policy}
            if mode == "decisions":
                extra = {**broken["stages"][-1], "stage_order": 3, "line_order": 2}
                broken["stages"] = [*broken["stages"], extra]
            elif mode == "hash":
                broken["policy_hash"] = "sha256:" + "0" * 64
            with monkeypatch.context() as fault:
                fault.setattr(
                    SqlAlchemyEosApprovalPolicyRepository,
                    "get_policy",
                    lambda *_, replacement=(None if mode == "missing" else broken), **__: (
                        replacement
                    ),
                )
                with pytest.raises(ValueError):
                    reader.get(tenant_id=TENANT, effect_id=effect_id)
        assert (
            p.source.get(
                tenant_id=TENANT, effect_id=p.messages[0].business_operation_id
            )
            == before
        )
        with runtime.owners["nex-hr"][1]() as session:
            assert (
                session.scalar(text("SELECT count(*) FROM hr_leave_balance_event"))
                == ledger_before
            )
        with pytest.raises(ValueError):
            EosHrEffectSource(runtime.eos.sessions).get(
                tenant_id=TENANT, effect_id=effect_id
            )
        assert (
            p.catalog.get_definition(
                tenant_id=TENANT, definition_id=p.definition["definition_id"]
            )["activation"]["state"]
            == "ADMITTED_INACTIVE"
        )


def test_actual_distinct_cancellations_serialize_and_count_undelivered(
    owner_component, signing_runtime, tmp_path
):
    runtime = owner_component
    with product(runtime, signing_runtime, tmp_path) as p:
        targets = [{**p.request["targets"][0], "quantity_minutes": 200}]
        left, right = draft(p, targets=targets), draft(p, targets=targets)
        deliveries = [approve(runtime, submit(p, doc)) for doc in (left, right)]

        def finalize(delivery):
            try:
                return runtime.eos.finalizer.ingest_wc_delivery(delivery)["case_state"]
            except EosDocumentSignoffError as exc:
                return exc.error_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(finalize, deliveries))
        assert sorted(results) == ["APPROVED", "HR_CANCELLATION_QUANTITY_EXCEEDED"]
        with runtime.eos.sessions() as session:
            assert (
                session.scalar(
                    text(
                        "SELECT count(*) FROM eos_business_operation WHERE operation='HR.LEAVE.CANCEL'"
                    )
                )
                == 1
            )
            assert (
                session.scalar(
                    text(
                        "SELECT count(*) FROM eos_outbox o JOIN eos_business_operation b USING(tenant_id,business_operation_id) WHERE b.operation='HR.LEAVE.CANCEL' AND o.delivery_state='PENDING'"
                    )
                )
                == 1
            )
            assert (
                session.scalar(
                    text(
                        "SELECT count(*) FROM eos_ea_document WHERE document_type_code='HR.LEAVE.CANCEL' AND state='SUBMITTED'"
                    )
                )
                == 1
            )
        with pytest.raises(EosHrLeaveBasisError, match="remaining original"):
            submit(p, draft(p, targets=targets))


def reject_delivery(runtime, item, principal):
    result = runtime.decisions.decide(
        tenant_id=TENANT,
        approval_work_item_id=item["approval_work_item_id"],
        decision="REJECT",
        decided_by=principal,
        decision_comment="Separate request rejected",
    )
    terminal = runtime.wc.get(
        tenant_id=TENANT, approval_work_item_id=item["approval_work_item_id"]
    )
    outbox = next(
        row
        for row in runtime.wc.list_pending_approval_events(limit=100)
        if row["decision_id"] == result["decision"]["decision_id"]
    )
    return {
        "schema_version": "wc_approval_delivery.v1",
        "outbox_id": outbox["outbox_id"],
        "work_item": terminal,
        "decision": result["decision"],
        "event": outbox["event_payload"],
    }


def test_actual_rejection_pending_and_current_oa_revocation(
    owner_component, signing_runtime, tmp_path
):
    runtime = owner_component
    with product(runtime, signing_runtime, tmp_path, applied=False) as p:
        document = draft(p)
        with pytest.raises(EosHrLeaveBasisError, match="pending"):
            submit(p, document)
        runtime.wired.transport.publish(p.messages[0])
        with pytest.raises(ElectronicApprovalWorkflowError):
            p.service.preview(
                tenant_id=TENANT,
                actor_subject_id="employee-1004",
                document_id=document["document_id"],
                selected_approvers=[{"stage_order": 1, "subject_id": "employee-1004"}],
            )
        with pytest.raises(EosHrLeaveBasisError) as foreign:
            p.service.preview(
                tenant_id="foreign-tenant",
                actor_subject_id="employee-1004",
                document_id=document["document_id"],
                selected_approvers=SELECTED,
            )
        assert foreign.value.status_code == 404
        submitted = submit(p, document)
        delivery = reject_delivery(
            runtime,
            submitted["approval_receipt"]["wc_publication"]["work_item"],
            "approver-2001",
        )
        assert (
            runtime.eos.finalizer.ingest_wc_delivery(delivery)["case_state"]
            == "REJECTED"
        )
        runtime.eos.finalizer.ingest_wc_delivery(delivery)
        active = submit(p, draft(p))
        final = approve(runtime, active)
        membership = runtime.memberships.get_membership(
            tenant_id=TENANT, subject_id="employee-1004"
        )
        runtime.memberships.replace_authority(
            tenant_id=TENANT,
            subject_id="employee-1004",
            payload={
                "expected_revision": membership["membership"]["revision"],
                "roles": ["EMPLOYEE"],
                "scopes": ["document:leave:submit"],
            },
        )
        with pytest.raises(EosDocumentSignoffError) as denied:
            runtime.eos.finalizer.ingest_wc_delivery(final)
        assert denied.value.status_code == 403
        with runtime.eos.sessions() as session:
            assert (
                session.scalar(
                    text(
                        "SELECT count(*) FROM eos_business_operation WHERE operation='HR.LEAVE.CANCEL'"
                    )
                )
                == 0
            )


def test_actual_submit_ack_loss_restart_and_revision_binding(
    owner_component, signing_runtime, tmp_path, monkeypatch
):
    runtime = owner_component
    with product(runtime, signing_runtime, tmp_path) as p:
        original = draft(p)
        document = p.service.revise_draft(
            tenant_id=TENANT,
            actor_subject_id="employee-1004",
            document_id=original["document_id"],
            revision_id=str(uuid4()),
            title="Updated reason",
            request={**p.request, "reason": "Changed before submit"},
            expected_version=1,
            expected_revision=1,
        )
        assert document["current_revision_no"] == 2
        create = runtime.eos.scoped._wc_client.create_or_get

        def lost(item):
            create(item)
            raise TimeoutError("ACK loss after WC commit")

        monkeypatch.setattr(runtime.eos.scoped._wc_client, "create_or_get", lost)
        with pytest.raises(RuntimeError):
            submit(p, document)
        monkeypatch.setattr(runtime.eos.scoped._wc_client, "create_or_get", create)
        # Reconstructed process uses committed revision/case, not a preview regenerated from DRAFT.
        p.service = EosHrLeaveCancellationService(
            runtime.eos.sessions,
            p.service._basis,
            p.service._candidates,
            runtime.eos.scoped,
            clock=lambda: p.state.now,
        )
        result = p.service.submit(
            tenant_id=TENANT,
            actor_subject_id="employee-1004",
            document_id=document["document_id"],
            selected_approvers=SELECTED,
            preview_hash="sha256:" + "0" * 64,
            expected_version=2,
            expected_revision=2,
            content_hash=document["current_revision"]["content_hash"],
        )
        assert result["approval_receipt"]["wc_publication"]["work_item"][
            "approval_work_item_id"
        ]
        with pytest.raises(EosHrLeaveBasisError):
            p.service.submit(
                tenant_id=TENANT,
                actor_subject_id="employee-1004",
                document_id=document["document_id"],
                selected_approvers=[],
                preview_hash="sha256:" + "0" * 64,
                expected_version=2,
                expected_revision=2,
                content_hash=document["current_revision"]["content_hash"],
            )
        with pytest.raises(EosHrLeaveBasisError):
            p.service.submit(
                tenant_id=TENANT,
                actor_subject_id="employee-1004",
                document_id=document["document_id"],
                selected_approvers=SELECTED,
                preview_hash="sha256:" + "0" * 64,
                expected_version=1,
                expected_revision=1,
                content_hash=document["current_revision"]["content_hash"],
            )
        with runtime.eos.sessions() as session:
            assert (
                session.scalar(
                    text(
                        "SELECT count(*) FROM eos_ea_document_revision WHERE document_id=:doc"
                    ),
                    {"doc": document["document_id"]},
                )
                == 2
            )
            assert (
                session.scalar(
                    text(
                        "SELECT count(*) FROM eos_scoped_approval_case WHERE subject_revision=2"
                    )
                )
                == 1
            )


def test_actual_atomic_rollback_stale_submit_and_index_inventory(
    owner_component, signing_runtime, tmp_path, monkeypatch
):
    runtime = owner_component
    with product(runtime, signing_runtime, tmp_path) as p:
        document = draft(p)
        preview = p.service.preview(
            tenant_id=TENANT,
            actor_subject_id="employee-1004",
            document_id=document["document_id"],
            selected_approvers=SELECTED,
        )["preview"]
        kwargs = {
            "tenant_id": TENANT,
            "actor_subject_id": "employee-1004",
            "document_id": document["document_id"],
            "selected_approvers": SELECTED,
            "expected_version": 1,
            "expected_revision": 1,
            "content_hash": document["current_revision"]["content_hash"],
        }
        with pytest.raises(EosHrLeaveBasisError, match="stale"):
            p.service.submit(**kwargs, preview_hash="sha256:" + "0" * 64)
        persist = runtime.eos.scoped.request_case_in_session

        def fail(*args, **kw):
            persist(*args, **kw)
            raise RuntimeError("Crash after owner case write before commit")

        monkeypatch.setattr(runtime.eos.scoped, "request_case_in_session", fail)
        with pytest.raises(RuntimeError, match="Crash"):
            p.service.submit(**kwargs, preview_hash=preview.preview_hash)
        with runtime.eos.sessions() as session:
            assert (
                session.scalar(
                    text("SELECT state FROM eos_ea_document WHERE document_id=:doc"),
                    {"doc": document["document_id"]},
                )
                == "DRAFT"
            )
            assert (
                session.scalar(
                    text(
                        "SELECT count(*) FROM eos_scoped_approval_case WHERE subject_ref LIKE :ref"
                    ),
                    {"ref": "%" + document["document_id"] + "%"},
                )
                == 0
            )
            session.execute(text("SET LOCAL enable_seqscan=off"))
            plan = session.scalars(
                text(
                    "EXPLAIN SELECT result_json FROM eos_business_operation WHERE tenant_id=:tenant AND operation='HR.LEAVE.CANCEL' AND commit_state='COMMITTED' AND ((result_json -> 'hr_effect_authority') ->> 'original_document_id')=:doc"
                ),
                {"tenant": TENANT, "doc": p.request["original_document_id"]},
            ).all()
            assert any("ix_eos_hr_cancellation_original" in row for row in plan)
        monkeypatch.setattr(runtime.eos.scoped, "request_case_in_session", persist)
        terminal = approve(
            runtime, p.service.submit(**kwargs, preview_hash=preview.preview_hash)
        )
        from nex_eos import hr_leave_cancellation as cancellation_module

        require = cancellation_module.require_cancellation_definition
        original_definition, rules, approval = require(
            runtime.eos.sessions, TENANT, document["definition_id"]
        )
        for fault, code in (
            ("pending", "ORIGINAL_EFFECT_PENDING"),
            ("definition", "HR_CANCELLATION_DEFINITION_CHANGED"),
            ("policy", "HR_CANCELLATION_POLICY_CHANGED"),
            ("blocked", "HR_CANCELLATION_BLOCKED"),
            ("decisions", "HR_CANCELLATION_DECISIONS_INCOMPLETE"),
        ):
            # Negative dependency faults only: never replace a positive authority.
            with monkeypatch.context() as broken:
                if fault == "pending":
                    broken.setattr(
                        p.service._basis,
                        "resolve",
                        lambda **_: SimpleNamespace(entitlement=None),
                    )
                elif fault == "definition":
                    broken.setattr(
                        cancellation_module,
                        "require_cancellation_definition",
                        lambda *_: (
                            {
                                **original_definition,
                                "definition_digest": "sha256:" + "0" * 64,
                            },
                            rules,
                            approval,
                        ),
                    )
                elif fault == "policy":
                    broken.setattr(
                        cancellation_module,
                        "require_cancellation_definition",
                        lambda *_: (
                            original_definition,
                            rules,
                            {**approval, "policy_hash": "sha256:" + "0" * 64},
                        ),
                    )
                elif fault == "blocked":
                    broken.setattr(
                        p.service,
                        "_facts_preview",
                        lambda *_: SimpleNamespace(ready_to_submit=False),
                    )
                else:
                    stages = cancellation_module._stages(approval)
                    broken.setattr(
                        cancellation_module,
                        "_stages",
                        lambda _, values=stages: values + [values[-1]],
                    )
                with pytest.raises(EosDocumentSignoffError) as rejected:
                    runtime.eos.finalizer.ingest_wc_delivery(terminal)
                assert rejected.value.error_code == code
        coordinator = runtime.eos.finalizer._electronic_terminal_observer._coordinator
        execute = coordinator.execute_in_session

        def child_crash(*args, **kw):
            execute(*args, **kw)
            raise RuntimeError("Crash after child and outbox before commit")

        monkeypatch.setattr(coordinator, "execute_in_session", child_crash)
        with pytest.raises(EosDocumentSignoffError):
            runtime.eos.finalizer.ingest_wc_delivery(terminal)
        with runtime.eos.sessions() as session:
            assert (
                session.scalar(
                    text(
                        "SELECT count(*) FROM eos_business_operation WHERE operation='HR.LEAVE.CANCEL'"
                    )
                )
                == 0
            )
            assert (
                session.scalar(
                    text("SELECT state FROM eos_ea_document WHERE document_id=:doc"),
                    {"doc": document["document_id"]},
                )
                == "SUBMITTED"
            )
        monkeypatch.setattr(coordinator, "execute_in_session", execute)
        assert (
            runtime.eos.finalizer.ingest_wc_delivery(terminal)["case_state"]
            == "APPROVED"
        )


def test_actual_retroactive_default_and_owner_definition_guards(
    owner_component, signing_runtime, tmp_path, monkeypatch
):
    runtime = owner_component
    with product(runtime, signing_runtime, tmp_path) as p:
        document = draft(p)
        with pytest.raises(
            ElectronicApprovalWorkflowError, match="preparation admission"
        ):
            p.service._workflow(runtime.eos.sessions).submit(
                tenant_id=TENANT,
                document_id=document["document_id"],
                owner_subject_id="employee-1004",
                expected_version=1,
                expected_revision=1,
                content_hash=document["current_revision"]["content_hash"],
                effective_at=p.state.now,
                preview_hash="sha256:" + "0" * 64,
                selected_approvers=SELECTED,
            )
        with pytest.raises(EosHrLeaveBasisError) as foreign:
            p.service.preview(
                tenant_id=TENANT,
                actor_subject_id="another-employee",
                document_id=document["document_id"],
                selected_approvers=SELECTED,
            )
        assert foreign.value.status_code == 404
        from nex_eos.electronic_approval_documents import (
            ElectronicApprovalDocumentRevisionInput,
            EosElectronicApprovalDocumentError,
            SqlAlchemyEosElectronicApprovalDocumentRepository,
        )

        with pytest.raises(EosElectronicApprovalDocumentError):
            SqlAlchemyEosElectronicApprovalDocumentRepository(
                runtime.eos.sessions
            ).create_draft(
                ElectronicApprovalDocumentRevisionInput(
                    TENANT,
                    str(uuid4()),
                    str(uuid4()),
                    p.definition["definition_id"],
                    document["company_id"],
                    "employee-1004",
                    "No public inactive bypass",
                    p.request,
                ),
                created_at=p.state.now,
            )
        p.state.now = NOW + timedelta(days=2)
        preview = p.service.preview(
            tenant_id=TENANT,
            actor_subject_id="employee-1004",
            document_id=document["document_id"],
            selected_approvers=SELECTED,
        )["preview"]
        assert not preview.ready_to_submit and preview.blocking_codes == (
            "RETROACTIVE_DISABLED",
        )
        with pytest.raises(EosHrLeaveBasisError, match="blocked"):
            submit(p, document)


def test_actual_multiday_subset_and_unsupported_snapshot_isolation(
    owner_component, signing_runtime, tmp_path
):
    from nex_eos.hr_leave_cancellation import committed_quantities
    from nex_runtime.hr_leave_cancellation_contracts import HrLeaveCancellationRequest
    from sqlalchemy.orm import sessionmaker

    runtime = owner_component
    with product(runtime, signing_runtime, tmp_path, days=2) as p:
        submitted = submit(p, draft(p))
        assert (
            runtime.eos.finalizer.ingest_wc_delivery(approve(runtime, submitted))[
                "case_state"
            ]
            == "APPROVED"
        )
        selection = draft(p, targets=p.request["targets"][:1])
        preview = p.service.preview(
            tenant_id=TENANT,
            actor_subject_id="employee-1004",
            document_id=selection["document_id"],
            selected_approvers=SELECTED,
        )["preview"]
        assert (
            preview.ready_to_submit
            and preview.targets[0].committed_cancelled_minutes == 100
        )
        isolated = sessionmaker(
            bind=runtime.owners["nex-eos"][0].execution_options(
                isolation_level="REPEATABLE READ"
            )
        )
        with (
            isolated.begin() as session,
            pytest.raises(EosHrLeaveBasisError) as refused,
        ):
            committed_quantities(
                session,
                tenant=TENANT,
                request=HrLeaveCancellationRequest.model_validate(p.request),
                lock=True,
            )
        assert refused.value.error_code == "HR_CANCELLATION_ISOLATION_UNSUPPORTED"
