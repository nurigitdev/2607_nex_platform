#!/usr/bin/env python3
"""Build the W80-CA00Y-B.7 organization-scoped READ artifact set."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.quality import (
    build_mybee_w80_ca00wb_temporal_read_artifacts as base,
)

base.BASE_PACKAGE = ROOT / (
    "domains/mybee/skills/m1_checkpoint/mybee-w80-ca00wb-temporal-reads.v9.nsp"
)
base.BASE_CATALOG = ROOT / "domains/mybee/skills/m1_checkpoint/tool_catalog.v7.json"
base.PACKAGE = ROOT / (
    "domains/mybee/skills/m1_checkpoint/mybee-w80-ca00yb-organization-reads.v10.nsp"
)
base.PUBLIC_KEY = ROOT / (
    "domains/mybee/skills/m1_checkpoint/mybee-m1-release-public-key.v10.json"
)
base.TOOL_CATALOG = ROOT / "domains/mybee/skills/m1_checkpoint/tool_catalog.v8.json"
base.ADMISSION = ROOT / (
    "deployment/locks/ae-mybee-w80-ca00yb7-organization-read-artifact-admission.v1.json"
)
base.D04_MANIFEST = ROOT / (
    "domains/mybee/skills/d04_accounting/organization_read_manifest.v3.json"
)
base.D12_MANIFEST = ROOT / (
    "domains/mybee/skills/d12_project/organization_read_manifest.v3.json"
)
base.KEY_ID = "release:nex-mybee-w80-ca00yb-organization-reads-2026-12-v10"
base.ARTIFACT_SET_ID = "nex-mybee-w80-ca00yb-organization-read-artifacts-v1"
base.ARTIFACT_SCHEMA = "nex.mybee.organization-read-artifact-admission.v1"
base.ADMITTED_AT = "2026-12-20T12:00:00Z"
base.ACTIVATION_OWNER = "W80-CA00Y-B.7"
base.PACK_MANIFEST_SCHEMA = "nex.mybee.organization-read-pack-manifest.v1"
base.PACK_VERSION = "3.0.0"
base.STATUS_LABEL = "mybee_w80_ca00yb7_organization_read_artifacts"
base.OPENAPI_HASH_STRICT = True

_RESPONSE = "contracts/schemas/service/nex_eos/organization_resource_read_response.v1.schema.json"

base.DEFINITIONS = (
    {
        "domain_code": "D12_PROJECT",
        "skill_id": "PROJECT.PROJECT.LIST",
        "skill_version": "3.0.0",
        "capability_id": "PROJECT.PROJECT.LIST",
        "tool_version": "3.0.0",
        "provider_operation_id": "PROJECT.PROJECT.LIST.TEMPORAL",
        "source": "domains/mybee/skills/d12_project/project_project_list.v3.ns",
        "oa_action": "project:project:read",
        "inputs": (
            ("tenant_id", "String"),
            ("requester_subject_id", "String"),
            ("temporal_selector_json", "String"),
            ("organization_scope_json", "String"),
            ("limit", "Int"),
            ("cursor", "String"),
        ),
        "output_name": "OrganizationProjectListResult",
        "output_field": "project_list_result_json",
        "request_schema": "contracts/schemas/service/nex_eos/project_temporal_list_request.v3.schema.json",
        "response_schema": "contracts/schemas/service/nex_eos/project_temporal_response.v2.schema.json",
        "openapi_ref": "#/paths/~1internal~1v2~1projects:temporal-list/post",
        "provenance": None,
    },
    {
        "domain_code": "D12_PROJECT",
        "skill_id": "PROJECT.PROJECT.GET",
        "skill_version": "3.0.0",
        "capability_id": "PROJECT.PROJECT.GET",
        "tool_version": "3.0.0",
        "provider_operation_id": "PROJECT.PROJECT.GET.TEMPORAL",
        "source": "domains/mybee/skills/d12_project/project_project_get.v3.ns",
        "oa_action": "project:project:read",
        "inputs": (
            ("tenant_id", "String"),
            ("requester_subject_id", "String"),
            ("project_code", "ProjectCode"),
            ("temporal_selector_json", "String"),
            ("organization_scope_json", "String"),
        ),
        "output_name": "OrganizationProjectGetResult",
        "output_field": "project_get_result_json",
        "request_schema": "contracts/schemas/service/nex_eos/project_temporal_get_request.v3.schema.json",
        "response_schema": "contracts/schemas/service/nex_eos/project_temporal_response.v2.schema.json",
        "openapi_ref": "#/paths/~1internal~1v2~1projects:temporal-get/post",
        "provenance": None,
    },
    {
        "domain_code": "D12_PROJECT",
        "skill_id": "BUSINESS.PROPOSAL.LIST",
        "skill_version": "2.0.0",
        "capability_id": "BUSINESS.PROPOSAL.LIST",
        "tool_version": "2.0.0",
        "provider_operation_id": "BUSINESS.PROPOSAL.LIST.TEMPORAL",
        "source": "domains/mybee/skills/d12_project/business_proposal_list.v2.ns",
        "oa_action": "business:proposal:read",
        "inputs": (
            ("tenant_id", "String"),
            ("requester_subject_id", "String"),
            ("resource_selector_json", "String"),
            ("organization_scope_json", "String"),
            ("limit", "Int"),
            ("cursor", "String"),
        ),
        "output_name": "OrganizationProposalListResult",
        "output_field": "proposal_list_result_json",
        "request_schema": "contracts/schemas/service/nex_eos/organization_proposal_list_request.v1.schema.json",
        "response_schema": _RESPONSE,
        "openapi_ref": "#/paths/~1internal~1v2~1business-proposals:temporal-list/post",
        "provenance": None,
    },
    {
        "domain_code": "D12_PROJECT",
        "skill_id": "BUSINESS.PROPOSAL.GET",
        "skill_version": "2.0.0",
        "capability_id": "BUSINESS.PROPOSAL.GET",
        "tool_version": "2.0.0",
        "provider_operation_id": "BUSINESS.PROPOSAL.GET.TEMPORAL",
        "source": "domains/mybee/skills/d12_project/business_proposal_get.v2.ns",
        "oa_action": "business:proposal:read",
        "inputs": (
            ("tenant_id", "String"),
            ("requester_subject_id", "String"),
            ("proposal_no", "String"),
            ("resource_selector_json", "String"),
            ("organization_scope_json", "String"),
        ),
        "output_name": "OrganizationProposalGetResult",
        "output_field": "proposal_get_result_json",
        "request_schema": "contracts/schemas/service/nex_eos/organization_proposal_get_request.v1.schema.json",
        "response_schema": _RESPONSE,
        "openapi_ref": "#/paths/~1internal~1v2~1business-proposals:temporal-get/post",
        "provenance": None,
    },
    {
        "domain_code": "D04_ACCOUNTING",
        "skill_id": "FINANCE.PROJECT_PNL.LIST",
        "skill_version": "2.0.0",
        "capability_id": "FINANCE.PROJECT_PNL.LIST",
        "tool_version": "2.0.0",
        "provider_operation_id": "FINANCE.PROJECT_PNL.LIST.TEMPORAL",
        "source": "domains/mybee/skills/d04_accounting/project_pnl_list.v2.ns",
        "oa_action": "project:pnl:read",
        "inputs": (
            ("tenant_id", "String"),
            ("company_id", "String"),
            ("requester_subject_id", "String"),
            ("temporal_selector_json", "String"),
            ("organization_scope_json", "String"),
            ("limit", "Int"),
            ("cursor", "String"),
        ),
        "output_name": "OrganizationProjectPnlListResult",
        "output_field": "project_pnl_list_result_json",
        "request_schema": "contracts/schemas/service/nex_eos/project_pnl_temporal_list_request.v2.schema.json",
        "response_schema": "contracts/schemas/service/nex_eos/project_pnl_temporal_response.v1.schema.json",
        "openapi_ref": "#/paths/~1internal~1v2~1finance~1project-pnl:temporal-list/post",
        "provenance": None,
    },
    {
        "domain_code": "D04_ACCOUNTING",
        "skill_id": "FINANCE.PROJECT_PNL.GET",
        "skill_version": "3.0.0",
        "capability_id": "FINANCE.PROJECT_PNL.GET",
        "tool_version": "3.0.0",
        "provider_operation_id": "FINANCE.PROJECT_PNL.GET.TEMPORAL",
        "source": "domains/mybee/skills/d04_accounting/project_pnl_get.v3.ns",
        "oa_action": "project:pnl:read",
        "inputs": (
            ("tenant_id", "String"),
            ("company_id", "String"),
            ("requester_subject_id", "String"),
            ("project_code", "ProjectCode"),
            ("temporal_selector_json", "String"),
            ("organization_scope_json", "String"),
            ("projection_version", "String"),
        ),
        "output_name": "OrganizationProjectPnlGetResult",
        "output_field": "project_pnl_get_result_json",
        "request_schema": "contracts/schemas/service/nex_eos/project_pnl_temporal_get_request.v3.schema.json",
        "response_schema": "contracts/schemas/service/nex_eos/project_pnl_temporal_response.v1.schema.json",
        "openapi_ref": "#/paths/~1internal~1v2~1finance~1project-pnl:temporal-get/post",
        "provenance": None,
    },
    {
        "domain_code": "D04_ACCOUNTING",
        "skill_id": "FINANCE.VOUCHER.LIST",
        "skill_version": "1.0.0",
        "capability_id": "FINANCE.VOUCHER.LIST",
        "tool_version": "1.0.0",
        "provider_operation_id": "FINANCE.VOUCHER.LIST.TEMPORAL",
        "source": "domains/mybee/skills/d04_accounting/finance_voucher_list.v1.ns",
        "oa_action": "finance:voucher:read",
        "inputs": (
            ("tenant_id", "String"),
            ("requester_subject_id", "String"),
            ("resource_selector_json", "String"),
            ("organization_scope_json", "String"),
            ("limit", "Int"),
            ("cursor", "String"),
        ),
        "output_name": "OrganizationVoucherListResult",
        "output_field": "voucher_list_result_json",
        "request_schema": "contracts/schemas/service/nex_eos/organization_voucher_list_request.v1.schema.json",
        "response_schema": _RESPONSE,
        "openapi_ref": "#/paths/~1internal~1v2~1vouchers:temporal-list/post",
        "provenance": None,
    },
    {
        "domain_code": "D04_ACCOUNTING",
        "skill_id": "FINANCE.VOUCHER.GET",
        "skill_version": "1.0.0",
        "capability_id": "FINANCE.VOUCHER.GET",
        "tool_version": "1.0.0",
        "provider_operation_id": "FINANCE.VOUCHER.GET.TEMPORAL",
        "source": "domains/mybee/skills/d04_accounting/finance_voucher_get.v1.ns",
        "oa_action": "finance:voucher:read",
        "inputs": (
            ("tenant_id", "String"),
            ("requester_subject_id", "String"),
            ("voucher_no", "String"),
            ("resource_selector_json", "String"),
            ("organization_scope_json", "String"),
        ),
        "output_name": "OrganizationVoucherGetResult",
        "output_field": "voucher_get_result_json",
        "request_schema": "contracts/schemas/service/nex_eos/organization_voucher_get_request.v1.schema.json",
        "response_schema": _RESPONSE,
        "openapi_ref": "#/paths/~1internal~1v2~1vouchers:temporal-get/post",
        "provenance": None,
    },
)


if __name__ == "__main__":
    raise SystemExit(base.main())
