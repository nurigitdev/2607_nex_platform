"""Explicit version dispatch; an unknown owner schema is never a legacy effect."""

from nex_runtime.hr_effect_contracts import HrEffectSource
from nex_runtime.hr_leave_cancellation_contracts import (
    CANCELLATION_SCHEMA,
    HrLeaveCancellationSource,
)


def decode_effect_source(value):
    raw = value.model_dump(mode="json") if hasattr(value, "model_dump") else value
    schema = (
        raw.get("authority", {}).get("schema_version")
        if isinstance(raw, dict) and isinstance(raw.get("authority"), dict)
        else None
    )
    if schema == CANCELLATION_SCHEMA:
        return HrLeaveCancellationSource.model_validate(raw)
    if schema == "eos.hr-approved-effect.v2":
        return HrEffectSource.model_validate(raw)
    raise ValueError("Unsupported HR effect source schema")
