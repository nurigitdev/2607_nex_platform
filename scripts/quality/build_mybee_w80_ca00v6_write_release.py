#!/usr/bin/env python3
"""Build the W80-CA00V.6 first governed WRITE release."""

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

builder.BASE_LOCK = ROOT / "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v7.json"
builder.BASE_REGISTRY = ROOT / (
    "deployment/environments/ae-product-capability-registry.mybee-m1.v8.json"
)
builder.BASE_PACKAGE = ROOT / (
    "domains/mybee/skills/m1_checkpoint/mybee-m1-d04-d12-read-wave.v7.nsp"
)
builder.BASE_CATALOG = ROOT / "domains/mybee/skills/m1_checkpoint/tool_catalog.v5.json"

builder.PACKAGE = ROOT / (
    "domains/mybee/skills/m1_checkpoint/mybee-m1-d04-d12-governed-write.v8.nsp"
)
builder.PUBLIC_KEY = ROOT / (
    "domains/mybee/skills/m1_checkpoint/mybee-m1-release-public-key.v8.json"
)
builder.TOOL_CATALOG = ROOT / "domains/mybee/skills/m1_checkpoint/tool_catalog.v6.json"
builder.OPERATION_ADMISSION = ROOT / (
    "contracts/admissions/nex_eos/w80_ca00v_voucher_candidate_write_operation_admission.v1.json"
)
builder.REGISTRY = ROOT / (
    "deployment/environments/ae-product-capability-registry.mybee-m1.v9.json"
)
builder.LOCK = ROOT / "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v8.json"

builder.RELEASE_ID = "nex-mybee-m1-d04-d12-governed-write-checkpoint-v8"
builder.BUNDLE_REF = "deployment-lock://ae-mybee-m1-signed-skill-checkpoint.v8"
builder.KEY_ID = "release:nex-mybee-w80-ca00v6-governed-write-2026-12-v8"
builder.ADMISSION_ID = "w80-ca00v6-voucher-candidate-governed-write"
builder.RELEASE_VERSION = 8
builder.ADMITTED_AT = "2026-12-15T18:00:00Z"
builder.STATUS_LABEL = "mybee_w80_ca00v6_write_release"

builder.READ_SKILLS = (
    {
        "domain_code": "D04_ACCOUNTING",
        "skill_id": "MYBEE.D04.VOUCHER_CANDIDATE_CREATE",
        "capability_id": "FINANCE.VOUCHER_CANDIDATE.CREATE_V2",
        "source": (
            "domains/mybee/skills/d04_accounting/voucher_candidate_create.v1.ns"
        ),
        "oa_action": "finance:voucher-candidate:create",
        "input_contract_ref": (
            "contracts/schemas/service/nex_eos/"
            "voucher_candidate_create_command.v1.schema.json"
        ),
        "output_contract_ref": (
            "contracts/schemas/service/nex_ae/"
            "voucher_candidate_create_execution.v1.schema.json"
        ),
        "trust_policy_id": (
            "policy://nex/ae/mybee/d04-voucher-candidate-create/w80/v1"
        ),
        "admission_index": 0,
        "inputs": ("voucher_candidate_command_json",),
        "output_name": "VoucherCandidateCreateResult",
        "output_field": "voucher_candidate_result_json",
        "risk_level": "R3",
        "tool_capability": "WRITE",
        "invocation_semantics": "GOVERNED_WRITE",
        "operation_semantics": "WRITE",
        "approval_requirement": "UPSTREAM_BUSINESS_AND_USER_REVIEW_EVIDENCE",
        "runtime_contract_ref": "contract://nex/nsl/governed-write-runtime/v0.2",
        "write_semantics": {
            "side_effect": True,
            "atomicity": "ATOMIC",
            "idempotency": {
                "required": True,
                "scope": "TOOL_AND_TENANT",
                "retention": "PROVIDER_DEFINED",
                "duplicate_behavior": "RETURN_ORIGINAL_RESULT",
                "payload_conflict_behavior": "IDEMPOTENCY_CONFLICT",
            },
            "commit": {"confirmation": "EXPLICIT"},
            "approval": {"required": True},
            "preconditions": {"supported": True},
            "verification": {
                "tool_id": "FINANCE.VOUCHER_CANDIDATE.GET_V2",
                "reference_schema": {
                    "kind": "record",
                    "name": "VoucherCandidateCreateResult",
                    "fields": [
                        {
                            "name": "voucher_candidate_result_json",
                            "type": {"kind": "primitive", "name": "String"},
                        },
                        {
                            "name": "result_hash",
                            "type": {"kind": "primitive", "name": "String"},
                        },
                    ],
                },
                "consistency_hint": "READ_AFTER_WRITE_STRONG",
            },
        },
    },
)


if __name__ == "__main__":
    raise SystemExit(builder.main())
