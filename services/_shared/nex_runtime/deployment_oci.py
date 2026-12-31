from __future__ import annotations

import hashlib
import json
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .deployment_artifacts import (
    DeploymentArtifactCatalog,
    build_current_deployment_artifact_catalog,
    build_default_deployment_artifact_catalog,
)

OCI_BUILD_DEFINITIONS_SCHEMA_VERSION = "oci_build_definitions.v1"
PYTHON_BASE_IMAGE = (
    "python:3.12.13-slim-bookworm@"
    "sha256:4766d8b510c428e595d74b9cc5bbb2fae8e26316fffb4adc89908d79aacd58a2"
)
PYTHON_BUILDER_IMAGE = (
    "python:3.12.13-bookworm@"
    "sha256:3cd9086bdb30f7c9bc08a3fa621d9842e0d3f6f9291aeb4677e0547817c10b12"
)
RUST_BUILDER_IMAGE = (
    "rust:1.99.0-slim-bookworm@"
    "sha256:2c3a22f0a5533ea2dd5a16627bc841228151faa2d4de2644ac9987e4a2f1f2fa"
)
NODE_BASE_IMAGE = (
    "node:22-bookworm-slim@"
    "sha256:c3de60bf2f9dd0ac6370e6117950ff62d6e339527e7472301c9c78a017978392"
)
PYTHON_CONTAINERFILE = "deployment/oci/python-service.Containerfile"
NODE_CONTAINERFILE = "deployment/oci/ae-web.Containerfile"
AE_PRODUCT_RUNTIME_CONTEXT_PATHS = (
    "deployment/locks/mybee-hr-payroll-signed-read-activation.v1.json",
    "deployment/locks/mybee-hr-payroll-signed-read-rollback.v1.json",
    "contracts/admissions/mybee/w80_hr_payroll_signed_read_platform_compatibility.v1.json",
    "domains/mybee/compatibility/platform.ca00za9p2.v1.lock.json",
    "deployment/locks/mybee-hr-human-authority-activation.v1.json",
    "deployment/locks/mybee-hr-human-authority-rollback.v1.json",
    "contracts/admissions/mybee/w80_hr_human_authority_platform_compatibility.v1.json",
    "domains/mybee/compatibility/platform.ca00za9i6a.v1.lock.json",
    "deployment/locks/ae-mybee-m1-runtime-admission.v17.json",
    "deployment/locks/ae-mybee-m1-runtime-activation.v17.json",
    "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v16.json",
    "deployment/locks/ae-mybee-w80-ca00za9i4-read-rollback.v1.json",
    "deployment/locks/ae-mybee-w80-ca00yb7-organization-read-artifact-admission.v7.json",
    "deployment/locks/ae-mybee-m1-product-coordinator-activation.v17.json",
    "deployment/locks/ae-mybee-m1-product-coordinator-rollback.v17.json",
    "deployment/locks/ae-accounting-allocation-product-coordinator-activation.v11.json",
    "deployment/locks/ae-accounting-allocation-product-coordinator-rollback.v11.json",
    "deployment/environments/ae-product-capability-registry.mybee-m1.v17.json",
    "contracts/admissions/nex_eos/w80_leave_cancellation_read_equivalence_baseline.v1.json",
    "domains/mybee/skills/d04_accounting/organization_read_manifest.v9.json",
    "domains/mybee/skills/d12_project/organization_read_manifest.v9.json",
    "deployment/locks/mybee-hr-leave-cancellation-entry-activation.v1.json",
    "deployment/locks/mybee-hr-leave-cancellation-entry-activation.v2.json",
    "deployment/locks/mybee-hr-leave-cancellation-entry-rollback.v1.json",
    "deployment/locks/mybee-hr-leave-cancellation-entry-rollback.v2.json",
    "contracts/admissions/mybee/w80_leave_cancellation_public_entry_platform_compatibility.v1.json",
    "contracts/admissions/mybee/w80_leave_cancellation_public_entry_platform_compatibility.v2.json",
    "domains/mybee/compatibility/platform.ca00za9i4.v1.lock.json",
    "domains/mybee/compatibility/platform.ca00za9i4.v2.lock.json",
    "deployment/locks/ae-mybee-m1-runtime-admission.v16.json",
    "deployment/locks/ae-mybee-m1-runtime-activation.v16.json",
    "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v15.json",
    "deployment/locks/ae-mybee-w80-ca00za9h3-read-rollback.v1.json",
    "deployment/locks/ae-mybee-w80-ca00yb7-organization-read-artifact-admission.v6.json",
    "deployment/locks/ae-mybee-m1-product-coordinator-activation.v16.json",
    "deployment/locks/ae-mybee-m1-product-coordinator-rollback.v16.json",
    "deployment/locks/ae-accounting-allocation-product-coordinator-activation.v10.json",
    "deployment/locks/ae-accounting-allocation-product-coordinator-rollback.v10.json",
    "deployment/environments/ae-product-capability-registry.mybee-m1.v16.json",
    "contracts/admissions/nex_eos/w80_historical_workforce_read_equivalence_baseline.v1.json",
    "domains/mybee/skills/d04_accounting/organization_read_manifest.v8.json",
    "domains/mybee/skills/d12_project/organization_read_manifest.v8.json",
    "deployment/locks/ae-mybee-m1-runtime-admission.v15.json",
    "deployment/locks/ae-mybee-m1-runtime-activation.v15.json",
    "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v14.json",
    "deployment/locks/ae-mybee-w80-ca00za9h2-read-rollback.v1.json",
    "deployment/locks/ae-mybee-w80-ca00yb7-organization-read-artifact-admission.v5.json",
    "deployment/locks/ae-mybee-m1-product-coordinator-activation.v15.json",
    "deployment/locks/ae-mybee-m1-product-coordinator-rollback.v15.json",
    "deployment/locks/ae-accounting-allocation-product-coordinator-activation.v9.json",
    "deployment/locks/ae-accounting-allocation-product-coordinator-rollback.v9.json",
    "deployment/environments/ae-product-capability-registry.mybee-m1.v15.json",
    "contracts/admissions/nex_eos/w80_history_source_read_equivalence_baseline.v1.json",
    "domains/mybee/skills/d04_accounting/organization_read_manifest.v7.json",
    "domains/mybee/skills/d12_project/organization_read_manifest.v7.json",
    "deployment/locks/ae-mybee-m1-runtime-admission.v14.json",
    "deployment/locks/ae-mybee-m1-runtime-activation.v14.json",
    "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v13.json",
    "deployment/locks/ae-mybee-w80-ca00za9g-read-rollback.v1.json",
    "deployment/locks/ae-mybee-w80-ca00yb7-organization-read-artifact-admission.v4.json",
    "deployment/locks/ae-mybee-m1-product-coordinator-activation.v14.json",
    "deployment/locks/ae-mybee-m1-product-coordinator-rollback.v14.json",
    "deployment/locks/ae-accounting-allocation-product-coordinator-activation.v8.json",
    "deployment/locks/ae-accounting-allocation-product-coordinator-rollback.v8.json",
    "deployment/environments/ae-product-capability-registry.mybee-m1.v14.json",
    "contracts/admissions/nex_eos/w80_hr_product_entry_read_equivalence_baseline.v1.json",
    "domains/mybee/skills/d04_accounting/organization_read_manifest.v6.json",
    "domains/mybee/skills/d12_project/organization_read_manifest.v6.json",
    "deployment/locks/ae-mybee-m1-runtime-admission.v13.json",
    "deployment/locks/ae-mybee-m1-runtime-activation.v13.json",
    "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v12.json",
    "deployment/locks/ae-mybee-w80-ca00za9ea-read-rollback.v1.json",
    "deployment/locks/ae-mybee-w80-ca00yb7-organization-read-artifact-admission.v3.json",
    "deployment/locks/ae-mybee-m1-product-coordinator-activation.v13.json",
    "deployment/locks/ae-mybee-m1-product-coordinator-rollback.v13.json",
    "deployment/locks/ae-accounting-allocation-product-coordinator-activation.v7.json",
    "deployment/locks/ae-accounting-allocation-product-coordinator-rollback.v7.json",
    "deployment/environments/ae-product-capability-registry.mybee-m1.v13.json",
    "contracts/admissions/nex_eos/w80_attendance_review_read_equivalence_baseline.v1.json",
    "domains/mybee/skills/d04_accounting/organization_read_manifest.v5.json",
    "domains/mybee/skills/d12_project/organization_read_manifest.v5.json",
    "deployment/locks/ae-mybee-m1-runtime-admission.v12.json",
    "deployment/locks/ae-mybee-m1-runtime-activation.v12.json",
    "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v11.json",
    "deployment/locks/ae-mybee-w80-ca00za9cc-read-rollback.v1.json",
    "deployment/locks/ae-mybee-w80-ca00yb7-organization-read-artifact-admission.v2.json",
    "deployment/locks/ae-mybee-m1-product-coordinator-activation.v12.json",
    "deployment/locks/ae-mybee-m1-product-coordinator-rollback.v12.json",
    "deployment/locks/ae-accounting-allocation-product-coordinator-activation.v6.json",
    "deployment/locks/ae-accounting-allocation-product-coordinator-rollback.v6.json",
    "deployment/environments/ae-product-capability-registry.mybee-m1.v12.json",
    "contracts/admissions/nex_eos/w80_hr_owner_read_equivalence_baseline.v1.json",
    "domains/mybee/skills/d04_accounting/organization_read_manifest.v4.json",
    "domains/mybee/skills/d12_project/organization_read_manifest.v4.json",
    "deployment/locks/ae-mybee-m1-runtime-admission.v11.json",
    "deployment/locks/ae-mybee-m1-runtime-activation.v11.json",
    "deployment/locks/ae-mybee-m1-runtime-admission.v10.json",
    "deployment/locks/ae-mybee-m1-runtime-activation.v10.json",
    "deployment/locks/ae-mybee-m1-runtime-admission.v9.json",
    "deployment/locks/ae-mybee-m1-runtime-activation.v9.json",
    "deployment/locks/ae-mybee-m1-runtime-admission.v8.json",
    "deployment/locks/ae-mybee-m1-runtime-activation.v8.json",
    "deployment/locks/ae-mybee-m1-runtime-admission.v7.json",
    "deployment/locks/ae-mybee-m1-runtime-activation.v7.json",
    "deployment/locks/ae-mybee-m1-runtime-admission.v6.json",
    "deployment/locks/ae-mybee-m1-runtime-activation.v6.json",
    "deployment/locks/ae-mybee-m1-runtime-admission.v5.json",
    "deployment/locks/ae-mybee-m1-runtime-activation.v5.json",
    "deployment/locks/ae-mybee-m1-runtime-admission.v4.json",
    "deployment/locks/ae-mybee-m1-runtime-admission.v3.json",
    "deployment/locks/ae-mybee-m1-runtime-admission.v2.json",
    "deployment/locks/ae-mybee-m1-runtime-activation.v4.json",
    "deployment/locks/ae-mybee-m1-runtime-activation.v3.json",
    "deployment/locks/ae-mybee-m1-runtime-activation.v2.json",
    "deployment/locks/ae-mybee-m1-generalized-rollback.v3.json",
    "deployment/locks/ae-mybee-m1-generalized-rollback.v2.json",
    "deployment/locks/ae-mybee-m1-generalized-rollback.v1.json",
    "deployment/locks/ae-mybee-m1-product-coordinator-activation.v6.json",
    "deployment/locks/ae-mybee-m1-product-coordinator-rollback.v6.json",
    "deployment/locks/ae-mybee-m1-product-coordinator-activation.v9.json",
    "deployment/locks/ae-mybee-m1-product-coordinator-rollback.v9.json",
    "deployment/locks/ae-mybee-m1-product-coordinator-activation.v10.json",
    "deployment/locks/ae-mybee-m1-product-coordinator-rollback.v10.json",
    "deployment/locks/ae-mybee-m1-product-coordinator-activation.v11.json",
    "deployment/locks/ae-mybee-m1-product-coordinator-rollback.v11.json",
    "deployment/locks/ae-mybee-m1-product-coordinator-activation.v8.json",
    "deployment/locks/ae-mybee-m1-product-coordinator-rollback.v8.json",
    "deployment/locks/ae-mybee-m1-product-coordinator-activation.v7.json",
    "deployment/locks/ae-mybee-m1-product-coordinator-rollback.v7.json",
    "deployment/locks/ae-mybee-m1-product-coordinator-activation.v5.json",
    "deployment/locks/ae-mybee-m1-product-coordinator-rollback.v5.json",
    "deployment/locks/ae-mybee-m1-product-coordinator-activation.v4.json",
    "deployment/locks/ae-mybee-m1-product-coordinator-rollback.v4.json",
    "deployment/locks/ae-mybee-m1-product-coordinator-activation.v3.json",
    "deployment/locks/ae-mybee-m1-product-coordinator-activation.v2.json",
    "deployment/locks/ae-mybee-m1-product-coordinator-activation.v1.json",
    "deployment/locks/ae-mybee-m1-product-coordinator-rollback.v3.json",
    "deployment/locks/ae-mybee-m1-product-coordinator-rollback.v2.json",
    "deployment/locks/ae-mybee-m1-product-coordinator-rollback.v1.json",
    "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v3.json",
    "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v9.json",
    "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v10.json",
    "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v8.json",
    "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v7.json",
    "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v6.json",
    "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v5.json",
    "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v4.json",
    "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v2.json",
    "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v1.json",
    "deployment/locks/ae-mybee-w80-ca00v4-read-wave-rollback.v1.json",
    "deployment/locks/ae-mybee-w80-ca00v5-read-wave-rollback.v1.json",
    "deployment/locks/ae-mybee-w80-ca00v6-write-wave-rollback.v1.json",
    "deployment/locks/ae-mybee-w80-ca00wb7-temporal-read-rollback.v1.json",
    "deployment/locks/ae-mybee-w80-ca00wb-temporal-read-artifact-admission.v1.json",
    "deployment/locks/ae-mybee-w80-ca00yb7-organization-read-artifact-admission.v1.json",
    "deployment/locks/ae-mybee-w80-ca00yb7-organization-read-rollback.v1.json",
    "deployment/locks/ae-accounting-allocation-product-coordinator-activation.v3.json",
    "deployment/locks/ae-accounting-allocation-product-coordinator-rollback.v3.json",
    "deployment/locks/ae-accounting-allocation-product-coordinator-activation.v4.json",
    "deployment/locks/ae-accounting-allocation-product-coordinator-rollback.v4.json",
    "deployment/locks/ae-accounting-allocation-product-coordinator-activation.v5.json",
    "deployment/locks/ae-accounting-allocation-product-coordinator-rollback.v5.json",
    "deployment/locks/ae-accounting-allocation-product-coordinator-activation.v2.json",
    "deployment/locks/ae-accounting-allocation-product-coordinator-rollback.v2.json",
    "deployment/locks/ae-accounting-allocation-product-coordinator-activation.v1.json",
    "deployment/locks/ae-accounting-allocation-product-coordinator-rollback.v1.json",
    "deployment/locks/nsl-v0.2.1-wheel.json",
    "deployment/environments/ae-product-capability-registry.mybee-m1.v9.json",
    "deployment/environments/ae-product-capability-registry.mybee-m1.v10.json",
    "deployment/environments/ae-product-capability-registry.mybee-m1.v11.json",
    "deployment/environments/ae-product-capability-registry.mybee-m1.v8.json",
    "deployment/environments/ae-product-capability-registry.mybee-m1.v7.json",
    "deployment/environments/ae-product-capability-registry.mybee-m1.v6.json",
    "deployment/environments/ae-product-capability-registry.mybee-m1.v5.json",
    "deployment/environments/ae-product-capability-registry.mybee-m1.v4.json",
    "deployment/environments/ae-product-capability-registry.mybee-m1.v3.json",
    "deployment/environments/ae-product-capability-registry.mybee-m1.v2.json",
    "deployment/product/config/project-agent-profile-policy.v1.json",
    "domains/mybee/config/m1_transaction_preparation_registry.v1.json",
    "domains/mybee/config/expense_account_semantic_policy.v1.json",
    "domains/mybee/skills/m1_checkpoint/context.json",
    "domains/mybee/skills/m1_checkpoint/mybee-m1-d04-d12-governed-write.v8.nsp",
    "domains/mybee/skills/m1_checkpoint/mybee-w80-ca00wb-temporal-reads.v9.nsp",
    "domains/mybee/skills/m1_checkpoint/mybee-w80-ca00yb-organization-reads.v10.nsp",
    "domains/mybee/skills/m1_checkpoint/mybee-m1-d04-d12-read-wave.v7.nsp",
    "domains/mybee/skills/m1_checkpoint/mybee-m1-d04-d12-read-wave.v6.nsp",
    "domains/mybee/skills/m1_checkpoint/mybee-m1-d04-d12-allocation-pnl.v5.nsp",
    "domains/mybee/skills/m1_checkpoint/mybee-m1-d04-d12-allocation.v4.nsp",
    "domains/mybee/skills/m1_checkpoint/mybee-m1-d04-d12.v3.nsp",
    "domains/mybee/skills/m1_checkpoint/mybee-m1-d04-d12.v2.nsp",
    "domains/mybee/skills/m1_checkpoint/mybee-m1-d04-d12.v1.nsp",
    "domains/mybee/skills/m1_checkpoint/mybee-m1-release-public-key.v3.json",
    "domains/mybee/skills/m1_checkpoint/mybee-m1-release-public-key.v9.json",
    "domains/mybee/skills/m1_checkpoint/mybee-m1-release-public-key.v10.json",
    "domains/mybee/skills/m1_checkpoint/mybee-m1-release-public-key.v8.json",
    "domains/mybee/skills/m1_checkpoint/mybee-m1-release-public-key.v7.json",
    "domains/mybee/skills/m1_checkpoint/mybee-m1-release-public-key.v6.json",
    "domains/mybee/skills/m1_checkpoint/mybee-m1-release-public-key.v5.json",
    "domains/mybee/skills/m1_checkpoint/mybee-m1-release-public-key.v4.json",
    "domains/mybee/skills/m1_checkpoint/mybee-m1-release-public-key.v2.json",
    "domains/mybee/skills/m1_checkpoint/mybee-m1-release-public-key.v1.json",
    "domains/mybee/skills/m1_checkpoint/tool_catalog.v1.json",
    "domains/mybee/skills/m1_checkpoint/tool_catalog.v7.json",
    "domains/mybee/skills/m1_checkpoint/tool_catalog.v8.json",
    "domains/mybee/skills/m1_checkpoint/tool_catalog.v6.json",
    "domains/mybee/skills/m1_checkpoint/tool_catalog.v5.json",
    "domains/mybee/skills/m1_checkpoint/tool_catalog.v4.json",
    "domains/mybee/skills/m1_checkpoint/tool_catalog.v3.json",
    "domains/mybee/skills/m1_checkpoint/tool_catalog.v2.json",
    "domains/mybee/skills/d04_accounting/allocation_execution.v1.ns",
    "domains/mybee/skills/d04_accounting/cost_allocation_verify.v1.ns",
    "domains/mybee/skills/d04_accounting/fx_rate_history.v1.ns",
    "domains/mybee/skills/d04_accounting/fx_rate_resolve.v1.ns",
    "domains/mybee/skills/d04_accounting/project_pnl_get.v1.ns",
    "domains/mybee/skills/d04_accounting/project_pnl_get.v2.ns",
    "domains/mybee/skills/d04_accounting/project_pnl_list.v1.ns",
    "domains/mybee/skills/d04_accounting/project_pnl_get.v3.ns",
    "domains/mybee/skills/d04_accounting/project_pnl_list.v2.ns",
    "domains/mybee/skills/d04_accounting/finance_voucher_get.v1.ns",
    "domains/mybee/skills/d04_accounting/finance_voucher_list.v1.ns",
    "domains/mybee/skills/d04_accounting/organization_read_manifest.v3.json",
    "domains/mybee/skills/d04_accounting/temporal_read_manifest.v2.json",
    "domains/mybee/skills/d04_accounting/project_pnl_reconcile.v1.ns",
    "domains/mybee/skills/d04_accounting/voucher_candidate_create.v1.ns",
    "domains/mybee/skills/d04_accounting/journal_posting.v1_0_2.ns",
    "domains/mybee/skills/d04_accounting/journal_posting.v1_0_1.ns",
    "domains/mybee/skills/d04_accounting/journal_posting.v1.ns",
    "domains/mybee/skills/d04_accounting/manifest.v1.json",
    "domains/mybee/skills/d04_accounting/tool_bindings.v1.json",
    "domains/mybee/skills/d12_project/work_code_context.v1.ns",
    "domains/mybee/skills/d12_project/business_readiness.v1.ns",
    "domains/mybee/skills/d12_project/work_assignment_list.v1.ns",
    "domains/mybee/skills/d12_project/project_project_get.v2.ns",
    "domains/mybee/skills/d12_project/project_project_list.v2.ns",
    "domains/mybee/skills/d12_project/project_project_get.v3.ns",
    "domains/mybee/skills/d12_project/project_project_list.v3.ns",
    "domains/mybee/skills/d12_project/business_proposal_get.v2.ns",
    "domains/mybee/skills/d12_project/business_proposal_list.v2.ns",
    "domains/mybee/skills/d12_project/organization_read_manifest.v3.json",
    "domains/mybee/skills/d12_project/temporal_read_manifest.v2.json",
    "domains/mybee/skills/d12_project/manifest.v1.json",
    "domains/mybee/skills/d12_project/tool_bindings.v1.json",
    "domains/mybee/skills/tool_inventory.v1.json",
    "contracts/admissions/nex_eos/w70_tool_contract_admission.v1.json",
    "contracts/admissions/nex_eos/w80_project_pnl_operation_admission.v1.json",
    "contracts/admissions/nex_eos/w80_ca00v_read_wave_operation_admission.v1.json",
    "contracts/admissions/nex_eos/w80_ca00v_remaining_read_operation_admission.v1.json",
    "contracts/admissions/nex_eos/w80_ca00v_voucher_candidate_write_operation_admission.v1.json",
    "contracts/openapi/nex-eos.openapi.yaml",
    "contracts/schemas/service/nex_ae/voucher_candidate_create_execution.v1.schema.json",
    "contracts/schemas/service/nex_eos",
    "domains/mybee/catalog/work_codes/catalog.v1.json",
    "domains/mybee/catalog/work_codes/schema.json",
)
_EXCLUDED_PARTS = {"__pycache__", ".pytest_cache", "node_modules", "test", "tests"}
_EXCLUDED_SUFFIXES = {".pyc", ".pyo"}


class OciBuildDefinitionError(ValueError):
    pass


@dataclass(frozen=True)
class OciBuildDefinition:
    artifact_id: str
    containerfile: str
    target: str
    platform: str
    base_image: str
    context_paths: tuple[str, ...]
    builder_images: tuple[str, ...] = ()


@dataclass(frozen=True)
class OciContextFile:
    path: str
    sha256: str
    size: int


@dataclass(frozen=True)
class OciBuildContextManifest:
    schema_version: str
    artifact_id: str
    target: str
    files: tuple[OciContextFile, ...]


def build_default_oci_definitions(
    catalog: DeploymentArtifactCatalog | None = None,
) -> tuple[OciBuildDefinition, ...]:
    artifact_catalog = catalog or build_default_deployment_artifact_catalog()
    definitions = []
    for artifact in artifact_catalog.artifacts:
        if artifact.kind == "python-service":
            service_id = artifact.owner
            context_paths = (
                *artifact.source_roots,
                f"database/{service_id}",
                "scripts/db",
                "deployment/locks/python-production.lock",
                "deployment/security/production-configuration.yaml",
                *(
                    AE_PRODUCT_RUNTIME_CONTEXT_PATHS
                    if artifact.build_target == "ae-product-runtime"
                    else ()
                ),
            )
            containerfile = PYTHON_CONTAINERFILE
            base_image = PYTHON_BASE_IMAGE
            builder_images = (PYTHON_BUILDER_IMAGE, RUST_BUILDER_IMAGE)
        else:
            context_paths = (
                "apps/nex-ae-web/package.json",
                "apps/nex-ae-web/package-lock.json",
                "apps/nex-ae-web/index.html",
                "apps/nex-ae-web/vite.config.ts",
                "apps/nex-ae-web/tsconfig.json",
                "apps/nex-ae-web/src",
                "apps/nex-ae-web/scripts/serve.mjs",
            )
            containerfile = NODE_CONTAINERFILE
            base_image = NODE_BASE_IMAGE
            builder_images = ()
        definitions.append(
            OciBuildDefinition(
                artifact_id=artifact.artifact_id,
                containerfile=containerfile,
                target=artifact.build_target,
                platform="linux/amd64",
                base_image=base_image,
                context_paths=context_paths,
                builder_images=builder_images,
            )
        )
    result = tuple(definitions)
    validate_oci_build_definitions(result, artifact_catalog)
    return result


def build_current_oci_definitions() -> tuple[OciBuildDefinition, ...]:
    return build_default_oci_definitions(build_current_deployment_artifact_catalog())


def validate_oci_build_definitions(
    definitions: tuple[OciBuildDefinition, ...],
    catalog: DeploymentArtifactCatalog,
) -> None:
    errors: list[str] = []
    artifact_ids = {artifact.artifact_id for artifact in catalog.artifacts}
    definition_ids: set[str] = set()
    targets: set[str] = set()
    for definition in definitions:
        if definition.artifact_id in definition_ids:
            errors.append(
                f"duplicate OCI artifact definition: {definition.artifact_id}"
            )
        definition_ids.add(definition.artifact_id)
        if definition.artifact_id not in artifact_ids:
            errors.append(f"unknown OCI artifact definition: {definition.artifact_id}")
        if definition.target in targets:
            errors.append(f"duplicate OCI target: {definition.target}")
        targets.add(definition.target)
        if definition.platform != "linux/amd64":
            errors.append(f"unsupported OCI platform: {definition.artifact_id}")
        if re.fullmatch(r"[^@]+@sha256:[0-9a-f]{64}", definition.base_image) is None:
            errors.append(f"base image is not digest pinned: {definition.artifact_id}")
        if len(set(definition.builder_images)) != len(definition.builder_images):
            errors.append(f"duplicate builder image: {definition.artifact_id}")
        if any(
            re.fullmatch(r"[^@]+@sha256:[0-9a-f]{64}", image) is None
            for image in definition.builder_images
        ):
            errors.append(
                f"builder image is not digest pinned: {definition.artifact_id}"
            )
        if not definition.containerfile.endswith(".Containerfile"):
            errors.append(f"invalid Containerfile path: {definition.artifact_id}")
        if not definition.context_paths:
            errors.append(f"empty OCI context: {definition.artifact_id}")
        if len(set(definition.context_paths)) != len(definition.context_paths):
            errors.append(f"duplicate OCI context path: {definition.artifact_id}")
        for context_path in definition.context_paths:
            path = Path(context_path)
            if path.is_absolute() or ".." in path.parts:
                errors.append(f"unsafe OCI context path: {definition.artifact_id}")
    for missing in sorted(artifact_ids - definition_ids):
        errors.append(f"artifact has no OCI definition: {missing}")
    if errors:
        raise OciBuildDefinitionError("; ".join(errors))


def validate_oci_containerfiles(
    root: Path,
    definitions: tuple[OciBuildDefinition, ...],
) -> None:
    errors: list[str] = []
    by_path: dict[str, str] = {}
    for definition in definitions:
        path = root / definition.containerfile
        try:
            text = by_path.setdefault(
                definition.containerfile, path.read_text(encoding="utf-8")
            )
        except OSError:
            errors.append(f"Containerfile is missing: {definition.containerfile}")
            continue
        if definition.base_image not in text:
            errors.append(f"base image digest drift: {definition.artifact_id}")
        if any(image not in text for image in definition.builder_images):
            errors.append(f"builder image digest drift: {definition.artifact_id}")
        if f" AS {definition.target}" not in text:
            errors.append(f"OCI target is missing: {definition.artifact_id}")
        if "USER " not in text:
            errors.append(f"non-root user is missing: {definition.artifact_id}")
        if "ADD " in text:
            errors.append(f"ADD is prohibited: {definition.artifact_id}")
    python_text = by_path.get(PYTHON_CONTAINERFILE, "")
    if "--no-deps --require-hashes" not in python_text:
        errors.append("Python Containerfile does not enforce the production lock")
    if "--no-index --no-deps" not in python_text:
        errors.append(
            "Python Containerfile does not isolate runtime wheel installation"
        )
    node_text = by_path.get(NODE_CONTAINERFILE, "")
    if "npm ci --ignore-scripts" not in node_text:
        errors.append("Node Containerfile does not enforce npm ci")
    if "FROM ${NODE_BASE_IMAGE} AS ae-web-build" not in node_text:
        errors.append("Node Containerfile does not define the build stage")
    if "COPY --from=ae-web-build" not in node_text:
        errors.append("Node Containerfile does not isolate the runtime artifact")
    if "ENTRYPOINT []" not in node_text:
        errors.append("Node Containerfile does not clear the base entrypoint")
    if errors:
        raise OciBuildDefinitionError("; ".join(errors))


def materialize_oci_build_context(
    root: Path,
    destination: Path,
    definition: OciBuildDefinition,
) -> OciBuildContextManifest:
    if destination.exists():
        raise OciBuildDefinitionError("OCI context destination already exists")
    destination.mkdir(parents=True)
    _copy_path(root, destination, definition.containerfile, "Containerfile")
    for context_path in definition.context_paths:
        _copy_path(root, destination, context_path, context_path)
    return inspect_oci_build_context(destination, definition)


def inspect_oci_build_context(
    destination: Path,
    definition: OciBuildDefinition,
) -> OciBuildContextManifest:
    files = tuple(
        OciContextFile(
            path=path.relative_to(destination).as_posix(),
            sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
            size=path.stat().st_size,
        )
        for path in sorted(item for item in destination.rglob("*") if item.is_file())
    )
    manifest = OciBuildContextManifest(
        schema_version=OCI_BUILD_DEFINITIONS_SCHEMA_VERSION,
        artifact_id=definition.artifact_id,
        target=definition.target,
        files=files,
    )
    if not files:
        raise OciBuildDefinitionError("OCI context contains no files")
    return manifest


def oci_build_context_projection(
    manifest: OciBuildContextManifest,
) -> dict[str, Any]:
    return {
        "schema_version": manifest.schema_version,
        "artifact_id": manifest.artifact_id,
        "target": manifest.target,
        "files": [
            {"path": item.path, "sha256": item.sha256, "size": item.size}
            for item in manifest.files
        ],
        "file_count": len(manifest.files),
        "byte_count": sum(item.size for item in manifest.files),
    }


def oci_build_context_digest(manifest: OciBuildContextManifest) -> str:
    payload = json.dumps(
        oci_build_context_projection(manifest),
        ensure_ascii=True,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("ascii")
    return f"sha256:{hashlib.sha256(payload).hexdigest()}"


def _copy_path(
    root: Path, destination: Path, source_value: str, target_value: str
) -> None:
    source = root / source_value
    target = destination / target_value
    if not source.exists():
        raise OciBuildDefinitionError(f"OCI context source is missing: {source_value}")
    if source.is_file():
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        return
    for path in sorted(item for item in source.rglob("*") if item.is_file()):
        relative = path.relative_to(source)
        if _excluded_context_file(relative):
            continue
        output = target / relative
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, output)


def _excluded_context_file(path: Path) -> bool:
    return bool(
        _EXCLUDED_PARTS.intersection(path.parts)
        or path.suffix in _EXCLUDED_SUFFIXES
        or path.name == ".DS_Store"
    )
