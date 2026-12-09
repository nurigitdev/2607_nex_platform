from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from mybee_ax.integrations import (
    HttpProjectPnlReconcileProviderTransport,
    NexProjectPnlReconcileClient,
    ProjectPnlReconcileConsumerError,
)

from nex_ae_api.service_auth import (
    AeOutboundServiceTokenError,
    resolve_ae_outbound_service_token,
)

EOS_PROJECT_PNL_RECONCILE_OPERATION = "FINANCE.PROJECT_PNL.RECONCILE"
_INPUT_FIELDS = frozenset(
    {
        "tenant_id",
        "requester_subject_id",
        "project_code",
        "fiscal_year",
        "period_no",
    }
)


@dataclass(frozen=True)
class EosProjectPnlReconcileAdapterError(RuntimeError):
    error_code: str
    detail: str
    retryable: bool = False

    def __str__(self) -> str:
        return self.detail


@dataclass(frozen=True)
class HttpEosProjectPnlReconcileAdapter:
    base_url: str
    service_token: str | None = None
    timeout_seconds: float = 30.0

    def __call__(self, arguments: Mapping[str, Any]) -> Mapping[str, Any]:
        if not isinstance(arguments, Mapping) or set(arguments) != _INPUT_FIELDS:
            raise EosProjectPnlReconcileAdapterError(
                "ae.nsl_eos_project_pnl.arguments_invalid",
                "Project P&L arguments do not match the admitted contract.",
            )
        try:
            token = resolve_ae_outbound_service_token(
                self.service_token, audience="nex-eos"
            )
            result = NexProjectPnlReconcileClient(
                HttpProjectPnlReconcileProviderTransport(
                    eos_base_url=self.base_url,
                    service_token=token,
                    timeout_seconds=self.timeout_seconds,
                )
            ).reconcile(
                tenant_id=str(arguments["tenant_id"]),
                project_code=str(arguments["project_code"]),
                fiscal_year=arguments["fiscal_year"],
                period_no=arguments["period_no"],
                subject_id=str(arguments["requester_subject_id"]),
                correlation_id=(
                    "project-pnl:"
                    f"{arguments['tenant_id']}:{arguments['project_code']}:"
                    f"{arguments['fiscal_year']}:{arguments['period_no']}"
                ),
            )
        except AeOutboundServiceTokenError as exc:
            raise EosProjectPnlReconcileAdapterError(
                "ae.nsl_eos_project_pnl.service_token_unavailable",
                "EOS Project P&L authentication is unavailable.",
            ) from exc
        except ProjectPnlReconcileConsumerError as exc:
            raise EosProjectPnlReconcileAdapterError(
                "ae.nsl_eos_project_pnl.rejected",
                "EOS rejected Project P&L reconciliation.",
                exc.retryable,
            ) from exc
        return {
            "project_pnl_result_json": json.dumps(
                _plain(result), ensure_ascii=False, sort_keys=True, separators=(",", ":")
            ),
            "result_hash": str(result["result_hash"]),
        }


def _plain(value: object) -> object:
    if isinstance(value, Mapping):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    return value
