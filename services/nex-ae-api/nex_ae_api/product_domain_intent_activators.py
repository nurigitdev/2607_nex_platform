from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

from nex_ae_api.accounting_allocation_authority import (
    ACCOUNTING_ALLOCATION_OPERATION,
)
from nex_ae_api.accounting_allocation_intent_activation import (
    ACCOUNTING_ALLOCATION_INTENT_PROFILE_VERSION,
    AccountingAllocationIntentActivator,
)
from nex_ae_api.domain_intent_activators import (
    DomainIntentActivatorRegistration,
    DomainIntentActivatorRegistry,
)
from nex_ae_api.electronic_approval_facade import (
    EosElectronicApprovalClient,
    build_default_eos_electronic_approval_client,
)
from nex_ae_api.electronic_approval_intent_activation import (
    ELECTRONIC_APPROVAL_DRAFT_OPERATION,
    ELECTRONIC_APPROVAL_INTENT_PROFILE_VERSION,
    ElectronicApprovalIntentActivator,
)
from nex_ae_api.product_capabilities import ProductCapabilityRegistry
from nex_ae_api.product_capability_retirements import (
    ProductCapabilityRetirementProjection,
)
from nex_ae_api.project_application_facade import (
    EosProjectApplicationClient,
    OaProjectApplicationDirectoryClient,
)
from nex_ae_api.project_application_intent_activation import (
    PROJECT_APPLICATION_DRAFT_OPERATION,
    PROJECT_APPLICATION_INTENT_PROFILE_VERSION,
    ProjectApplicationIntentActivator,
    build_http_project_application_intent_activator,
)
from nex_ae_api.project_delegation_planning import (
    M1_PROJECT_DELEGATION_CAPABILITY_ID,
    M1_PROJECT_DELEGATION_PROFILE_VERSION,
    build_http_project_delegation_activator,
)
from nex_ae_api.project_pnl_intent_activation import (
    PROJECT_PNL_INTENT_PROFILE_VERSION,
    PROJECT_PNL_RECONCILE_OPERATION,
    build_http_project_pnl_intent_activator,
)
from nex_ae_api.temporal_project_intent_activation import (
    TEMPORAL_INTENT_PROFILE_VERSION,
    TEMPORAL_OPERATIONS,
    build_http_temporal_project_intent_activators,
)


def build_active_product_domain_intent_activator_registry(
    environ: Mapping[str, str],
    *,
    product_capability_registry: ProductCapabilityRegistry,
    retirement_projection: ProductCapabilityRetirementProjection,
    session_factory: Any,
    electronic_approval_client: EosElectronicApprovalClient | None = None,
    project_application_client: EosProjectApplicationClient | None = None,
    project_application_directory_client: (
        OaProjectApplicationDirectoryClient | None
    ) = None,
) -> DomainIntentActivatorRegistry:
    """Build only selectable product activators for the installed runtime."""

    if (project_application_client is None) != (
        project_application_directory_client is None
    ):
        raise ValueError(
            "Project application intent activation requires both EOS and OA clients."
        )

    registrations: list[DomainIntentActivatorRegistration] = []
    electronic_approval_activator = ElectronicApprovalIntentActivator(
        electronic_approval_client
        or build_default_eos_electronic_approval_client(environ)
    )
    registrations.append(
        DomainIntentActivatorRegistration(
            capability_id=ELECTRONIC_APPROVAL_DRAFT_OPERATION,
            version=ELECTRONIC_APPROVAL_INTENT_PROFILE_VERSION,
            source_identity=electronic_approval_activator.profile.source_identity,
            activator=electronic_approval_activator,
        )
    )
    project_application_activator = (
        ProjectApplicationIntentActivator(
            project_application_client,
            project_application_directory_client,
        )
        if project_application_client is not None
        and project_application_directory_client is not None
        else build_http_project_application_intent_activator(environ)
    )
    registrations.append(
        DomainIntentActivatorRegistration(
            capability_id=PROJECT_APPLICATION_DRAFT_OPERATION,
            version=PROJECT_APPLICATION_INTENT_PROFILE_VERSION,
            source_identity=project_application_activator.profile.source_identity,
            activator=project_application_activator,
        )
    )
    if not retirement_projection.is_new_selection_denied(
        M1_PROJECT_DELEGATION_CAPABILITY_ID
    ):
        activator = build_http_project_delegation_activator(
            environ,
            session_factory=session_factory,
        )
        if activator is not None:
            capability = product_capability_registry.resolve(
                M1_PROJECT_DELEGATION_CAPABILITY_ID,
                required=True,
            )
            assert capability is not None
            registrations.append(
                DomainIntentActivatorRegistration(
                    capability_id=M1_PROJECT_DELEGATION_CAPABILITY_ID,
                    version=M1_PROJECT_DELEGATION_PROFILE_VERSION,
                    source_identity=(
                        activator.profile.source_identity
                        + ":"
                        + capability.source_identity
                    ),
                    activator=activator,
                )
            )
    allocation_capability = None
    if not retirement_projection.is_new_selection_denied(
        ACCOUNTING_ALLOCATION_OPERATION
    ):
        allocation_capability = product_capability_registry.resolve(
            ACCOUNTING_ALLOCATION_OPERATION,
            required=False,
        )
    if allocation_capability is not None:
        allocation_activator = AccountingAllocationIntentActivator()
        registrations.append(
            DomainIntentActivatorRegistration(
                capability_id=ACCOUNTING_ALLOCATION_OPERATION,
                version=ACCOUNTING_ALLOCATION_INTENT_PROFILE_VERSION,
                source_identity=(
                    "nex-ae:accounting-allocation-domain-intent:v1:"
                    + semantic_sha256_hash_ref(
                        {
                            "activator": (allocation_activator.profile.source_identity),
                            "capability": allocation_capability.source_identity,
                        }
                    )
                ),
                activator=allocation_activator,
            )
        )
    project_pnl_capability = None
    if not retirement_projection.is_new_selection_denied(
        PROJECT_PNL_RECONCILE_OPERATION
    ):
        project_pnl_capability = product_capability_registry.resolve(
            PROJECT_PNL_RECONCILE_OPERATION,
            required=False,
        )
    if project_pnl_capability is not None:
        project_pnl_activator = build_http_project_pnl_intent_activator(environ)
        if project_pnl_activator is None:
            raise ValueError(
                "Active Project P&L capability requires EOS/OA activation configuration."
            )
        registrations.append(
            DomainIntentActivatorRegistration(
                capability_id=PROJECT_PNL_RECONCILE_OPERATION,
                version=PROJECT_PNL_INTENT_PROFILE_VERSION,
                source_identity=(
                    project_pnl_activator.profile.source_identity
                    + ":"
                    + project_pnl_capability.source_identity
                ),
                activator=project_pnl_activator,
            )
        )
    temporal_activators = build_http_temporal_project_intent_activators(environ)
    for capability_id in sorted(TEMPORAL_OPERATIONS):
        if retirement_projection.is_new_selection_denied(capability_id):
            continue
        capability = product_capability_registry.resolve(
            capability_id, required=False
        )
        if capability is None:
            continue
        activator = temporal_activators.get(capability_id)
        if activator is None:
            raise ValueError(
                "Active temporal Project capability requires EOS activation configuration."
            )
        registrations.append(
            DomainIntentActivatorRegistration(
                capability_id=capability_id,
                version=TEMPORAL_INTENT_PROFILE_VERSION,
                source_identity=(
                    activator.profile.source_identity
                    + ":"
                    + capability.source_identity
                ),
                activator=activator,
            )
        )
    return DomainIntentActivatorRegistry.from_registrations(registrations)


__all__ = ["build_active_product_domain_intent_activator_registry"]
