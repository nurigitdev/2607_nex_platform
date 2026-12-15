#!/usr/bin/env python3
"""Build the W80-CA00V.5 authority-aligned READ release."""

from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "scripts/quality/build_mybee_w80_ca00v4_read_release.py"
SPEC = importlib.util.spec_from_file_location("mybee_w80_ca00v4_builder", SOURCE)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("W80-CA00V.4 release builder could not be loaded")
builder = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(builder)

builder.BASE_LOCK = ROOT / "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v6.json"
builder.BASE_REGISTRY = ROOT / (
    "deployment/environments/ae-product-capability-registry.mybee-m1.v7.json"
)
builder.BASE_PACKAGE = ROOT / (
    "domains/mybee/skills/m1_checkpoint/mybee-m1-d04-d12-read-wave.v6.nsp"
)
builder.BASE_CATALOG = ROOT / "domains/mybee/skills/m1_checkpoint/tool_catalog.v4.json"

builder.PACKAGE = ROOT / (
    "domains/mybee/skills/m1_checkpoint/mybee-m1-d04-d12-read-wave.v7.nsp"
)
builder.PUBLIC_KEY = ROOT / (
    "domains/mybee/skills/m1_checkpoint/mybee-m1-release-public-key.v7.json"
)
builder.TOOL_CATALOG = ROOT / "domains/mybee/skills/m1_checkpoint/tool_catalog.v5.json"
builder.OPERATION_ADMISSION = ROOT / (
    "contracts/admissions/nex_eos/w80_ca00v_remaining_read_operation_admission.v1.json"
)
builder.REGISTRY = ROOT / (
    "deployment/environments/ae-product-capability-registry.mybee-m1.v8.json"
)
builder.LOCK = ROOT / "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v7.json"

builder.RELEASE_ID = "nex-mybee-m1-d04-d12-read-wave-checkpoint-v7"
builder.BUNDLE_REF = "deployment-lock://ae-mybee-m1-signed-skill-checkpoint.v7"
builder.KEY_ID = "release:nex-mybee-w80-ca00v5-read-wave-2026-12-v7"
builder.ADMISSION_ID = "w80-ca00v5-remaining-canonical-read-wave"
builder.RELEASE_VERSION = 7
builder.ADMITTED_AT = "2026-12-15T12:00:00Z"
builder.STATUS_LABEL = "mybee_w80_ca00v5_read_release"

builder.READ_SKILLS = (
    {
        "domain_code": "D04_ACCOUNTING",
        "skill_id": "MYBEE.D04.COST_ALLOCATION_VERIFY",
        "capability_id": "FINANCE.COST_ALLOCATION.VERIFY",
        "source": "domains/mybee/skills/d04_accounting/cost_allocation_verify.v1.ns",
        "oa_action": "finance:allocation:verify",
        "input_contract_ref": (
            "contracts/admissions/nex_eos/w70_tool_contract_admission.v1.json#"
            "/paths/~1internal~1v2~1finance~1cost-allocation-batches"
            "~1{batch_id}~1verification/get#parameters"
        ),
        "output_contract_ref": (
            "contracts/schemas/service/nex_eos/"
            "cost_allocation_reconciliation.v1.schema.json"
        ),
        "trust_policy_id": (
            "policy://nex/ae/mybee/d04-cost-allocation-verify/w80/v1"
        ),
        "admission_index": 0,
        "inputs": (
            "tenant_id",
            "company_id",
            "requester_subject_id",
            "batch_id",
        ),
        "output_name": "CostAllocationVerificationResult",
        "output_field": "cost_allocation_verification_json",
        "risk_level": "R2",
    },
    {
        "domain_code": "D04_ACCOUNTING",
        "skill_id": "MYBEE.D04.FX_RATE_HISTORY",
        "capability_id": "FINANCE.FX_RATE.HISTORY",
        "source": "domains/mybee/skills/d04_accounting/fx_rate_history.v1.ns",
        "oa_action": "finance:fx:read",
        "input_contract_ref": (
            "contracts/admissions/nex_eos/w70_tool_contract_admission.v1.json#"
            "/paths/~1internal~1v2~1finance~1fx-rate-snapshots/get#parameters"
        ),
        "output_contract_ref": (
            "contracts/schemas/service/nex_eos/fx_rate_history.v1.schema.json"
        ),
        "trust_policy_id": "policy://nex/ae/mybee/d04-fx-rate-history/w80/v1",
        "admission_index": 1,
        "inputs": (
            "tenant_id",
            "company_id",
            "requester_subject_id",
            "purpose",
            "base_currency",
            "quote_currency",
            "date_from",
            "date_to",
            "limit",
        ),
        "output_name": "FxRateHistoryResult",
        "output_field": "fx_rate_history_json",
        "risk_level": "R2",
    },
    {
        "domain_code": "D04_ACCOUNTING",
        "skill_id": "MYBEE.D04.FX_RATE_RESOLVE",
        "capability_id": "FINANCE.FX_RATE.RESOLVE",
        "source": "domains/mybee/skills/d04_accounting/fx_rate_resolve.v1.ns",
        "oa_action": "finance:fx:read",
        "input_contract_ref": (
            "contracts/admissions/nex_eos/w70_tool_contract_admission.v1.json#"
            "/paths/~1internal~1v2~1finance~1fx-rates:resolve/get#parameters"
        ),
        "output_contract_ref": (
            "contracts/schemas/service/nex_eos/fx_rate_resolution.v1.schema.json"
        ),
        "trust_policy_id": "policy://nex/ae/mybee/d04-fx-rate-resolve/w80/v1",
        "admission_index": 2,
        "inputs": (
            "tenant_id",
            "company_id",
            "requester_subject_id",
            "purpose",
            "base_currency",
            "quote_currency",
            "desired_rate_date",
            "as_of",
        ),
        "output_name": "FxRateResolutionResult",
        "output_field": "fx_rate_resolution_json",
        "risk_level": "R2",
    },
)


if __name__ == "__main__":
    raise SystemExit(builder.main())
