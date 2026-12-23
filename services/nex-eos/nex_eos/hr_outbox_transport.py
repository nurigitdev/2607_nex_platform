from __future__ import annotations

import re

import httpx
from nex_runtime.hr_effect_contracts import (
    HR_EFFECT_EVENT_TYPE,
    HrEffectAck,
    HrEffectDelivery,
)

from .outbox_publication import EosOutboxPublicationError, EosOutboxPublishReceipt


class HttpHrApprovalEffectTransport:
    def __init__(
        self, *, base_url, service_token, timeout_seconds=10.0, transport=None
    ):
        if not base_url or not service_token:
            raise ValueError("HR endpoint and service trust are required")
        self._base_url = base_url.rstrip("/")
        self._token = service_token
        self._timeout = timeout_seconds
        self._transport = transport

    def publish(self, event):
        if event.event_type != HR_EFFECT_EVENT_TYPE:
            raise _failed(False)
        try:
            delivery = HrEffectDelivery.model_validate(
                {key: getattr(event, key) for key in HrEffectDelivery.model_fields}
            )
            with httpx.Client(
                timeout=self._timeout, transport=self._transport, follow_redirects=False
            ) as client:
                response = client.post(
                    self._base_url + "/internal/v1/approval-effects",
                    json=delivery.model_dump(mode="json"),
                    headers={
                        "Authorization": f"Bearer {self._token}",
                        "Cache-Control": "no-store",
                    },
                )
            if response.status_code != 200:
                try:
                    code = response.json().get("title")
                except (ValueError, AttributeError):
                    code = None
                if isinstance(code, str) and re.fullmatch(
                    r"[A-Z][A-Z0-9_]{0,127}", code
                ):
                    raise EosOutboxPublicationError(
                        code,
                        "HR effect delivery was rejected",
                        retryable=response.status_code >= 500
                        or response.status_code in {408, 429},
                    )
                raise _failed(
                    response.status_code >= 500 or response.status_code in {408, 429}
                )
            ack = HrEffectAck.model_validate(response.json())
            if (
                ack.event_id != delivery.event_id
                or ack.event_payload_hash != delivery.event_payload_hash
                or ack.effect_id != delivery.event_payload.effect_id
                or ack.effect_semantic_hash
                != delivery.event_payload.effect_semantic_hash
            ):
                raise _failed(True)
            return EosOutboxPublishReceipt(
                event_id=event.event_id,
                event_payload_hash=event.event_payload_hash,
                receipt_ref=f"hr.approval-effect-receipt:{ack.effect_receipt_id}",
            )
        except httpx.HTTPError as exc:
            raise _failed(True) from exc
        except ValueError as exc:
            raise _failed(True) from exc


def _failed(retryable):
    return EosOutboxPublicationError(
        "EOS_HR_EFFECT_DELIVERY_UNCONFIRMED",
        "HR effect delivery is not confirmed",
        retryable=retryable,
    )
