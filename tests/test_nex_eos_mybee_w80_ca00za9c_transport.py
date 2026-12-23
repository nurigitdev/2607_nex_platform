"""EOS transport/retry component tests; no installed authority is fabricated."""

from __future__ import annotations

from datetime import timedelta
from uuid import uuid4

import httpx
import pytest
from nex_eos.hr_outbox_transport import HttpHrApprovalEffectTransport
from nex_eos.oa_outbox_transport import RoutingEosOutboxTransport
from nex_eos.outbox_publication import (
    EosOutboxEvent,
    EosOutboxPublicationError,
    SqlAlchemyEosOutboxPublisher,
)
from nex_runtime.hr_effect_contracts import HR_EFFECT_EVENT_TYPE, HrEffectAck
from test_nex_eos_mybee_document_signoff_finalization import NOW, TENANT
from test_nex_eos_mybee_w80_ca00za9c_terminal_effect import (
    approve,
    effect_rows,
    setup_product,
    submit_document,
)


def event(row):
    return EosOutboxEvent(
        **{key: row[key] for key in EosOutboxEvent.__dataclass_fields__}
    )


@pytest.mark.parametrize("retryable,expected_attempts", [(True, 5), (False, 1)])
def test_poison_events_reach_durable_blocked_state_without_hot_loop(
    retryable, expected_attempts
):
    runtime = setup_product()
    approve(runtime, submit_document(runtime))
    from nex_eos.outbox_publication import EosOutboxPublishReceipt

    class Rejected:
        def publish(self, message):
            if message.event_type == HR_EFFECT_EVENT_TYPE:
                raise EosOutboxPublicationError(
                    "HR_EFFECT_COMPONENT_FAILURE",
                    "Component failure",
                    retryable=retryable,
                )
            return EosOutboxPublishReceipt(
                message.event_id, message.event_payload_hash, "component-ack"
            )

    for index in range(expected_attempts):
        publisher = SqlAlchemyEosOutboxPublisher(
            runtime.sessions,
            clock=lambda index=index: NOW + timedelta(days=2, seconds=60 * index),
        )
        for _ in range(2):
            publisher.publish_next(Rejected(), tenant_id=TENANT)
    row = effect_rows(runtime)[0]
    assert (
        row["delivery_state"] == "BLOCKED" and row["attempt_count"] == expected_attempts
    )
    assert (
        row["last_error_code"] == "HR_EFFECT_COMPONENT_FAILURE"
        and row["blocked_at"] is not None
    )
    assert publisher.publish_next(Rejected(), tenant_id=TENANT) is None


@pytest.mark.parametrize(
    "status,retryable", [(403, False), (409, False), (503, True), (429, True)]
)
def test_transport_denial_is_typed_and_does_not_fall_through_to_ae(status, retryable):
    runtime = setup_product()
    approve(runtime, submit_document(runtime))
    message = event(effect_rows(runtime)[0])
    transport = HttpHrApprovalEffectTransport(
        base_url="http://hr.test",
        service_token="component",
        transport=httpx.MockTransport(lambda request: httpx.Response(status, json={})),
    )
    with pytest.raises(EosOutboxPublicationError) as denied:
        transport.publish(message)
    assert denied.value.retryable is retryable
    routing = RoutingEosOutboxTransport(ae_transport=object(), oa_transport=object())
    with pytest.raises(EosOutboxPublicationError, match="Explicit HR"):
        routing.publish(message)


@pytest.mark.parametrize("mutate", [False, True])
def test_transport_verifies_durable_ack_identity(mutate):
    runtime = setup_product()
    approve(runtime, submit_document(runtime))
    message = event(effect_rows(runtime)[0])

    def reply(request):
        assert request.headers["Authorization"] == "Bearer component"
        reference = message.event_payload
        ack = HrEffectAck(
            event_id=uuid4() if mutate else message.event_id,
            event_payload_hash=message.event_payload_hash,
            effect_id=reference["effect_id"],
            effect_semantic_hash=reference["effect_semantic_hash"],
            effect_receipt_id=uuid4(),
        )
        return httpx.Response(200, json=ack.model_dump(mode="json"))

    transport = HttpHrApprovalEffectTransport(
        base_url="http://hr.test",
        service_token="component",
        transport=httpx.MockTransport(reply),
    )
    if mutate:
        with pytest.raises(EosOutboxPublicationError):
            transport.publish(message)
    else:
        assert transport.publish(message).receipt_ref.startswith(
            "hr.approval-effect-receipt:"
        )
