"""Real owner decisions over component transports, not installed/DB ACK proof."""

import json
from copy import deepcopy
from io import BytesIO
from urllib.error import HTTPError
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_ae_api.approval_decision_event_api import (
    ApprovalDecisionEventError,
    EosProductApprovalReceiptAdmission,
    HttpEosBusinessApprovalDecisionClient,
    _electronic_document_receipt,
    register_approval_decision_event_routes,
)
from nex_ae_api.product_preparation_persistence import (
    ProductPreparationPersistenceError,
    SqlAlchemyGeneralizedWaitEventRepository,
)
from nex_eos.business_proposal_approval import EosOrganizationApprovalAuthoritySource
from nex_eos.document_signoff import EOS_DOCUMENT_SIGNOFF_CONTEXT_TABLE
from nex_wc.approval_event_delivery import HttpAeApprovalEventClient
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from test_ae_mybee_w70_cp_m1_e2e_fx_01b6b1a2_persistence import _SCHEMA
from test_nex_eos_mybee_w80_ca00za9h2_history_admission import (
    build_runtime,
    create_draft,
    decide,
    service_headers,
    submit,
)
from test_nex_eos_mybee_w80_ca00za9h4a_requester_authority import (
    ComponentMembershipAuthority,
)
from test_nex_eos_mybee_w80_ca00za9h4b_review_projection import ordinary_document_draft


class OwnerBridge:
    def __init__(self, target):
        self.target = target
        self.mutate = None
        self.last_body = None

    def __call__(self, request, **_kwargs):
        response = self.target.post(
            "/internal/v1/approval-decision-events",
            headers=dict(request.header_items()),
            content=request.data,
        )
        body = response.json()
        if response.status_code == 200 and self.mutate:
            self.mutate(body)
        self.last_body = deepcopy(body)
        stream = BytesIO(json.dumps(body).encode())
        if response.status_code != 200:
            raise HTTPError(
                request.full_url, response.status_code, "owner denied", {}, stream
            )
        return stream


@pytest.fixture
def owner():
    runtime = build_runtime(stages=("TEAM_LEAD", "CEO"))
    runtime.eos.app.state.eos_electronic_approval_workflow._candidates = (
        EosOrganizationApprovalAuthoritySource(
            runtime.org,
            ComponentMembershipAuthority(runtime),
            effective_authorization_source=runtime.oa,
        )
    )
    ae_engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    with ae_engine.begin() as connection:
        for statement in _SCHEMA:
            connection.execute(text(statement))
    runtime.waits = SqlAlchemyGeneralizedWaitEventRepository(sessionmaker(ae_engine))
    runtime.ae_engine = ae_engine
    runtime.eos_bridge = OwnerBridge(runtime.eos)
    token = service_headers("nex-ae-api", "nex-eos", runtime.tenant, "nex-ae-api")[
        "Authorization"
    ].removeprefix("Bearer ")
    runtime.eos_client = HttpEosBusinessApprovalDecisionClient(
        base_url="http://eos.component",
        service_token=token,
        opener=runtime.eos_bridge,
    )
    runtime.admission = EosProductApprovalReceiptAdmission(
        eos_client=runtime.eos_client,
        wait_contexts=runtime.waits,
        product_events=None,
    )
    app = FastAPI()
    register_approval_decision_event_routes(app, admission=runtime.admission)
    runtime.ae_delivery = TestClient(app)
    runtime.ae_bridge = OwnerBridge(runtime.ae_delivery)
    token = service_headers("nex-wc", "nex-ae-api", runtime.tenant, "nex-wc")[
        "Authorization"
    ].removeprefix("Bearer ")
    runtime.wc_client = HttpAeApprovalEventClient(
        base_url="http://ae.component",
        service_token=token,
        opener=runtime.ae_bridge,
    )
    try:
        yield runtime
    finally:
        ae_engine.dispose()
        runtime.engine.dispose()


def pending(owner, kind="history"):
    draft = (
        create_draft(owner)[0] if kind == "history" else ordinary_document_draft(owner)
    )
    document = submit(owner, draft, reviewers=("reviewer", "ceo"))
    return document, document["approval_receipt"]["wc_publication"]["work_item"]


def final_delivery(owner, kind="history", *, decision="APPROVE"):
    document, item = pending(owner, kind)
    _, first = decide(owner, item, deliver=False)
    receipt = owner.wc_client.deliver(first)
    assert receipt["case_state"] == "PENDING"
    item = receipt["next_stage_publication"]["work_item"]
    _, delivery = decide(owner, item, actor="ceo", decision=decision, deliver=False)
    return document, delivery


@pytest.mark.parametrize("kind", ["history", "memo"])
@pytest.mark.parametrize("decision", ["APPROVE", "REJECT"])
def test_real_multistage_owner_receipt_and_lost_ack_replay_have_no_financial_job(
    owner, kind, decision
):
    document, delivery = final_delivery(owner, kind, decision=decision)
    first = owner.wc_client.deliver(delivery)
    # Lost transport ACK: replay the identical WC event through fresh admission.
    restarted = EosProductApprovalReceiptAdmission(
        eos_client=owner.eos_client,
        wait_contexts=owner.waits,
        product_events=None,
    ).ingest(delivery)
    replay = owner.wc_client.deliver(delivery)
    expected = "APPROVED" if decision == "APPROVE" else "REJECTED"
    assert first["case_state"] == replay["case_state"] == expected
    assert replay["outbox_id"] == delivery["outbox_id"]
    assert replay["event_id"] == delivery["event"]["event_id"]
    assert (
        first["product_resume"]
        == replay["product_resume"]
        == restarted["product_resume"]
        == {
            "matched": False,
            "authority_kind": "BUSINESS_FORMAL",
            "authority_ref": document["approval_case_id"],
        }
    )
    assert first["approved_document_envelope"] is None
    assert first["document_signoff_evidence"] is None
    assert first["electronic_approval_document"]["state"] == expected
    with owner.sessions() as session:
        assert (
            session.scalar(
                select(func.count()).select_from(EOS_DOCUMENT_SIGNOFF_CONTEXT_TABLE)
            )
            == 0
        )
    with owner.ae_engine.connect() as connection:
        for table in (
            "ae_wait_registration",
            "ae_external_event_inbox",
            "ae_product_prep_checkpoint",
        ):
            assert (
                connection.exec_driver_sql("SELECT count(*) FROM " + table).scalar_one()
                == 0
            )


@pytest.mark.parametrize("kind", ["history", "memo"])
@pytest.mark.parametrize("decision", ["APPROVE", "REJECT"])
def test_earlier_stage_replay_accepts_owner_confirmed_later_terminal_state(
    owner, kind, decision
):
    _, item = pending(owner, kind)
    _, first = decide(owner, item, deliver=False)
    receipt = owner.wc_client.deliver(first)
    _, last = decide(
        owner,
        receipt["next_stage_publication"]["work_item"],
        actor="ceo",
        decision=decision,
        deliver=False,
    )
    terminal = owner.wc_client.deliver(last)
    replay = owner.wc_client.deliver(first)
    assert replay["created"] is False
    assert replay["case_state"] == terminal["case_state"]
    assert replay["event_id"] == first["event"]["event_id"]
    assert replay["electronic_approval_document"]["decided_by_subject_id"] == "ceo"
    assert replay["product_resume"]["matched"] is False


@pytest.mark.parametrize("change", ["actor", "time", "created", "decision"])
def test_replay_still_requires_valid_owner_terminal_proof(owner, change):
    _, delivery = final_delivery(owner)
    owner.wc_client.deliver(delivery)
    receipt = owner.eos_client.ingest(delivery)
    if change == "actor":
        receipt["electronic_approval_document"]["decided_by_subject_id"] = None
    elif change == "time":
        receipt["electronic_approval_document"]["decided_at"] = "2020-01-01T00:00:00Z"
    elif change == "created":
        receipt["created"] = 0
    else:
        delivery["decision"]["decision"] = "REJECT"
    with pytest.raises(ApprovalDecisionEventError):
        _electronic_document_receipt(
            receipt,
            work_item=delivery["work_item"],
            decision=delivery["decision"],
            event=delivery["event"],
        )


@pytest.mark.parametrize(
    "change",
    [
        "schema",
        "purpose",
        "domain",
        "mixed_envelope",
        "mixed_evidence",
        "null_document",
        "document_schema",
        "tenant",
        "case",
        "state",
        "case_state",
        "revision",
        "submitted_revision",
        "revision_number",
        "content_hash",
        "bad_hash",
        "bad_uuid",
        "compact_uuid",
        "company",
        "revision_id",
        "receipt_hash",
        "actor",
        "time",
    ],
)
def test_malformed_or_mixed_owner_document_is_not_acknowledged(owner, change):
    _, delivery = final_delivery(owner)

    def corrupt(receipt):
        doc = receipt["electronic_approval_document"]
        if change in {
            "schema",
            "purpose",
            "domain",
            "mixed_envelope",
            "mixed_evidence",
            "null_document",
            "case_state",
        }:
            receipt.update(
                {
                    "schema": {"schema_version": "unknown"},
                    "purpose": {"purpose": "ACCOUNTING_POSTING"},
                    "domain": {"approval_domain": "NSL_WRITE"},
                    "mixed_envelope": {
                        "approved_document_envelope": {"envelope_id": str(uuid4())}
                    },
                    "mixed_evidence": {"document_signoff_evidence": {}},
                    "null_document": {"electronic_approval_document": None},
                    "case_state": {"case_state": "PENDING"},
                }[change]
            )
        elif change in {"revision_number", "bad_hash", "revision_id"}:
            doc["current_revision"].update(
                {
                    "revision_number": {"revision_no": 2},
                    "bad_hash": {"content_hash": "bad"},
                    "revision_id": {"revision_id": "not-a-uuid"},
                }[change]
            )
            if change == "bad_hash":
                doc["submitted_content_hash"] = "bad"
        else:
            doc.update(
                {
                    "document_schema": {"schema_version": "unknown"},
                    "tenant": {"tenant_id": "OTHER"},
                    "case": {"approval_case_id": str(uuid4())},
                    "state": {"state": "DRAFT"},
                    "revision": {"current_revision_no": True},
                    "submitted_revision": {"submitted_revision_no": 2},
                    "content_hash": {"submitted_content_hash": "sha256:" + "f" * 64},
                    "bad_uuid": {"document_id": None},
                    "compact_uuid": {"document_id": uuid4().hex},
                    "company": {"company_id": []},
                    "receipt_hash": {"approval_receipt_hash": "bad"},
                    "actor": {"decided_by_subject_id": "other"},
                    "time": {"decided_at": "2020-01-01T00:00:00Z"},
                }[change]
            )

    owner.eos_bridge.mutate = corrupt
    response = owner.ae_delivery.post(
        "/internal/v1/approval-decision-events",
        json=delivery,
        headers=service_headers("nex-wc", "nex-ae-api", owner.tenant, "nex-wc"),
    )
    assert response.status_code == 400


@pytest.mark.parametrize(
    "failure", ["matching_financial_wait", "unavailable", "conflict"]
)
def test_nonfinancial_does_not_satisfy_financial_wait_or_hide_lookup_failure(
    owner, failure
):
    _, delivery = final_delivery(owner)

    class RefusedWait:
        def resolve_product_wait_context(self, **_kwargs):
            if failure == "matching_financial_wait":
                return {"negative_fixture": "incompatible binding"}
            raise ProductPreparationPersistenceError(
                "ae.wait_unavailable", "wait unavailable", failure == "unavailable"
            )

    owner.admission._wait_contexts = RefusedWait()
    with pytest.raises(ApprovalDecisionEventError) as error:
        owner.admission.ingest(delivery)
    assert error.value.status_code == (503 if failure == "unavailable" else 409)


@pytest.mark.parametrize(
    "change",
    [
        "pending_hash",
        "pending_actor",
        "pending_time",
        "zero_revision",
        "submitted_bool",
        "revision_bool",
        "unknown_state",
        "list_state",
        "null_revision",
        "null_actor",
        "null_tenant",
        "null_event",
        "bad_time",
        "wrong_resume",
        "wrong_decision",
        "event_time",
    ],
)
def test_pending_and_delivery_shape_refusals_use_real_owner_receipt_as_input(
    owner, change
):
    _, item = pending(owner)
    _, delivery = decide(owner, item, deliver=False)
    receipt = owner.eos_client.ingest(delivery)
    doc = receipt["electronic_approval_document"]
    if change.startswith("pending_"):
        doc.update(
            {
                "pending_hash": {"approval_receipt_hash": "sha256:" + "f" * 64},
                "pending_actor": {"decided_by_subject_id": "someone"},
                "pending_time": {"decided_at": delivery["decision"]["decided_at"]},
            }[change]
        )
    elif change in {"zero_revision", "submitted_bool", "null_revision"}:
        doc.update(
            {
                "zero_revision": {"current_revision_no": 0},
                "submitted_bool": {"submitted_revision_no": True},
                "null_revision": {"current_revision": None},
            }[change]
        )
    elif change == "revision_bool":
        doc["current_revision"]["revision_no"] = True
    elif change in {"unknown_state", "list_state"}:
        receipt["case_state"] = "UNKNOWN" if change == "unknown_state" else []
    elif change in {"null_actor", "bad_time", "wrong_decision"}:
        delivery["decision"].update(
            {
                "null_actor": {"decided_by": None},
                "bad_time": {"decided_at": "invalid"},
                "wrong_decision": {"decision": "REJECT"},
            }[change]
        )
    elif change == "wrong_resume":
        delivery["work_item"]["resume_target_ref"] = (
            "eos.scoped-approval-case:other:stage:1"
        )
    else:
        delivery["event"].update(
            {
                "null_tenant": {"tenant_id": None},
                "null_event": {"event_id": None},
                "event_time": {"occurred_at": "2020-01-01T00:00:00Z"},
            }[change]
        )
    with pytest.raises(ApprovalDecisionEventError):
        _electronic_document_receipt(
            receipt,
            work_item=delivery["work_item"],
            decision=delivery["decision"],
            event=delivery["event"],
        )
