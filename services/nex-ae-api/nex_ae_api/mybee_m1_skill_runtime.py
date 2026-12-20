from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from mybee_ax.integrations import (
    M1_ALLOCATION_CAPABILITY_ID,
    M1_COST_ALLOCATION_VERIFY_CAPABILITY_ID,
    M1_D04_CAPABILITY_ID,
    M1_D12_CAPABILITY_ID,
    M1_FX_RATE_HISTORY_CAPABILITY_ID,
    M1_FX_RATE_RESOLVE_CAPABILITY_ID,
    M1_PROJECT_BUSINESS_READINESS_CAPABILITY_ID,
    M1_PROJECT_GET_CAPABILITY_ID,
    M1_PROJECT_LIST_CAPABILITY_ID,
    M1_PROJECT_PNL_CAPABILITY_ID,
    M1_PROJECT_PNL_GET_CAPABILITY_ID,
    M1_PROJECT_PNL_LIST_CAPABILITY_ID,
    M1_PROJECT_WORK_ASSIGNMENT_LIST_CAPABILITY_ID,
    M1_PROPOSAL_GET_CAPABILITY_ID,
    M1_PROPOSAL_LIST_CAPABILITY_ID,
    M1_VOUCHER_CANDIDATE_CREATE_CAPABILITY_ID,
    M1_VOUCHER_GET_CAPABILITY_ID,
    M1_VOUCHER_LIST_CAPABILITY_ID,
    load_m1_signed_skill_release,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

from nex_ae_api.nsl_eos_journal_execution import (
    EOS_JOURNAL_POST_OPERATION,
    build_default_eos_journal_execution_port,
)
from nex_ae_api.nsl_eos_journal_reconciliation import (
    EOS_JOURNAL_RECONCILE_OPERATION,
    build_default_eos_journal_reconciliation_adapter,
)
from nex_ae_api.nsl_eos_journal_verification import (
    build_default_eos_journal_verification_adapter,
)
from nex_ae_api.nsl_eos_project_pnl_reconcile import (
    EOS_PROJECT_PNL_RECONCILE_OPERATION,
    HttpEosProjectPnlReconcileAdapter,
)
from nex_ae_api.nsl_eos_project_work_code_read import (
    EOS_PROJECT_WORK_CODE_GET_OPERATION,
    HttpEosProjectWorkCodeReadAdapter,
)
from nex_ae_api.nsl_eos_read_wave import (
    HttpEosCostAllocationVerifyAdapter,
    HttpEosFxRateHistoryAdapter,
    HttpEosFxRateResolveAdapter,
    HttpEosOrganizationResourceReadAdapter,
    HttpEosProjectBusinessReadinessAdapter,
    HttpEosProjectPnlGetAdapter,
    HttpEosProjectWorkAssignmentListAdapter,
    HttpEosTemporalProjectGetAdapter,
    HttpEosTemporalProjectListAdapter,
    HttpEosTemporalProjectPnlGetAdapter,
    HttpEosTemporalProjectPnlListAdapter,
)
from nex_ae_api.nsl_eos_voucher_candidate_create import (
    EOS_VOUCHER_CANDIDATE_CREATE_OPERATION,
    HttpEosVoucherCandidateCreateAdapter,
)
from nex_ae_api.product_capabilities import load_product_capability_registry
from nex_ae_api.product_skill_catalog import (
    ProductOperationAdapterContext,
    ProductOperationAdapterRegistration,
    ProductOperationAdapterRegistry,
    ProductOperationAdapterSet,
    ProductSkillCatalogError,
    VerifiedProductSkillCatalog,
)

MYBEE_M1_BACKEND_PROFILE = "NSL_V02_IN_PROCESS"
ROOT = Path(__file__).resolve().parents[3]
DEFAULT_M1_RELEASE_LOCK = (
    ROOT / "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v3.json"
)


def build_mybee_m1_operation_adapter_registry(
    *,
    include_allocation: bool = False,
    include_project_pnl: bool = False,
    include_read_wave: bool = False,
    include_remaining_read_wave: bool = False,
    include_voucher_candidate_create: bool = False,
    include_temporal_read_wave: bool = False,
    include_organization_read_wave: bool = False,
) -> ProductOperationAdapterRegistry:
    registrations = [
        ProductOperationAdapterRegistration(
            capability_id=M1_D04_CAPABILITY_ID,
            operation_semantics="WRITE",
            backend_profile=MYBEE_M1_BACKEND_PROFILE,
            adapter_id="nex-ae:eos-journal-controlled-write:v1",
            operation_ids=(
                EOS_JOURNAL_POST_OPERATION,
                EOS_JOURNAL_RECONCILE_OPERATION,
            ),
            factory=_build_d04_adapters,
        ),
        ProductOperationAdapterRegistration(
            capability_id=M1_D12_CAPABILITY_ID,
            operation_semantics="READ",
            backend_profile=MYBEE_M1_BACKEND_PROFILE,
            adapter_id="nex-ae:eos-project-work-code-read:v1",
            operation_ids=(EOS_PROJECT_WORK_CODE_GET_OPERATION,),
            factory=_build_d12_adapters,
        ),
    ]
    if include_allocation:
        registrations.append(
            ProductOperationAdapterRegistration(
                capability_id=M1_ALLOCATION_CAPABILITY_ID,
                operation_semantics="WRITE",
                backend_profile=MYBEE_M1_BACKEND_PROFILE,
                adapter_id="nex-ae:eos-accounting-allocation:v1",
                operation_ids=(M1_ALLOCATION_CAPABILITY_ID,),
                factory=_build_allocation_adapters,
            )
        )
    if include_project_pnl:
        registrations.append(
            ProductOperationAdapterRegistration(
                capability_id=M1_PROJECT_PNL_CAPABILITY_ID,
                operation_semantics="READ",
                backend_profile=MYBEE_M1_BACKEND_PROFILE,
                adapter_id="nex-ae:eos-project-pnl-reconcile-read:v1",
                operation_ids=(EOS_PROJECT_PNL_RECONCILE_OPERATION,),
                factory=_build_project_pnl_adapters,
            )
        )
    if include_read_wave:
        registrations.extend(
            (
                ProductOperationAdapterRegistration(
                    capability_id=M1_PROJECT_BUSINESS_READINESS_CAPABILITY_ID,
                    operation_semantics="READ",
                    backend_profile=MYBEE_M1_BACKEND_PROFILE,
                    adapter_id="nex-ae:eos-project-business-readiness-read:v1",
                    operation_ids=(M1_PROJECT_BUSINESS_READINESS_CAPABILITY_ID,),
                    factory=_build_project_business_readiness_adapters,
                ),
                ProductOperationAdapterRegistration(
                    capability_id=M1_PROJECT_WORK_ASSIGNMENT_LIST_CAPABILITY_ID,
                    operation_semantics="READ",
                    backend_profile=MYBEE_M1_BACKEND_PROFILE,
                    adapter_id="nex-ae:eos-project-work-assignment-list-read:v1",
                    operation_ids=(M1_PROJECT_WORK_ASSIGNMENT_LIST_CAPABILITY_ID,),
                    factory=_build_project_work_assignment_list_adapters,
                ),
            )
        )
        if not include_temporal_read_wave:
            registrations.append(
                ProductOperationAdapterRegistration(
                    capability_id=M1_PROJECT_PNL_GET_CAPABILITY_ID,
                    operation_semantics="READ",
                    backend_profile=MYBEE_M1_BACKEND_PROFILE,
                    adapter_id="nex-ae:eos-project-pnl-get-read:v1",
                    operation_ids=(M1_PROJECT_PNL_GET_CAPABILITY_ID,),
                    factory=_build_project_pnl_get_adapters,
                )
            )
    if include_remaining_read_wave:
        registrations.extend(
            (
                ProductOperationAdapterRegistration(
                    capability_id=M1_COST_ALLOCATION_VERIFY_CAPABILITY_ID,
                    operation_semantics="READ",
                    backend_profile=MYBEE_M1_BACKEND_PROFILE,
                    adapter_id="nex-ae:eos-cost-allocation-verify-read:v1",
                    operation_ids=(M1_COST_ALLOCATION_VERIFY_CAPABILITY_ID,),
                    factory=_build_cost_allocation_verify_adapters,
                ),
                ProductOperationAdapterRegistration(
                    capability_id=M1_FX_RATE_HISTORY_CAPABILITY_ID,
                    operation_semantics="READ",
                    backend_profile=MYBEE_M1_BACKEND_PROFILE,
                    adapter_id="nex-ae:eos-fx-rate-history-read:v1",
                    operation_ids=(M1_FX_RATE_HISTORY_CAPABILITY_ID,),
                    factory=_build_fx_rate_history_adapters,
                ),
                ProductOperationAdapterRegistration(
                    capability_id=M1_FX_RATE_RESOLVE_CAPABILITY_ID,
                    operation_semantics="READ",
                    backend_profile=MYBEE_M1_BACKEND_PROFILE,
                    adapter_id="nex-ae:eos-fx-rate-resolve-read:v1",
                    operation_ids=(M1_FX_RATE_RESOLVE_CAPABILITY_ID,),
                    factory=_build_fx_rate_resolve_adapters,
                ),
            )
        )
    if include_voucher_candidate_create:
        registrations.append(
            ProductOperationAdapterRegistration(
                capability_id=M1_VOUCHER_CANDIDATE_CREATE_CAPABILITY_ID,
                operation_semantics="WRITE",
                backend_profile=MYBEE_M1_BACKEND_PROFILE,
                adapter_id="nex-ae:eos-voucher-candidate-create-write:v1",
                operation_ids=(EOS_VOUCHER_CANDIDATE_CREATE_OPERATION,),
                factory=_build_voucher_candidate_create_adapters,
            )
        )
    if include_temporal_read_wave:
        registrations.extend(
            (
                ProductOperationAdapterRegistration(
                    capability_id=M1_PROJECT_LIST_CAPABILITY_ID,
                    operation_semantics="READ",
                    backend_profile=MYBEE_M1_BACKEND_PROFILE,
                    adapter_id="nex-ae:eos-temporal-project-list-read:v2",
                    operation_ids=(M1_PROJECT_LIST_CAPABILITY_ID,),
                    factory=_build_temporal_project_list_adapters,
                ),
                ProductOperationAdapterRegistration(
                    capability_id=M1_PROJECT_GET_CAPABILITY_ID,
                    operation_semantics="READ",
                    backend_profile=MYBEE_M1_BACKEND_PROFILE,
                    adapter_id="nex-ae:eos-temporal-project-get-read:v2",
                    operation_ids=(M1_PROJECT_GET_CAPABILITY_ID,),
                    factory=_build_temporal_project_get_adapters,
                ),
                ProductOperationAdapterRegistration(
                    capability_id=M1_PROJECT_PNL_LIST_CAPABILITY_ID,
                    operation_semantics="READ",
                    backend_profile=MYBEE_M1_BACKEND_PROFILE,
                    adapter_id="nex-ae:eos-temporal-project-pnl-list-read:v1",
                    operation_ids=(M1_PROJECT_PNL_LIST_CAPABILITY_ID,),
                    factory=_build_temporal_project_pnl_list_adapters,
                ),
                ProductOperationAdapterRegistration(
                    capability_id=M1_PROJECT_PNL_GET_CAPABILITY_ID,
                    operation_semantics="READ",
                    backend_profile=MYBEE_M1_BACKEND_PROFILE,
                    adapter_id="nex-ae:eos-temporal-project-pnl-get-read:v2",
                    operation_ids=(M1_PROJECT_PNL_GET_CAPABILITY_ID,),
                    factory=_build_temporal_project_pnl_get_adapters,
                ),
            )
        )
    if include_organization_read_wave:
        registrations.extend(
            (
                ProductOperationAdapterRegistration(
                    capability_id=M1_PROPOSAL_LIST_CAPABILITY_ID,
                    operation_semantics="READ",
                    backend_profile=MYBEE_M1_BACKEND_PROFILE,
                    adapter_id="nex-ae:eos-organization-proposal-list-read:v1",
                    operation_ids=(M1_PROPOSAL_LIST_CAPABILITY_ID,),
                    factory=_build_organization_proposal_list_adapters,
                ),
                ProductOperationAdapterRegistration(
                    capability_id=M1_PROPOSAL_GET_CAPABILITY_ID,
                    operation_semantics="READ",
                    backend_profile=MYBEE_M1_BACKEND_PROFILE,
                    adapter_id="nex-ae:eos-organization-proposal-get-read:v1",
                    operation_ids=(M1_PROPOSAL_GET_CAPABILITY_ID,),
                    factory=_build_organization_proposal_get_adapters,
                ),
                ProductOperationAdapterRegistration(
                    capability_id=M1_VOUCHER_LIST_CAPABILITY_ID,
                    operation_semantics="READ",
                    backend_profile=MYBEE_M1_BACKEND_PROFILE,
                    adapter_id="nex-ae:eos-organization-voucher-list-read:v1",
                    operation_ids=(M1_VOUCHER_LIST_CAPABILITY_ID,),
                    factory=_build_organization_voucher_list_adapters,
                ),
                ProductOperationAdapterRegistration(
                    capability_id=M1_VOUCHER_GET_CAPABILITY_ID,
                    operation_semantics="READ",
                    backend_profile=MYBEE_M1_BACKEND_PROFILE,
                    adapter_id="nex-ae:eos-organization-voucher-get-read:v1",
                    operation_ids=(M1_VOUCHER_GET_CAPABILITY_ID,),
                    factory=_build_organization_voucher_get_adapters,
                ),
            )
        )
    return ProductOperationAdapterRegistry(registrations)


def _build_allocation_adapters(
    _context: ProductOperationAdapterContext,
) -> ProductOperationAdapterSet:
    # The allocation capability is executed by InstalledAccountingAllocationRuntime.
    # Registration here proves exact operation ownership without duplicating its ports.
    return ProductOperationAdapterSet()


def _build_project_pnl_adapters(
    context: ProductOperationAdapterContext,
) -> ProductOperationAdapterSet:
    base_url = str(context.environ.get("NEX_EOS_BASE_URL") or "").strip()
    if not base_url:
        raise ProductSkillCatalogError(
            "PRODUCT_OPERATION_CONFIGURATION_REQUIRED",
            "NEX_EOS_BASE_URL is required for Project P&L reconciliation.",
        )
    return ProductOperationAdapterSet(
        tool_handlers={
            EOS_PROJECT_PNL_RECONCILE_OPERATION: HttpEosProjectPnlReconcileAdapter(
                base_url=base_url,
                service_token=(
                    str(
                        context.environ.get("NEX_AE_TO_EOS_SERVICE_TOKEN") or ""
                    ).strip()
                    or None
                ),
            )
        }
    )


def _read_wave_configuration(
    context: ProductOperationAdapterContext,
) -> tuple[str, str | None]:
    base_url = str(context.environ.get("NEX_EOS_BASE_URL") or "").strip()
    if not base_url:
        raise ProductSkillCatalogError(
            "PRODUCT_OPERATION_CONFIGURATION_REQUIRED",
            "NEX_EOS_BASE_URL is required for canonical EOS READ operations.",
        )
    token = (
        str(context.environ.get("NEX_AE_TO_EOS_SERVICE_TOKEN") or "").strip() or None
    )
    return base_url, token


def _build_project_pnl_get_adapters(
    context: ProductOperationAdapterContext,
) -> ProductOperationAdapterSet:
    base_url, token = _read_wave_configuration(context)
    return ProductOperationAdapterSet(
        tool_handlers={
            M1_PROJECT_PNL_GET_CAPABILITY_ID: HttpEosProjectPnlGetAdapter(
                base_url=base_url, service_token=token
            )
        }
    )


def _build_temporal_project_list_adapters(
    context: ProductOperationAdapterContext,
) -> ProductOperationAdapterSet:
    base_url, token = _read_wave_configuration(context)
    return ProductOperationAdapterSet(
        tool_handlers={
            M1_PROJECT_LIST_CAPABILITY_ID: HttpEosTemporalProjectListAdapter(
                base_url=base_url, service_token=token
            )
        }
    )


def _build_temporal_project_get_adapters(
    context: ProductOperationAdapterContext,
) -> ProductOperationAdapterSet:
    base_url, token = _read_wave_configuration(context)
    return ProductOperationAdapterSet(
        tool_handlers={
            M1_PROJECT_GET_CAPABILITY_ID: HttpEosTemporalProjectGetAdapter(
                base_url=base_url, service_token=token
            )
        }
    )


def _build_temporal_project_pnl_list_adapters(
    context: ProductOperationAdapterContext,
) -> ProductOperationAdapterSet:
    base_url, token = _read_wave_configuration(context)
    return ProductOperationAdapterSet(
        tool_handlers={
            M1_PROJECT_PNL_LIST_CAPABILITY_ID: HttpEosTemporalProjectPnlListAdapter(
                base_url=base_url, service_token=token
            )
        }
    )


def _build_temporal_project_pnl_get_adapters(
    context: ProductOperationAdapterContext,
) -> ProductOperationAdapterSet:
    base_url, token = _read_wave_configuration(context)
    return ProductOperationAdapterSet(
        tool_handlers={
            M1_PROJECT_PNL_GET_CAPABILITY_ID: HttpEosTemporalProjectPnlGetAdapter(
                base_url=base_url, service_token=token
            )
        }
    )


def _organization_resource_adapter(
    context: ProductOperationAdapterContext,
    *,
    operation_id: str,
    path: str,
    schema_version: str,
    output_field: str,
    identity_field: str | None = None,
) -> ProductOperationAdapterSet:
    base_url, token = _read_wave_configuration(context)
    return ProductOperationAdapterSet(
        tool_handlers={
            operation_id: HttpEosOrganizationResourceReadAdapter(
                base_url=base_url,
                service_token=token,
                operation_id=operation_id,
                path=path,
                schema_version=schema_version,
                output_field=output_field,
                identity_field=identity_field,
            )
        }
    )


def _build_organization_proposal_list_adapters(
    context: ProductOperationAdapterContext,
) -> ProductOperationAdapterSet:
    return _organization_resource_adapter(
        context,
        operation_id=M1_PROPOSAL_LIST_CAPABILITY_ID,
        path="/internal/v2/business-proposals:temporal-list",
        schema_version="eos.organization-proposal-list.v1",
        output_field="proposal_list_result_json",
    )


def _build_organization_proposal_get_adapters(
    context: ProductOperationAdapterContext,
) -> ProductOperationAdapterSet:
    return _organization_resource_adapter(
        context,
        operation_id=M1_PROPOSAL_GET_CAPABILITY_ID,
        path="/internal/v2/business-proposals:temporal-get",
        schema_version="eos.organization-proposal-get.v1",
        output_field="proposal_get_result_json",
        identity_field="proposal_no",
    )


def _build_organization_voucher_list_adapters(
    context: ProductOperationAdapterContext,
) -> ProductOperationAdapterSet:
    return _organization_resource_adapter(
        context,
        operation_id=M1_VOUCHER_LIST_CAPABILITY_ID,
        path="/internal/v2/vouchers:temporal-list",
        schema_version="eos.organization-voucher-list.v1",
        output_field="voucher_list_result_json",
    )


def _build_organization_voucher_get_adapters(
    context: ProductOperationAdapterContext,
) -> ProductOperationAdapterSet:
    return _organization_resource_adapter(
        context,
        operation_id=M1_VOUCHER_GET_CAPABILITY_ID,
        path="/internal/v2/vouchers:temporal-get",
        schema_version="eos.organization-voucher-get.v1",
        output_field="voucher_get_result_json",
        identity_field="voucher_no",
    )


def _build_project_business_readiness_adapters(
    context: ProductOperationAdapterContext,
) -> ProductOperationAdapterSet:
    base_url, token = _read_wave_configuration(context)
    return ProductOperationAdapterSet(
        tool_handlers={
            M1_PROJECT_BUSINESS_READINESS_CAPABILITY_ID: (
                HttpEosProjectBusinessReadinessAdapter(
                    base_url=base_url, service_token=token
                )
            )
        }
    )


def _build_project_work_assignment_list_adapters(
    context: ProductOperationAdapterContext,
) -> ProductOperationAdapterSet:
    base_url, token = _read_wave_configuration(context)
    return ProductOperationAdapterSet(
        tool_handlers={
            M1_PROJECT_WORK_ASSIGNMENT_LIST_CAPABILITY_ID: (
                HttpEosProjectWorkAssignmentListAdapter(
                    base_url=base_url, service_token=token
                )
            )
        }
    )


def _build_cost_allocation_verify_adapters(
    context: ProductOperationAdapterContext,
) -> ProductOperationAdapterSet:
    base_url, token = _read_wave_configuration(context)
    return ProductOperationAdapterSet(
        tool_handlers={
            M1_COST_ALLOCATION_VERIFY_CAPABILITY_ID: (
                HttpEosCostAllocationVerifyAdapter(
                    base_url=base_url, service_token=token
                )
            )
        }
    )


def _build_fx_rate_history_adapters(
    context: ProductOperationAdapterContext,
) -> ProductOperationAdapterSet:
    base_url, token = _read_wave_configuration(context)
    return ProductOperationAdapterSet(
        tool_handlers={
            M1_FX_RATE_HISTORY_CAPABILITY_ID: HttpEosFxRateHistoryAdapter(
                base_url=base_url, service_token=token
            )
        }
    )


def _build_fx_rate_resolve_adapters(
    context: ProductOperationAdapterContext,
) -> ProductOperationAdapterSet:
    base_url, token = _read_wave_configuration(context)
    return ProductOperationAdapterSet(
        tool_handlers={
            M1_FX_RATE_RESOLVE_CAPABILITY_ID: HttpEosFxRateResolveAdapter(
                base_url=base_url, service_token=token
            )
        }
    )


def _build_voucher_candidate_create_adapters(
    context: ProductOperationAdapterContext,
) -> ProductOperationAdapterSet:
    base_url, token = _read_wave_configuration(context)
    return ProductOperationAdapterSet(
        tool_handlers={
            M1_VOUCHER_CANDIDATE_CREATE_CAPABILITY_ID: (
                HttpEosVoucherCandidateCreateAdapter(
                    base_url=base_url, service_token=token
                )
            )
        }
    )


def build_mybee_m1_verified_skill_catalog(
    environ: Mapping[str, str],
) -> VerifiedProductSkillCatalog:
    release = load_mybee_m1_signed_release(environ)
    capabilities = load_product_capability_registry(environ)
    return VerifiedProductSkillCatalog(
        release=release,
        capability_registry=capabilities,
        operation_registry=build_mybee_m1_operation_adapter_registry(
            include_allocation=_release_has_allocation(release),
            include_project_pnl=_release_has_project_pnl(release),
            include_read_wave=_release_has_read_wave(release),
            include_remaining_read_wave=_release_has_remaining_read_wave(release),
            include_voucher_candidate_create=(
                _release_has_voucher_candidate_create(release)
            ),
            include_temporal_read_wave=_release_has_temporal_read_wave(release),
            include_organization_read_wave=(
                _release_has_organization_read_wave(release)
            ),
        ),
    )


def build_mybee_m1_runtime_admission(
    environ: Mapping[str, str],
) -> dict[str, object]:
    capabilities = load_product_capability_registry(environ)
    release = load_mybee_m1_signed_release(environ)
    operations = build_mybee_m1_operation_adapter_registry(
        include_allocation=_release_has_allocation(release),
        include_project_pnl=_release_has_project_pnl(release),
        include_read_wave=_release_has_read_wave(release),
        include_remaining_read_wave=_release_has_remaining_read_wave(release),
        include_voucher_candidate_create=_release_has_voucher_candidate_create(release),
        include_temporal_read_wave=_release_has_temporal_read_wave(release),
        include_organization_read_wave=_release_has_organization_read_wave(release),
    )
    catalog = VerifiedProductSkillCatalog(
        release=release,
        capability_registry=capabilities,
        operation_registry=operations,
    )
    admission: dict[str, object] = {
        "schema_version": "ae.mybee_m1_runtime_admission.v1",
        "release_id": release.release_id,
        "release_hash": release.content_hash,
        "package_ref": release.package_ref,
        "package_hash": release.package_hash,
        "signing_key_id": release.signing_key_id,
        "capability_registry_id": capabilities.registry_id,
        "capability_registry_version": capabilities.registry_version,
        "capability_registry_hash": capabilities.registry_hash,
        "operation_registry": operations.to_projection(),
        "operation_registry_hash": operations.registry_hash,
        "skill_catalog": catalog.to_projection(),
        "skill_catalog_hash": catalog.catalog_hash,
        "backend_profiles": [MYBEE_M1_BACKEND_PROFILE],
        "runtime_selectable_capabilities": [
            item.capability.capability_id for item in catalog.selections
        ],
        "remote_provider_required": False,
        "database_migration_required": False,
    }
    admission["content_hash"] = semantic_sha256_hash_ref(admission)
    return admission


def load_mybee_m1_signed_release(environ: Mapping[str, str]):
    lock = Path(
        str(environ.get("NEX_AE_M1_SIGNED_SKILL_LOCK") or DEFAULT_M1_RELEASE_LOCK)
    )
    repository_root = Path(str(environ.get("NEX_AE_M1_REPOSITORY_ROOT") or ROOT))
    return load_m1_signed_skill_release(lock, repository_root=repository_root)


def _release_has_allocation(release: object) -> bool:
    return any(
        skill.capability_id == M1_ALLOCATION_CAPABILITY_ID
        for skill in getattr(release, "skills", ())
    )


def _release_has_project_pnl(release: object) -> bool:
    return any(
        skill.capability_id == M1_PROJECT_PNL_CAPABILITY_ID
        for skill in getattr(release, "skills", ())
    )


def _release_has_read_wave(release: object) -> bool:
    capabilities = {skill.capability_id for skill in getattr(release, "skills", ())}
    return {
        M1_PROJECT_PNL_GET_CAPABILITY_ID,
        M1_PROJECT_BUSINESS_READINESS_CAPABILITY_ID,
        M1_PROJECT_WORK_ASSIGNMENT_LIST_CAPABILITY_ID,
    } <= capabilities


def _release_has_remaining_read_wave(release: object) -> bool:
    capabilities = {skill.capability_id for skill in getattr(release, "skills", ())}
    return {
        M1_COST_ALLOCATION_VERIFY_CAPABILITY_ID,
        M1_FX_RATE_HISTORY_CAPABILITY_ID,
        M1_FX_RATE_RESOLVE_CAPABILITY_ID,
    } <= capabilities


def _release_has_voucher_candidate_create(release: object) -> bool:
    return any(
        skill.capability_id == M1_VOUCHER_CANDIDATE_CREATE_CAPABILITY_ID
        for skill in getattr(release, "skills", ())
    )


def _release_has_temporal_read_wave(release: object) -> bool:
    identities = {
        (skill.capability_id, skill.skill_id, skill.skill_version)
        for skill in getattr(release, "skills", ())
    }
    legacy = {
        (M1_PROJECT_LIST_CAPABILITY_ID, "PROJECT.PROJECT.LIST", "2.0.0"),
        (M1_PROJECT_GET_CAPABILITY_ID, "PROJECT.PROJECT.GET", "2.0.0"),
        (M1_PROJECT_PNL_LIST_CAPABILITY_ID, "FINANCE.PROJECT_PNL.LIST", "1.0.0"),
        (M1_PROJECT_PNL_GET_CAPABILITY_ID, "FINANCE.PROJECT_PNL.GET", "2.0.0"),
    }
    organization = {
        (M1_PROJECT_LIST_CAPABILITY_ID, "PROJECT.PROJECT.LIST", "3.0.0"),
        (M1_PROJECT_GET_CAPABILITY_ID, "PROJECT.PROJECT.GET", "3.0.0"),
        (M1_PROJECT_PNL_LIST_CAPABILITY_ID, "FINANCE.PROJECT_PNL.LIST", "2.0.0"),
        (M1_PROJECT_PNL_GET_CAPABILITY_ID, "FINANCE.PROJECT_PNL.GET", "3.0.0"),
    }
    return legacy <= identities or organization <= identities


def _release_has_organization_read_wave(release: object) -> bool:
    identities = {
        (skill.capability_id, skill.skill_id, skill.skill_version)
        for skill in getattr(release, "skills", ())
    }
    return {
        (M1_PROPOSAL_LIST_CAPABILITY_ID, "BUSINESS.PROPOSAL.LIST", "2.0.0"),
        (M1_PROPOSAL_GET_CAPABILITY_ID, "BUSINESS.PROPOSAL.GET", "2.0.0"),
        (M1_VOUCHER_LIST_CAPABILITY_ID, "FINANCE.VOUCHER.LIST", "1.0.0"),
        (M1_VOUCHER_GET_CAPABILITY_ID, "FINANCE.VOUCHER.GET", "1.0.0"),
    } <= identities


def _build_d12_adapters(
    context: ProductOperationAdapterContext,
) -> ProductOperationAdapterSet:
    base_url = str(context.environ.get("NEX_EOS_BASE_URL") or "").strip()
    if not base_url:
        raise ProductSkillCatalogError(
            "PRODUCT_OPERATION_CONFIGURATION_REQUIRED",
            "NEX_EOS_BASE_URL is required for D12 Project WorkCode READ.",
        )
    handler = HttpEosProjectWorkCodeReadAdapter(
        base_url=base_url,
        service_token=(
            str(context.environ.get("NEX_AE_TO_EOS_SERVICE_TOKEN") or "").strip()
            or None
        ),
    )
    return ProductOperationAdapterSet(
        tool_handlers={EOS_PROJECT_WORK_CODE_GET_OPERATION: handler}
    )


def _build_d04_adapters(
    context: ProductOperationAdapterContext,
) -> ProductOperationAdapterSet:
    if (
        context.public_api is None
        or context.result_type is None
        or context.result_classification is None
    ):
        raise ProductSkillCatalogError(
            "PRODUCT_OPERATION_CONTEXT_REQUIRED",
            "D04 Journal adapters require the admitted NSL public API and result contract.",
        )
    return ProductOperationAdapterSet(
        write_port=build_default_eos_journal_execution_port(
            public_api=context.public_api,
            result_type=context.result_type,
            result_classification=context.result_classification,
            environ=context.environ,
        ),
        verification_port=build_default_eos_journal_verification_adapter(
            public_api=context.public_api,
            environ=context.environ,
        ),
        reconciliation_port=build_default_eos_journal_reconciliation_adapter(
            public_api=context.public_api,
            result_type=context.result_type,
            result_classification=context.result_classification,
            environ=context.environ,
        ),
    )
