"""Real owner composition with component OA/WC doubles, not installed acceptance."""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from nex_eos import (
    ELECTRONIC_APPROVAL_DOCUMENT_INVENTORY,
    EOS_BUSINESS_OPERATION_TABLE,
    EOS_OUTBOX_TABLE,
    ApprovalPolicyStageInput,
    ElectronicApprovalDocumentRevisionInput,
    EosDocumentSignoffError,
    OrganizationMembershipInput,
    OrgUnitInput,
    SqlAlchemyEosApprovalPolicyRepository,
    SqlAlchemyEosBusinessTransactionCoordinator,
    SqlAlchemyEosElectronicApprovalCatalogRepository,
    SqlAlchemyEosElectronicApprovalDocumentRepository,
    SqlAlchemyEosOrganizationRepository,
    SqlAlchemyEosProjectRepository,
    candidate_definition_input,
)
from nex_eos.electronic_approval_workflow import EosElectronicApprovalWorkflowService
from nex_eos.employee_directory import (
    EmployeeProfileInput,
    SqlAlchemyEosEmployeeDirectoryRepository,
)
from nex_eos.hr_approval_effects import (
    EosHrApprovalEffectObserver,
    EosHrEffectError,
    EosHrEffectSource,
    effect_requests,
)
from nex_runtime.hr_effect_contracts import HR_EFFECT_EVENT_TYPE, HR_EFFECT_HANDLER
from sqlalchemy import func, select
from test_nex_eos_mybee_document_signoff_finalization import (
    COMPANY_ID,
    HASH,
    NOW,
    POLICY_ID,
    TENANT,
    _delivery,
    _runtime,
)


def setup_product(engine=None, auth=None, wc=None, *, organization_effective_from=None):
    stages = (
        ApprovalPolicyStageInput("TEAM_LEAD"),
        ApprovalPolicyStageInput(
            None,
            routing_mode="AUTHORITY_ROLE",
            authority_role="hr_approver",
            line_type="CONSENT",
        ),
    )
    sessions, scoped, finalizer, router, authorization, wc, _ = _runtime(
        engine=engine, auth=auth, wc=wc, stages=stages
    )
    if auth is None:
        authorization.overrides = {
            "roles": ["TEAM_LEAD", "hr_approver"],
            "scopes": ["approval:decide", "approval:consent", "document:leave:submit"],
        }
    org = SqlAlchemyEosOrganizationRepository(sessions)
    organization_start = (
        NOW - timedelta(days=10)
        if organization_effective_from is None
        else organization_effective_from
    )
    root, team = str(uuid4()), str(uuid4())
    org.create_org_unit(
        OrgUnitInput(TENANT, root, "NURI", "Company", "COMPANY", organization_start)
    )
    org.create_org_unit(
        OrgUnitInput(
            TENANT,
            team,
            "UNIT-A",
            "Team",
            "TEAM",
            organization_start,
            parent_org_unit_id=root,
        )
    )
    org.assign_membership(
        OrganizationMembershipInput(
            TENANT,
            str(uuid4()),
            team,
            {"type": "oa.user", "id": "employee-1004"},
            organization_start,
        )
    )
    SqlAlchemyEosEmployeeDirectoryRepository(sessions).create_or_replay(
        EmployeeProfileInput(
            TENANT,
            "employee-1004",
            "EMP-1004",
            "Component employee",
            team,
            "Member",
            "employee@example.test",
            "010-0000-0000",
        )
    )
    finalizer._electronic_terminal_observer = EosHrApprovalEffectObserver(
        SqlAlchemyEosBusinessTransactionCoordinator(sessions, clock=lambda: NOW)
    )
    return SimpleNamespace(
        sessions=sessions,
        scoped=scoped,
        finalizer=finalizer,
        router=router,
        auth=authorization,
        wc=wc,
    )


def submit_document(
    runtime, operation="HR.DIRECT_ATTENDANCE.REQUEST", payload=None, *, candidates=None
):
    if payload is None:
        payload = {
            "exception_kind": "DIRECT_TO_SITE",
            "effective_from": "2026-11-12T09:00:00+09:00",
            "effective_until": "2026-11-12T18:00:00+09:00",
            "recognized_minutes": "420",
        }
    if operation == "HR.LEAVE.REQUEST":
        controls = {
            "leave_class": "SELECT",
            "leave_dates": "DATE_RANGE",
            "quantity_minutes": "NUMBER",
        }
    elif operation == "HR.FLEXIBLE_SCHEDULE.REQUEST":
        controls = {
            "policy_id": "TEXT",
            "effective_from": "DATE",
            "effective_until": "DATE",
        }
    else:
        controls = {
            "exception_kind": "SELECT",
            "effective_from": "TEXT",
            "effective_until": "TEXT",
            "recognized_minutes": "NUMBER",
        }
    template = {
        "template_kind": "FIELD_LIST",
        "title": {"default": "HR request", "editable": True, "required": True},
        "fields": [
            {
                "key": key,
                "label": key,
                "control": control,
                "required": key != "effective_until"
                or operation != "HR.FLEXIBLE_SCHEDULE.REQUEST",
                **({"options": [payload[key]]} if control == "SELECT" else {}),
            }
            for key, control in controls.items()
        ],
    }
    inventory = next(
        item
        for item in ELECTRONIC_APPROVAL_DOCUMENT_INVENTORY
        if item.document_type_code == operation
    )
    catalog = SqlAlchemyEosElectronicApprovalCatalogRepository(runtime.sessions)
    definition = catalog.append_definition(
        replace(
            candidate_definition_input(
                inventory,
                tenant_id=TENANT,
                catalog_version="component-input",
                actor_subject_id="catalog-admin",
            ),
            definition_id=str(uuid4()),
            definition_version=2,
            template_definition=template,
            handler_key=HR_EFFECT_HANDLER,
            oa_action="document:leave:submit",
            approval_policy_ref=POLICY_ID,
            activation_blockers=(),
        ),
        created_at=NOW,
    )
    for state in ("REVIEWED", "ADMITTED_INACTIVE", "ACTIVE"):
        definition = catalog.transition(
            tenant_id=TENANT,
            definition_id=definition["definition_id"],
            expected_version=definition["activation"]["version"],
            target_state=state,
            actor_subject_id="catalog-admin",
            remaining_blockers=(),
            effective_from=NOW - timedelta(days=1) if state == "ACTIVE" else None,
            changed_at=NOW,
        )
    documents = SqlAlchemyEosElectronicApprovalDocumentRepository(runtime.sessions)
    doc = documents.create_draft(
        ElectronicApprovalDocumentRevisionInput(
            TENANT,
            str(uuid4()),
            str(uuid4()),
            definition["definition_id"],
            COMPANY_ID,
            "employee-1004",
            "HR request",
            payload,
        ),
        created_at=NOW,
    )

    class Candidates:
        def list_eligible_candidates(self, **query):
            return [
                {
                    "subject_id": "approver-2001",
                    "display_name": "Component approver",
                    "position_type": query["position_type"],
                    "active": True,
                    "authority_hash": HASH,
                }
            ]

    workflow = EosElectronicApprovalWorkflowService(
        documents=documents,
        catalog=catalog,
        policies=SqlAlchemyEosApprovalPolicyRepository(runtime.sessions),
        candidates=candidates if candidates is not None else Candidates(),
        scoped_approvals=runtime.scoped,
        projects=SqlAlchemyEosProjectRepository(runtime.sessions),
    )
    result = workflow.submit(
        preview_hash=workflow.preview(
            tenant_id=TENANT,
            document_id=doc["document_id"],
            owner_subject_id="employee-1004",
            effective_at=NOW,
        )["preview_hash"],
        tenant_id=TENANT,
        document_id=doc["document_id"],
        owner_subject_id="employee-1004",
        expected_version=doc["version"],
        expected_revision=1,
        content_hash=doc["current_revision"]["content_hash"],
        selected_approvers=[{"stage_order": 1, "subject_id": "approver-2001"}],
        effective_at=NOW,
    )
    return result


def effect_rows(runtime):
    with runtime.sessions() as session:
        return (
            session.execute(
                select(EOS_OUTBOX_TABLE).where(
                    EOS_OUTBOX_TABLE.c.event_type == HR_EFFECT_EVENT_TYPE
                )
            )
            .mappings()
            .all()
        )


def approve(runtime, submitted, *, reject=False):
    first = runtime.finalizer.ingest_wc_delivery(
        _delivery(submitted["approval_receipt"]["wc_publication"]["work_item"])
    )
    assert first["case_state"] == "PENDING"
    assert effect_rows(runtime) == []
    delivery = _delivery(
        first["next_stage_publication"]["work_item"],
        principal="hr-reviewer",
        decision="REJECT" if reject else "APPROVE",
        suffix="2",
    )
    terminal = runtime.finalizer.ingest_wc_delivery(delivery)
    return terminal, delivery


def test_final_consent_creates_one_restricted_child_source_and_revoked_replay():
    runtime = setup_product()
    submitted = submit_document(runtime)
    terminal, delivery = approve(runtime, submitted)
    assert terminal["case_state"] == "APPROVED"
    rows = effect_rows(runtime)
    assert len(rows) == 1
    assert "recognized_minutes" not in str(rows[0]["event_payload"])
    source = EosHrEffectSource(runtime.sessions).get(
        tenant_id=TENANT, effect_id=rows[0]["business_operation_id"]
    )
    assert source.authority.effect.recognized_minutes == 420
    assert len(source.authority.decisions) == 2
    runtime.auth.active = False
    replay = runtime.finalizer.ingest_wc_delivery(delivery)
    assert replay["created"] is False and len(effect_rows(runtime)) == 1
    with pytest.raises(EosHrEffectError) as denied:
        EosHrEffectSource(runtime.sessions).get(
            tenant_id="other", effect_id=source.authority.effect_id
        )
    assert denied.value.status_code == 404


def test_rejection_never_creates_effect():
    runtime = setup_product()
    terminal, _ = approve(runtime, submit_document(runtime), reject=True)
    assert terminal["case_state"] == "REJECTED" and effect_rows(runtime) == []


def test_child_failure_rolls_back_terminal_document_and_decision(monkeypatch):
    runtime = setup_product()
    submitted = submit_document(runtime)

    def fail(*args, **kwargs):
        raise ValueError("child persistence failure")

    monkeypatch.setattr(
        runtime.finalizer._electronic_terminal_observer._coordinator,
        "execute_in_session",
        fail,
    )
    with pytest.raises(EosDocumentSignoffError):
        approve(runtime, submitted)
    with runtime.sessions() as session:
        from nex_eos import EOS_EA_DOCUMENT_TABLE, EOS_SCOPED_APPROVAL_CASE_TABLE

        assert (
            session.scalar(select(EOS_SCOPED_APPROVAL_CASE_TABLE.c.state)) == "PENDING"
        )
        assert session.scalar(select(EOS_EA_DOCUMENT_TABLE.c.state)) == "SUBMITTED"
        assert (
            session.scalar(
                select(func.count()).select_from(EOS_BUSINESS_OPERATION_TABLE)
            )
            == 1
        )
    assert effect_rows(runtime) == []


def test_leave_plan_has_only_effective_dated_reservation_and_use_inputs():
    runtime = setup_product()
    submitted = submit_document(
        runtime,
        "HR.LEAVE.REQUEST",
        {
            "leave_class": "ANNUAL_LEAVE",
            "leave_dates": {"start": "2026-11-12", "end": "2026-11-13"},
            "quantity_minutes": "300",
        },
    )
    approve(runtime, submitted)
    assert len(effect_rows(runtime)) == 2
    source = EosHrEffectSource(runtime.sessions).get(
        tenant_id=TENANT, effect_id=effect_rows(runtime)[0]["business_operation_id"]
    )
    assert source.authority.effect.quantity_minutes == 300
    assert not hasattr(source.authority.effect, "event_kind")


@pytest.mark.parametrize("quantity", ["0", "1.5", "1441"])
def test_non_integral_or_unbounded_leave_request_is_rejected(quantity):
    with pytest.raises(ValueError):
        effect_requests(
            {
                "handler_key": HR_EFFECT_HANDLER,
                "document_type_code": "HR.LEAVE.REQUEST",
            },
            {
                "leave_class": "ANNUAL_LEAVE",
                "leave_dates": {"start": "2026-11-12", "end": "2026-11-13"},
                "quantity_minutes": quantity,
            },
        )
