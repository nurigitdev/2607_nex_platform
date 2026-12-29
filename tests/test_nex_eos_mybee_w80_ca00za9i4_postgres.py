"""Four real owner DBs and signed TLS AE/EOS/HR legs; not installed browser PKI."""

import os
from contextlib import contextmanager
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_ae_api.electronic_approval_facade import (
    register_electronic_approval_facade_routes,
)
from nex_eos.electronic_approval_api import register_electronic_approval_routes
from nex_eos.electronic_approval_documents import (
    SqlAlchemyEosElectronicApprovalDocumentRepository,
)
from nex_eos.hr_approval_effects import EosHrApprovalEffectSource
from nex_eos.hr_leave_cancellation_api import register_hr_cancellation_routes
from nex_eos.hr_leave_cancellation_entry import (
    EosHrCancellationEntry,
    HttpHrCancellationInspectionClient,
)
from nex_eos.hr_outbox_transport import HttpHrApprovalEffectTransport
from nex_eos.hr_workforce_api import register_hr_workforce_routes
from nex_eos.outbox_publication import (
    EosOutboxPublicationError,
    SqlAlchemyEosOutboxPublisher,
)
from nex_hr.approval_effect_api import register_approval_effect_routes
from nex_hr.leave_cancellation_basis_api import (
    register_leave_cancellation_inspection_routes,
)
from nex_hr.leave_cancellation_inspection import HrCancellationInspectionSource
from nex_hr.owner_authority_client import HttpEosHrAuthorityClient
from nex_hr.verified_approval_effects import VerifiedHrApprovalEffectService
from nex_runtime import issue_mock_user_token
from nex_runtime.hr_effect_contracts import HR_EFFECT_READ_SCOPE
from nex_runtime.hr_leave_cancellation_contracts import (
    CANCELLATION_RETRY_SCOPE,
    CANCELLATION_SCOPE,
)
from nex_runtime.hr_leave_cancellation_entry_contracts import (
    HR_CANCELLATION_INSPECT_SCOPE,
)
from nex_runtime.service_token_admission import ServiceTokenAdmissionRuntime
from sqlalchemy import text
from test_nex_eos_mybee_document_signoff_finalization import POLICY_ID, TENANT
from test_nex_eos_mybee_w80_ca00za9i1_cancellation_catalog import definition_input
from test_nex_eos_mybee_w80_ca00za9i2_postgres import approve, owner_https, product
from test_nex_eos_mybee_w80_ca00za9i2_postgres import (
    owner_component as _owner_component,
)
from test_nex_eos_mybee_w80_ca00za9i2_postgres import (
    signing_runtime as _signing_runtime,
)
from test_nex_runtime_mybee_w80_ca00za9i1_cancellation_contracts import policy
from test_nex_runtime_service_token_admission import (
    RecordingIntrospector,
    _introspection,
    _token,
    _verifier,
)

owner_component = _owner_component
signing_runtime = _signing_runtime
pytestmark = pytest.mark.skipif(
    os.getenv("NEX_MYBEE_W80_CA00ZA9I4_POSTGRES") != "1",
    reason="Explicit four-owner public-entry gate is disabled",
)


@pytest.fixture(autouse=True)
def hr_transport_scope(monkeypatch):
    # This four-owner fixture has no AE business-event consumer. Keep its unrelated
    # events untouched; HR selection still uses the product SQL/lock/publisher.
    from nex_eos import outbox_publication
    from nex_eos.business_transactions import EOS_OUTBOX_TABLE
    from nex_runtime.hr_effect_contracts import HR_EFFECT_EVENT_TYPE

    original = outbox_publication._claim_statement
    monkeypatch.setattr(
        outbox_publication,
        "_claim_statement",
        lambda session, **kwargs: original(session, **kwargs).where(
            EOS_OUTBOX_TABLE.c.event_type == HR_EFFECT_EVENT_TYPE
        ),
    )


@contextmanager
def public_entry(runtime, p, signing, directory):
    publisher = SqlAlchemyEosOutboxPublisher(
        runtime.eos.sessions, clock=lambda: p.state.now
    )
    for _ in range(len(p.messages)):
        result = publisher.publish_next(runtime.wired.transport, tenant_id=TENANT)
        assert result is not None and result.delivery_state == "PUBLISHED"
    definition = p.catalog.append_definition(
        replace(
            definition_input(rules=policy(approval_policy_id=POLICY_ID)),
            definition_id=str(uuid4()),
            definition_version=2,
            renderer_compatibility_version=2,
            activation_blockers=(),
        )
    )
    for state in ("REVIEWED", "ADMITTED_INACTIVE", "ACTIVE"):
        definition = p.catalog.transition(
            tenant_id=TENANT,
            definition_id=definition["definition_id"],
            expected_version=definition["activation"]["version"],
            target_state=state,
            actor_subject_id="catalog-owner",
            remaining_blockers=(),
            **({"effective_from": p.state.now} if state == "ACTIVE" else {}),
        )
    scopes = f"service:call {CANCELLATION_SCOPE} {CANCELLATION_RETRY_SCOPE} {HR_EFFECT_READ_SCOPE}"
    claims = {
        "aud": "nex-eos",
        "sub": "service:nex-ae-api",
        "service_id": "nex-ae-api",
        "scope": scopes,
    }
    eos = FastAPI()
    eos.state.service_token_admission = ServiceTokenAdmissionRuntime(
        expected_audience="nex-eos",
        rollout_profile="SIGNED_ONLY",
        signed_verifier=_verifier(signing),
        introspector=RecordingIntrospector(_introspection(**claims)),
        clock=lambda: 600,
    )
    eos.state.eos_electronic_approval_catalog = p.catalog
    eos.state.eos_electronic_approval_documents = (
        SqlAlchemyEosElectronicApprovalDocumentRepository(runtime.eos.sessions)
    )
    eos.state.eos_electronic_approval_workflow = p.service._workflow(
        runtime.eos.sessions
    )
    eos.state.eos_hr_approval_effect_source = EosHrApprovalEffectSource(
        runtime.eos.sessions
    )
    entry = EosHrCancellationEntry(
        runtime.eos.sessions,
        runtime.eos.auth,
        p.service,
        None,
        clock=lambda: p.state.now,
    )
    eos.state.eos_hr_cancellation_entry = entry
    register_electronic_approval_routes(eos)
    register_hr_cancellation_routes(eos)
    register_hr_workforce_routes(eos)
    eos_dir, hr_dir = directory / "eos", directory / "hr"
    eos_dir.mkdir()
    hr_dir.mkdir()
    with owner_https(eos, eos_dir) as (eos_url, eos_tls):
        source_token = _token(
            signing,
            aud="nex-eos",
            sub="service:nex-hr",
            service_id="nex-hr",
            scope="service:call " + HR_EFFECT_READ_SCOPE,
        )

        class SignedSource:
            def resolve_effect(self, delivery):
                return HttpEosHrAuthorityClient(
                    eos_url, source_token, transport=httpx.HTTPTransport(verify=eos_tls)
                ).resolve_effect(delivery)

        hr = FastAPI()
        hr_claims = {
            "aud": "nex-hr",
            "sub": "service:nex-eos",
            "service_id": "nex-eos",
            "scope": "service:call hr:approval-effect:write "
            + HR_CANCELLATION_INSPECT_SCOPE,
        }
        hr.state.service_token_admission = ServiceTokenAdmissionRuntime(
            expected_audience="nex-hr",
            rollout_profile="SIGNED_ONLY",
            signed_verifier=_verifier(signing),
            introspector=RecordingIntrospector(_introspection(**hr_claims)),
            clock=lambda: 600,
        )
        hr.state.hr_leave_cancellation_inspection_source = (
            HrCancellationInspectionSource(
                runtime.owners["nex-hr"][1], SignedSource(), clock=lambda: p.state.now
            )
        )
        hr.state.hr_verified_approval_effect_service = VerifiedHrApprovalEffectService(
            SignedSource(),
            runtime.wired.store,
            runtime.wired.schedules,
            clock=lambda: p.state.now,
        )
        register_leave_cancellation_inspection_routes(hr)
        register_approval_effect_routes(hr)
        with owner_https(hr, hr_dir) as (hr_url, hr_tls):
            inspect_token = _token(
                signing,
                aud="nex-hr",
                sub="service:nex-eos",
                service_id="nex-eos",
                scope="service:call " + HR_CANCELLATION_INSPECT_SCOPE,
            )
            entry._inspection = HttpHrCancellationInspectionClient(
                hr_url,
                inspect_token,
                transport=httpx.HTTPTransport(verify=hr_tls),
                clock=lambda: p.state.now,
            )

            class SignedEosClient:
                def request(
                    self,
                    method,
                    path,
                    *,
                    tenant_id,
                    subject_id,
                    request_id,
                    trace_id,
                    params=None,
                    payload=None,
                ):
                    with httpx.Client(verify=eos_tls) as client:
                        reply = client.request(
                            method,
                            eos_url + path,
                            params=params,
                            json=payload,
                            headers={
                                "Authorization": "Bearer " + _token(signing, **claims),
                                "X-NeX-Tenant-Id": tenant_id,
                                "X-NeX-Subject-Id": subject_id,
                            },
                        )
                    if reply.status_code >= 400:
                        from nex_ae_api.electronic_approval_facade import (
                            ElectronicApprovalFacadeError,
                        )

                        body = reply.json()
                        raise ElectronicApprovalFacadeError(
                            reply.status_code,
                            body.get("error_code", "unit-owner-denied"),
                            body.get("detail", "Owner denied"),
                        )
                    return reply.json(), reply.status_code

            ae = FastAPI()
            register_electronic_approval_facade_routes(ae, eos_client=SignedEosClient())
            user = issue_mock_user_token(
                tenant_id=TENANT,
                user_id="employee-1004",
                audience="nex-ae-api",
                scopes=("workspace:use", CANCELLATION_SCOPE),
            ).access_token
            yield SimpleNamespace(
                api=TestClient(ae),
                headers={"Authorization": "Bearer " + user},
                definition=definition,
                entry=entry,
                apply=hr.state.hr_verified_approval_effect_service,
                publisher=publisher,
                transport=HttpHrApprovalEffectTransport(
                    base_url=hr_url,
                    service_token=_token(signing, **hr_claims),
                    transport=httpx.HTTPTransport(verify=hr_tls),
                ),
            )


def post(api, path, payload):
    return api.api.post(path, json=payload, headers=api.headers)


def test_public_draft_preview_advancing_clock_submit_approval_and_actual_hr_status(
    owner_component, signing_runtime, tmp_path
):
    runtime = owner_component
    with (
        product(runtime, signing_runtime, tmp_path) as p,
        public_entry(runtime, p, signing_runtime, tmp_path) as web,
    ):
        choices = web.api.get(
            "/api/v1/hr/leave-cancellations/originals", headers=web.headers
        )
        assert choices.status_code == 200, choices.text
        original = web.api.get(
            "/api/v1/hr/leave-cancellations/originals/"
            + p.request["original_document_id"],
            headers=web.headers,
        )
        assert original.status_code == 200, original.text
        assert original.json()["days"][0]["remaining_minutes"] == 300
        assert original.json()["days"][0]["application_state"] == "APPLIED"
        payload = {
            "document_id": str(uuid4()),
            "revision_id": str(uuid4()),
            "definition_id": web.definition["definition_id"],
            "title": "Public leave cancellation",
            "payload": p.request,
        }
        for extra in (
            {"employee_ref": "other"},
            {"company_id": str(uuid4())},
            {"authority_receipt": {}},
        ):
            assert (
                post(
                    web,
                    "/api/v1/electronic-approval/leave-cancellations",
                    {**payload, **extra},
                ).status_code
                == 422
            )
        abandoned = post(
            web,
            "/api/v1/electronic-approval/leave-cancellations",
            {**payload, "document_id": str(uuid4()), "revision_id": str(uuid4())},
        )
        assert abandoned.status_code == 201, abandoned.text
        abandoned_doc = abandoned.json()
        revised = web.api.patch(
            "/api/v1/electronic-approval/leave-cancellations/"
            + abandoned_doc["document_id"],
            headers=web.headers,
            json={
                "revision_id": str(uuid4()),
                "title": "Reviewed cancellation draft",
                "payload": {**p.request, "reason": "Schedule under review"},
                "expected_version": abandoned_doc["version"],
                "expected_revision": abandoned_doc["current_revision_no"],
            },
        )
        assert revised.status_code == 200, revised.text
        assert revised.json()["current_revision_no"] == 2
        read_path = (
            "/api/v1/electronic-approval/documents/" + abandoned_doc["document_id"]
        )
        assert web.api.get(read_path, headers=web.headers).status_code == 200
        listed = web.api.get(
            "/api/v1/electronic-approval/documents", headers=web.headers
        )
        assert listed.status_code == 200 and any(
            item["document_id"] == abandoned_doc["document_id"]
            for item in listed.json()["items"]
        )
        cancelled = post(
            web, read_path + ":cancel", {"expected_version": revised.json()["version"]}
        )
        assert (
            cancelled.status_code == 200 and cancelled.json()["state"] == "CANCELLED"
        ), cancelled.text
        created = post(web, "/api/v1/electronic-approval/leave-cancellations", payload)
        assert created.status_code == 201, created.text
        document = created.json()
        base = "/api/v1/electronic-approval/documents/" + document["document_id"]
        line = post(
            web, base + ":preview-approval", {"effective_at": p.state.now.isoformat()}
        )
        assert line.status_code == 200, line.text
        selected = [{"stage_order": 1, "subject_id": "approver-2001"}]
        reviewed = post(
            web, base + ":preview-cancellation", {"selected_approvers": selected}
        )
        assert reviewed.status_code == 200, reviewed.text
        p.state.now += timedelta(seconds=2)
        submitted = post(
            web,
            "/api/v1/electronic-approval/leave-cancellations/"
            + document["document_id"]
            + ":submit",
            {
                "selected_approvers": selected,
                "expected_version": document["version"],
                "expected_revision": document["current_revision_no"],
                "content_hash": document["current_revision"]["content_hash"],
                "preview_hash": reviewed.json()["preview"]["preview_hash"],
            },
        )
        assert submitted.status_code == 200, submitted.text
        terminal = approve(runtime, submitted.json())
        assert (
            runtime.eos.finalizer.ingest_wc_delivery(terminal)["case_state"]
            == "APPROVED"
        )
        path = "/api/v1/hr/leave-cancellations/" + document["document_id"]
        status = web.api.get(path, headers=web.headers)
        assert status.status_code == 200, status.text
        assert status.json()["effect_state"] == "AWAITING_EFFECT"
        from nex_eos.hr_approval_effects import EosHrCancellationSource
        from nex_runtime.hr_leave_cancellation_contracts import (
            hr_leave_cancellation_identity,
        )

        source = EosHrCancellationSource(runtime.eos.sessions).get(
            tenant_id=TENANT,
            effect_id=hr_leave_cancellation_identity(
                TENANT, document["document_id"], 1
            ),
        )
        assert source.delivery.event_id
        assert (
            web.publisher.publish_next(web.transport, tenant_id=TENANT).delivery_state
            == "PUBLISHED"
        )
        final = web.api.get(path, headers=web.headers)
        assert final.status_code == 200 and final.json()["effect_state"] == "APPLIED", (
            final.text
        )
        assert final.json()["delivery_state"] == "PUBLISHED"
        assert "authority_receipt_json" not in final.text


def test_signed_public_recovery_after_ack_loss_preserves_identity_counter_history_and_ledger(
    owner_component, signing_runtime, tmp_path
):
    from test_nex_eos_mybee_w80_ca00za9i2_postgres import submit
    from test_nex_hr_mybee_w80_ca00za9cb_postgres import ISSUER

    runtime = owner_component
    with (
        product(runtime, signing_runtime, tmp_path) as p,
        public_entry(runtime, p, signing_runtime, tmp_path) as web,
    ):
        # Owner kernel setup, then actual WC decisions; no SQL-authored approval.
        document = p.service.create_draft(
            tenant_id=TENANT,
            actor_subject_id="employee-1004",
            document_id=str(uuid4()),
            revision_id=str(uuid4()),
            definition_id=web.definition["definition_id"],
            title="Recover approved cancellation",
            request=p.request,
        )
        submitted = submit(p, document)
        runtime.eos.finalizer.ingest_wc_delivery(approve(runtime, submitted))

        class LostAck:
            def publish(self, event):
                web.transport.publish(event)
                raise EosOutboxPublicationError(
                    "EOS_OUTBOX_ACK_UNCONFIRMED",
                    "Injected post-commit ACK loss",
                    retryable=True,
                )

        for _ in range(5):
            result = web.publisher.publish_next(LostAck(), tenant_id=TENANT)
            p.state.now += timedelta(seconds=40)
        assert result.delivery_state == "BLOCKED" and result.attempt_count == 5
        path = "/api/v1/hr/leave-cancellations/" + document["document_id"]
        owner = web.api.get(path, headers=web.headers)
        assert owner.status_code == 200 and owner.json()["effect_state"] == "APPLIED", (
            owner.text
        )
        assert (
            owner.json()["delivery_state"] == "BLOCKED"
            and not owner.json()["can_retry"]
        )
        current = runtime.memberships.get_membership(
            tenant_id=TENANT, subject_id=ISSUER
        )["membership"]
        runtime.memberships.replace_authority(
            tenant_id=TENANT,
            subject_id=ISSUER,
            payload={
                "expected_revision": current["revision"],
                "roles": current["roles"],
                "scopes": [*current["scopes"], CANCELLATION_RETRY_SCOPE],
            },
        )
        token = issue_mock_user_token(
            tenant_id=TENANT,
            user_id=ISSUER,
            audience="nex-ae-api",
            scopes=("workspace:use", CANCELLATION_RETRY_SCOPE),
        ).access_token
        headers = {"Authorization": "Bearer " + token}
        ready = web.api.get(path + "/effect-status", headers=headers)
        assert ready.status_code == 200 and ready.json()["can_retry"], ready.text
        body = {
            "request_id": str(uuid4()),
            "event_id": ready.json()["event_id"],
            "event_payload_hash": ready.json()["event_payload_hash"],
            "expected_attempt_count": 5,
            "reason": "Recheck a committed HR receipt after ACK recovery",
        }
        with runtime.owners["nex-hr"][1]() as session:
            before = session.scalar(text("SELECT count(*) FROM hr_leave_balance_event"))
        assert (
            web.api.post(
                path + ":retry-effect", headers=web.headers, json=body
            ).status_code
            == 403
        )
        for changed in (
            {"expected_attempt_count": 4},
            {"event_payload_hash": "sha256:" + "0" * 64},
        ):
            refused = web.api.post(
                path + ":retry-effect", headers=headers, json={**body, **changed}
            )
            assert refused.status_code == 409, refused.text
        foreign = issue_mock_user_token(
            tenant_id="foreign-tenant",
            user_id=ISSUER,
            audience="nex-ae-api",
            scopes=("workspace:use", CANCELLATION_RETRY_SCOPE),
        ).access_token
        assert (
            web.api.get(
                path + "/effect-status", headers={"Authorization": "Bearer " + foreign}
            ).status_code
            == 403
        )
        recovered = web.api.post(path + ":retry-effect", headers=headers, json=body)
        assert recovered.status_code == 200 and not recovered.json()["replayed"], (
            recovered.text
        )
        assert web.api.post(path + ":retry-effect", headers=headers, json=body).json()[
            "replayed"
        ]
        assert (
            web.api.post(
                path + ":retry-effect",
                headers=headers,
                json={**body, "reason": "Changed semantics"},
            ).status_code
            == 409
        )
        published = web.publisher.publish_next(web.transport, tenant_id=TENANT)
        assert published.delivery_state == "PUBLISHED" and published.attempt_count == 6
        assert (
            published.event_id == body["event_id"]
            and published.event_payload_hash == body["event_payload_hash"]
        )
        assert web.api.post(path + ":retry-effect", headers=headers, json=body).json()[
            "replayed"
        ]
        with runtime.owners["nex-hr"][1]() as session:
            assert (
                session.scalar(text("SELECT count(*) FROM hr_leave_balance_event"))
                == before
            )
        with runtime.eos.sessions() as session:
            row = (
                session.execute(
                    text(
                        "SELECT recovery_history,last_error_code,attempt_count FROM eos_outbox WHERE event_id=:id"
                    ),
                    {"id": body["event_id"]},
                )
                .mappings()
                .one()
            )
            assert (
                row["attempt_count"] == 6
                and row["last_error_code"] is None
                and len(row["recovery_history"]) == 1
            )
            assert (
                row["recovery_history"][0]["prior_error_code"]
                == "EOS_OUTBOX_ACK_UNCONFIRMED"
            )
        from sqlalchemy.exc import DBAPIError

        with pytest.raises(DBAPIError), runtime.eos.sessions.begin() as session:
            session.execute(
                text(
                    "UPDATE eos_outbox SET recovery_history='[]'::jsonb WHERE event_id=:id"
                ),
                {"id": body["event_id"]},
            )
        latest = runtime.memberships.get_membership(
            tenant_id=TENANT, subject_id=ISSUER
        )["membership"]
        runtime.memberships.replace_authority(
            tenant_id=TENANT,
            subject_id=ISSUER,
            payload={
                "expected_revision": latest["revision"],
                "roles": latest["roles"],
                "scopes": [
                    s for s in latest["scopes"] if s != CANCELLATION_RETRY_SCOPE
                ],
            },
        )
        # A still-present browser token cannot revive revoked current OA retry authority.
        assert web.api.get(path + "/effect-status", headers=headers).status_code == 403
        assert (
            web.api.post(path + ":retry-effect", headers=headers, json=body).status_code
            == 403
        )
