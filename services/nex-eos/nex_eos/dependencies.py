from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from nex_runtime import build_service_token_admission_runtime
from nex_runtime.service_token_admission import ServiceTokenAdmissionRuntime

from .account_catalog import (
    EosAccountCatalogService,
    SqlAlchemyEosAccountCatalogRepository,
)
from .accounting_account_corrections import EosAccountingAccountCorrectionService
from .accounting_approval import (
    EosAccountingApprovalService,
    SqlAlchemyAccountingReviewContextRepository,
)
from .accounting_display import EosAccountingDisplayService
from .accounting_periods import (
    EosAccountingPeriodService,
    SqlAlchemyEosAccountingPeriodRepository,
)
from .accounting_posting_admission import EosAccountingPostingAdmissionService
from .accounts import SqlAlchemyEosAccountRepository
from .allocation_plans import (
    EosAllocationPlanService,
    SqlAlchemyEosAllocationPlanRepository,
)
from .allocation_reconciliation import EosAllocationReconciliationService
from .approval_instances import SqlAlchemyEosApprovalInstanceRepository
from .approval_line_authority import EosApprovalLineAuthorityService
from .approval_line_wc import EosApprovalLineWcRouter
from .approval_lines import SqlAlchemyEosApprovalLineRevisionRepository
from .approval_policies import SqlAlchemyEosApprovalPolicyRepository
from .approval_transitions import (
    EosBusinessApprovalTransitionService,
    SqlAlchemyEosApprovalTransitionRepository,
)
from .approved_document_consumption import EosApprovedDocumentConsumptionAdapter
from .approved_documents import (
    EosApprovedDocumentService,
    SqlAlchemyEosApprovedDocumentRepository,
)
from .approver_resolution import EosApproverResolutionService
from .attachment_resolution import HttpAeVoucherAttachmentResolver
from .attachments import SqlAlchemyEosAttachmentRepository
from .authorization import EosVoucherAuthorizationClient, HttpOaAuthorizationSource
from .budget_books import (
    EosBudgetBookService,
    SqlAlchemyEosBudgetBookRepository,
)
from .budget_commitments import EosBudgetCommitmentService
from .budget_execution import EosBudgetExecutionService
from .budget_request_approvals import EosBudgetRequestApprovalService
from .budget_requests import (
    EosBudgetRequestService,
    SqlAlchemyEosBudgetRequestRepository,
)
from .budgets import EosBudgetService, SqlAlchemyEosBudgetRepository
from .business_formal_wc import (
    DEFAULT_WC_BASE_URL,
    EosBusinessFormalWcAdapter,
    HttpWcApprovalWorkItemClient,
)
from .business_numbers import EosBusinessNumberService
from .business_proposal_approval import (
    EosBusinessProposalApprovalService,
    EosOrganizationApprovalAuthoritySource,
    HttpOaApprovalCandidateAuthoritySource,
)
from .business_proposal_lifecycle import EosBusinessProposalLifecycleService
from .business_proposals import (
    EosBusinessProposalSignoffObserver,
    SqlAlchemyEosBusinessProposalRepository,
)
from .business_queries import SqlAlchemyEosBusinessOperationQuery
from .business_transactions import (
    EosBusinessTransactionCoordinator,
    SqlAlchemyEosBusinessTransactionCoordinator,
)
from .business_voucher_drafts import EosBusinessVoucherDraftService
from .candidate_review import SqlAlchemyEosCandidateReviewRepository
from .candidate_validation import EosCandidateValidationService
from .coa_operations import (
    EosCoaOperationsService,
    PinnedCoaPublicationAdmission,
    SqlAlchemyEosCoaOperationsRepository,
)
from .coa_release_admin import (
    EosCoaReleaseAdminService,
    SqlAlchemyEosCoaReleaseAdminRepository,
)
from .config import EosSettings
from .cost_allocations import EosCostAllocationService
from .cost_source_pools import (
    EosCostSourcePoolService,
    SqlAlchemyEosCostSourceFactsSource,
    SqlAlchemyEosCostSourcePoolRepository,
)
from .document_signoff import (
    EosDocumentSignoffService,
    EosScopedApprovalDecisionRouter,
    SqlAlchemyDocumentSignoffContextRepository,
)
from .electronic_approval_catalog import (
    SqlAlchemyEosElectronicApprovalCatalogRepository,
)
from .electronic_approval_documents import (
    SqlAlchemyEosElectronicApprovalDocumentRepository,
)
from .electronic_approval_workflow import EosElectronicApprovalWorkflowService
from .employee_directory import SqlAlchemyEosEmployeeDirectoryRepository
from .fx_rates import EosFxRateService, SqlAlchemyEosFxRateRepository
from .health import build_configuration_readiness_check
from .hr_approval_effects import (
    EosHrApprovalEffectObserver,
    EosHrApprovalEffectSource,
    EosHrEffectSource,
)
from .hr_leave_cancellation import EosHrLeaveCancellationService
from .hr_leave_cancellation_basis import (
    EosHrCancellationBasisResolver,
    build_hr_leave_basis_resolver,
)
from .hr_leave_cancellation_entry import (
    EosHrCancellationEntry,
    HttpHrCancellationInspectionClient,
)
from .hr_workforce_authority import EosHrWorkforceAuthorityService
from .journal_operations import EosJournalOperationService
from .journal_posting import EosJournalPostingService
from .journal_verification import EosJournalQueryService
from .journals import SqlAlchemyEosJournalRepository
from .legal_entities import (
    EosLegalEntityService,
    SqlAlchemyEosLegalEntityRepository,
)
from .material_commitments import (
    EosMaterialCommitmentService,
    SqlAlchemyEosMaterialCommitmentRepository,
)
from .material_consumptions import (
    EosMaterialConsumptionService,
    SqlAlchemyEosMaterialConsumptionRepository,
)
from .organization import SqlAlchemyEosOrganizationRepository
from .organization_historical_authorization import (
    EosOrganizationObservationAuthorizationService,
)
from .organization_history import SqlAlchemyEosOrganizationHistoryRepository
from .organization_history_admission import EosOrganizationHistoryAdmissionService
from .organization_member_identity import HttpOaOrganizationMemberIdentitySource
from .organization_project_owner import EosOrganizationProjectOwnerService
from .organization_project_pnl import EosOrganizationProjectPnlService
from .organization_proposal_owner import (
    EosOrganizationProposalOwnerService,
    SqlAlchemyEosOrganizationProposalQueryRepository,
)
from .organization_resource_cursor import EosOrganizationResourceCursorCodec
from .organization_scope import EosOrganizationScopeService
from .organization_voucher_owner import (
    EosOrganizationVoucherOwnerService,
    SqlAlchemyEosOrganizationVoucherQueryRepository,
)
from .payroll_labor_bridge import (
    EosPayrollLaborBridgeService,
    SqlAlchemyEosPayrollLaborBridgeRepository,
)
from .payroll_project_allocations import (
    EosPayrollProjectAllocationService,
    SqlAlchemyEosPayrollProjectAllocationRepository,
)
from .persistence import EosDatabaseRuntime, build_eos_database_runtime
from .pnl_privacy import (
    EosProjectPnlPrivacyGuard,
    SqlAlchemyEosPnlPrivacyRepository,
)
from .project_application_approvals import EosProjectApplicationApprovalService
from .project_applications import (
    EosProjectApplicationService,
    SqlAlchemyEosProjectApplicationRepository,
)
from .project_authorization import (
    EosProjectAuthorizationGate,
    HttpOaProjectAuthorizationDecisionSource,
    SqlAlchemyEosProjectAuthorizationContextSource,
)
from .project_budget_bindings import (
    EosProjectBudgetBindingService,
    SqlAlchemyEosProjectBudgetBindingRepository,
)
from .project_entitlement_reconciliation import (
    EosProjectEntitlementReconciliationService,
    HttpOaProjectEntitlementProjectionSource,
)
from .project_expense_query import (
    EosProjectExpenseQueryService,
    SqlAlchemyEosProjectExpenseQueryRepository,
)
from .project_initial_budget_detail_admission import (
    EosProjectInitialBudgetDetailAdmissionService,
)
from .project_initial_budget_finalizer import EosProjectInitialBudgetFinalizer
from .project_memberships import SqlAlchemyEosProjectMembershipRepository
from .project_operations import EosGovernedProjectService
from .project_pnl import SqlAlchemyEosProjectPnlRepository
from .project_pnl_projector import (
    EosProjectPnlProjector,
    build_eos_project_pnl_projector,
)
from .project_pnl_query import EosProjectPnlQueryService
from .project_pnl_reconcile import (
    EosProjectPnlReconcileService,
    SqlAlchemyEosProjectPnlReconcileSource,
)
from .project_pnl_refresh import (
    EosAllocationPnlRefreshSourceResolver,
    EosProjectPnlRefreshService,
)
from .project_pnl_temporal import (
    EosTemporalProjectPnlCursorCodec,
    EosTemporalProjectPnlService,
    SqlAlchemyEosTemporalProjectPnlRepository,
)
from .project_temporal_owner import (
    EosTemporalProjectOwnerService,
    HttpOaHistoricalProjectDecisionBatchSource,
)
from .project_temporal_query import (
    EosTemporalProjectCursorCodec,
    EosTemporalProjectQueryService,
    SqlAlchemyEosTemporalProjectQueryRepository,
)
from .project_work_assignments import EosProjectWorkAssignmentService
from .project_work_codes import EosProjectBusinessService
from .projects import SqlAlchemyEosProjectRepository
from .reporting_maps import (
    EosReportingMapService,
    SqlAlchemyEosReportingMapRepository,
)
from .scoped_approvals import (
    EosScopedApprovalService,
    SqlAlchemyEosScopedApprovalRepository,
)
from .spend_executions import (
    EosSpendExecutionService,
    SqlAlchemyEosSpendExecutionRepository,
)
from .tenant_business_foundation import EosTenantBusinessFoundationCoordinator
from .tenant_business_foundation_profile import (
    load_tenant_business_foundation_profile,
)
from .transaction_preparation_authority import (
    EosTransactionPreparationAuthorityService,
)
from .voucher_access import EosVoucherAccessService
from .voucher_candidate_commands import EosCreateVoucherCandidateService
from .voucher_candidate_revision_commands import EosReviseVoucherCandidateService
from .voucher_candidates import (
    EOS_VOUCHER_CANDIDATE_CREATE_SCOPE,
    SqlAlchemyEosVoucherCandidateRepository,
)
from .voucher_commands import EosCreateVoucherDraftService
from .voucher_verification import SqlAlchemyEosVoucherVerificationQuery
from .vouchers import SqlAlchemyEosVoucherRepository


@dataclass(frozen=True)
class EosDependencies:
    service_token_admission: ServiceTokenAdmissionRuntime
    readiness_checks: tuple[Callable[[], Mapping[str, Any]], ...]
    database_runtime: EosDatabaseRuntime | None
    business_transactions: EosBusinessTransactionCoordinator | None
    organization: SqlAlchemyEosOrganizationRepository | None
    employee_directory: SqlAlchemyEosEmployeeDirectoryRepository | None
    tenant_business_foundation: EosTenantBusinessFoundationCoordinator | None
    approver_resolution_service: EosApproverResolutionService | None
    projects: SqlAlchemyEosProjectRepository | None
    project_application_service: EosProjectApplicationService | None
    project_application_approval_service: EosProjectApplicationApprovalService | None
    project_initial_budget_detail_admission_service: (
        EosProjectInitialBudgetDetailAdmissionService | None
    )
    project_memberships: SqlAlchemyEosProjectMembershipRepository | None
    project_operations: EosGovernedProjectService | None
    project_temporal_query_service: EosTemporalProjectQueryService | None
    project_temporal_owner_service: EosTemporalProjectOwnerService | None
    organization_proposal_owner_service: EosOrganizationProposalOwnerService | None
    organization_voucher_owner_service: EosOrganizationVoucherOwnerService | None
    project_entitlement_reconciliation: (
        EosProjectEntitlementReconciliationService | None
    )
    project_business_service: EosProjectBusinessService | None
    project_work_assignment_service: EosProjectWorkAssignmentService | None
    legal_entities: SqlAlchemyEosLegalEntityRepository | None
    legal_entity_service: EosLegalEntityService | None
    accounts: SqlAlchemyEosAccountRepository | None
    account_catalog: SqlAlchemyEosAccountCatalogRepository | None
    account_catalog_service: EosAccountCatalogService | None
    coa_operations_service: EosCoaOperationsService | None
    reporting_map_service: EosReportingMapService | None
    coa_release_admin_service: EosCoaReleaseAdminService | None
    accounting_period_service: EosAccountingPeriodService | None
    accounting_approval_service: EosAccountingApprovalService | None
    accounting_display_service: EosAccountingDisplayService | None
    accounting_posting_admission_service: EosAccountingPostingAdmissionService | None
    journals: SqlAlchemyEosJournalRepository | None
    journal_query_service: EosJournalQueryService | None
    journal_posting_service: EosJournalPostingService | None
    journal_operation_service: EosJournalOperationService | None
    cost_source_pool_service: EosCostSourcePoolService | None
    allocation_plan_service: EosAllocationPlanService | None
    cost_allocation_service: EosCostAllocationService | None
    allocation_reconciliation_service: EosAllocationReconciliationService | None
    project_pnl_refresh_source_resolver: EosAllocationPnlRefreshSourceResolver | None
    project_pnl_refresh_service: EosProjectPnlRefreshService | None
    budget_service: EosBudgetService | None
    budget_book_service: EosBudgetBookService | None
    budget_commitment_service: EosBudgetCommitmentService | None
    budget_execution_service: EosBudgetExecutionService | None
    budget_request_service: EosBudgetRequestService | None
    budget_request_approval_service: EosBudgetRequestApprovalService | None
    project_budget_binding_service: EosProjectBudgetBindingService | None
    project_pnl_repository: SqlAlchemyEosProjectPnlRepository | None
    project_pnl_projector: EosProjectPnlProjector | None
    pnl_privacy_repository: SqlAlchemyEosPnlPrivacyRepository | None
    project_pnl_query_service: EosProjectPnlQueryService | None
    project_pnl_temporal_service: EosTemporalProjectPnlService | None
    organization_project_pnl_service: EosOrganizationProjectPnlService | None
    project_pnl_reconcile_service: EosProjectPnlReconcileService | None
    project_expense_query_service: EosProjectExpenseQueryService | None
    payroll_labor_bridge_service: EosPayrollLaborBridgeService | None
    payroll_project_allocation_service: EosPayrollProjectAllocationService | None
    material_commitment_service: EosMaterialCommitmentService | None
    material_consumption_service: EosMaterialConsumptionService | None
    document_signoff_service: EosDocumentSignoffService | None
    scoped_approval_decision_router: EosScopedApprovalDecisionRouter | None
    fx_rate_service: EosFxRateService | None
    approval_policies: SqlAlchemyEosApprovalPolicyRepository | None
    approval_instances: SqlAlchemyEosApprovalInstanceRepository | None
    approval_transition_service: EosBusinessApprovalTransitionService | None
    approved_document_service: EosApprovedDocumentService | None
    approved_documents: SqlAlchemyEosApprovedDocumentRepository | None
    scoped_approval_service: EosScopedApprovalService | None
    business_formal_wc_adapter: EosBusinessFormalWcAdapter | None
    business_numbers: EosBusinessNumberService | None
    business_proposals: SqlAlchemyEosBusinessProposalRepository | None
    business_proposal_approval: EosBusinessProposalApprovalService | None
    business_proposal_lifecycle: EosBusinessProposalLifecycleService | None
    spend_executions: SqlAlchemyEosSpendExecutionRepository | None
    spend_execution_service: EosSpendExecutionService | None
    electronic_approval_catalog: SqlAlchemyEosElectronicApprovalCatalogRepository | None
    electronic_approval_documents: (
        SqlAlchemyEosElectronicApprovalDocumentRepository | None
    )
    electronic_approval_workflow: EosElectronicApprovalWorkflowService | None
    vouchers: SqlAlchemyEosVoucherRepository | None
    attachments: SqlAlchemyEosAttachmentRepository | None
    voucher_command_service: EosCreateVoucherDraftService | None
    voucher_access_service: EosVoucherAccessService | None
    business_operation_query: SqlAlchemyEosBusinessOperationQuery | None
    voucher_verification_query: SqlAlchemyEosVoucherVerificationQuery | None
    voucher_candidates: SqlAlchemyEosVoucherCandidateRepository | None
    voucher_candidate_command_service: EosCreateVoucherCandidateService | None
    voucher_candidate_revision_service: EosReviseVoucherCandidateService | None
    accounting_account_correction_service: EosAccountingAccountCorrectionService | None
    candidate_validation_service: EosCandidateValidationService | None
    candidate_review_repository: SqlAlchemyEosCandidateReviewRepository | None
    business_voucher_draft_service: EosBusinessVoucherDraftService | None
    transaction_preparation_authority_service: (
        EosTransactionPreparationAuthorityService | None
    )
    hr_workforce_authority_service: EosHrWorkforceAuthorityService | None = None
    hr_approval_effect_source: EosHrEffectSource | None = None
    organization_history_admissions: EosOrganizationHistoryAdmissionService | None = None
    hr_leave_cancellation_basis: EosHrCancellationBasisResolver | None = None
    hr_leave_cancellation: EosHrLeaveCancellationService | None = None
    hr_cancellation_entry: EosHrCancellationEntry | None = None


def build_eos_dependencies(
    settings: EosSettings,
    *,
    environ: Mapping[str, str],
) -> EosDependencies:
    database_runtime = (
        build_eos_database_runtime(environ=environ)
        if environ.get(settings.database_env)
        else None
    )
    tenant_business_foundation = None
    if database_runtime is not None:
        repository_root = Path(
            environ.get("NEX_EOS_MYBEE_REPOSITORY_ROOT")
            or Path(__file__).resolve().parents[3]
        )
        tenant_business_foundation = EosTenantBusinessFoundationCoordinator(
            session_factory=database_runtime.session_factory,
            repository_root=repository_root,
            profile=load_tenant_business_foundation_profile(repository_root),
        )
    business_transactions = (
        SqlAlchemyEosBusinessTransactionCoordinator(
            database_runtime.session_factory,
        )
        if database_runtime is not None
        else None
    )
    organization = (
        SqlAlchemyEosOrganizationRepository(database_runtime.session_factory)
        if database_runtime is not None
        else None
    )
    approver_resolution_service = (
        EosApproverResolutionService(organization) if organization is not None else None
    )
    projects = (
        SqlAlchemyEosProjectRepository(database_runtime.session_factory)
        if database_runtime is not None
        else None
    )
    project_memberships = (
        SqlAlchemyEosProjectMembershipRepository(database_runtime.session_factory)
        if database_runtime is not None
        else None
    )
    accounts = (
        SqlAlchemyEosAccountRepository(database_runtime.session_factory)
        if database_runtime is not None
        else None
    )
    account_catalog = (
        SqlAlchemyEosAccountCatalogRepository(database_runtime.session_factory)
        if database_runtime is not None
        else None
    )
    legal_entities = (
        SqlAlchemyEosLegalEntityRepository(database_runtime.session_factory)
        if database_runtime is not None
        else None
    )
    business_numbers = (
        EosBusinessNumberService(database_runtime.session_factory)
        if database_runtime is not None
        else None
    )
    voucher_candidates = (
        SqlAlchemyEosVoucherCandidateRepository(
            database_runtime.session_factory,
            business_numbers=business_numbers,
            write_policy="SPEND_BOUND_NUMBERED",
        )
        if database_runtime is not None and business_numbers is not None
        else None
    )
    candidate_validation_service = (
        EosCandidateValidationService(
            candidates=voucher_candidates,
            legal_entities=legal_entities,
            periods=SqlAlchemyEosAccountingPeriodRepository(
                database_runtime.session_factory
            ),
            account_catalog=account_catalog,
            fx_rates=SqlAlchemyEosFxRateRepository(database_runtime.session_factory),
        )
        if database_runtime is not None
        and voucher_candidates is not None
        and legal_entities is not None
        and account_catalog is not None
        else None
    )
    budget_execution_service = (
        EosBudgetExecutionService(database_runtime.session_factory)
        if database_runtime is not None
        else None
    )
    candidate_review_repository = (
        SqlAlchemyEosCandidateReviewRepository(
            database_runtime.session_factory,
            budget_execution=budget_execution_service,
        )
        if database_runtime is not None
        else None
    )
    approval_policies = (
        SqlAlchemyEosApprovalPolicyRepository(database_runtime.session_factory)
        if database_runtime is not None
        else None
    )
    business_proposals = (
        SqlAlchemyEosBusinessProposalRepository(
            database_runtime.session_factory,
            business_numbers=business_numbers,
            write_policy="PROJECT_SCOPED_NUMBERED",
        )
        if database_runtime is not None
        else None
    )
    electronic_approval_catalog = (
        SqlAlchemyEosElectronicApprovalCatalogRepository(
            database_runtime.session_factory
        )
        if database_runtime is not None
        else None
    )
    electronic_approval_documents = (
        SqlAlchemyEosElectronicApprovalDocumentRepository(
            database_runtime.session_factory
        )
        if database_runtime is not None
        else None
    )
    approval_instances = (
        SqlAlchemyEosApprovalInstanceRepository(database_runtime.session_factory)
        if database_runtime is not None
        else None
    )
    approval_transitions = (
        SqlAlchemyEosApprovalTransitionRepository(database_runtime.session_factory)
        if database_runtime is not None
        else None
    )
    approval_transition_service = (
        EosBusinessApprovalTransitionService(
            approval_instances=approval_instances,
            transitions=approval_transitions,
        )
        if approval_instances is not None and approval_transitions is not None
        else None
    )
    wc_token = environ.get("NEX_EOS_TO_WC_SERVICE_TOKEN", "")
    business_formal_wc_adapter = (
        EosBusinessFormalWcAdapter(
            approval_instances=approval_instances,
            approver_resolution=approver_resolution_service,
            wc_client=HttpWcApprovalWorkItemClient(
                base_url=environ.get("NEX_WC_BASE_URL", DEFAULT_WC_BASE_URL),
                service_token=wc_token,
            ),
        )
        if (
            approval_instances is not None
            and approver_resolution_service is not None
            and wc_token
        )
        else None
    )
    vouchers = (
        SqlAlchemyEosVoucherRepository(database_runtime.session_factory)
        if database_runtime is not None
        else None
    )
    ae_token = environ.get("NEX_EOS_TO_AE_SERVICE_TOKEN", "")
    attachment_resolver = (
        HttpAeVoucherAttachmentResolver(
            base_url=environ.get("NEX_AE_API_BASE_URL", "http://127.0.0.1:8103"),
            service_token=ae_token,
            timeout_seconds=float(
                environ.get("NEX_EOS_AE_ATTACHMENT_TIMEOUT_SECONDS", "15")
            ),
        )
        if ae_token
        else None
    )
    attachments = (
        SqlAlchemyEosAttachmentRepository(
            database_runtime.session_factory,
            attachment_resolver,
        )
        if database_runtime is not None and attachment_resolver is not None
        else None
    )
    oa_token = environ.get("NEX_EOS_TO_OA_SERVICE_TOKEN", "")
    authorization_source = (
        HttpOaAuthorizationSource(
            base_url=environ.get("NEX_OA_BASE_URL", "http://127.0.0.1:8101"),
            service_token=oa_token,
        )
        if oa_token
        else None
    )
    oa_membership_authority = (
        HttpOaApprovalCandidateAuthoritySource(
            base_url=environ.get("NEX_OA_BASE_URL", "http://127.0.0.1:8101"),
            service_token=oa_token,
            timeout_seconds=float(
                environ.get("NEX_EOS_OA_CANDIDATE_TIMEOUT_SECONDS", "10")
            ),
        )
        if oa_token
        else None
    )
    approval_candidate_authority = (
        EosOrganizationApprovalAuthoritySource(
            organization,
            oa_membership_authority,
            effective_authorization_source=authorization_source,
        )
        if organization is not None
        and oa_membership_authority is not None
        and authorization_source is not None
        else None
    )
    business_proposal_line_revisions = (
        SqlAlchemyEosApprovalLineRevisionRepository(database_runtime.session_factory)
        if database_runtime is not None
        else None
    )
    business_proposal_line_authority = (
        EosApprovalLineAuthorityService(
            organization_candidates=approval_candidate_authority,
            role_candidates=oa_membership_authority,
            effective_authorization=authorization_source,
        )
        if approval_candidate_authority is not None
        and oa_membership_authority is not None
        and authorization_source is not None
        else None
    )
    business_proposal_approval = (
        EosBusinessProposalApprovalService(
            business_proposals,
            legal_entities,
            SqlAlchemyEosFxRateRepository(database_runtime.session_factory),
            approval_policies,
            approval_candidate_authority,
            requester_authority=approval_candidate_authority,
            line_authority=business_proposal_line_authority,
            line_revisions=business_proposal_line_revisions,
        )
        if database_runtime is not None
        and business_proposals is not None
        and legal_entities is not None
        and approval_policies is not None
        and oa_token
        else None
    )
    project_authorizer = (
        EosProjectAuthorizationGate(
            context_source=SqlAlchemyEosProjectAuthorizationContextSource(
                database_runtime.session_factory
            ),
            decision_source=HttpOaProjectAuthorizationDecisionSource(
                base_url=environ.get("NEX_OA_BASE_URL", "http://127.0.0.1:8101"),
                service_token=oa_token,
                timeout_seconds=float(
                    environ.get("NEX_EOS_OA_PROJECT_TIMEOUT_SECONDS", "10")
                ),
            ),
        )
        if database_runtime is not None and oa_token
        else None
    )
    temporal_cursor_codec = (
        EosTemporalProjectCursorCodec(
            hashlib.sha256(
                (
                    environ.get("NEX_EOS_PROJECT_TEMPORAL_CURSOR_SECRET") or oa_token
                ).encode("utf-8")
            ).digest()
        )
        if database_runtime is not None and oa_token
        else None
    )
    organization_scope_service = (
        EosOrganizationScopeService(
            observation_authorizer=EosOrganizationObservationAuthorizationService(
                authorization_source=authorization_source,
                organization=SqlAlchemyEosOrganizationRepository(
                    database_runtime.session_factory
                ),
                history=SqlAlchemyEosOrganizationHistoryRepository(
                    database_runtime.session_factory
                ),
            ),
            identity_source=HttpOaOrganizationMemberIdentitySource(
                base_url=environ.get(
                    "NEX_OA_BASE_URL", "http://127.0.0.1:8101"
                ),
                service_token=oa_token,
                timeout_seconds=float(
                    environ.get("NEX_EOS_OA_IDENTITY_TIMEOUT_SECONDS", "10")
                ),
            ),
        )
        if database_runtime is not None and authorization_source is not None
        else None
    )
    project_temporal_query_service = (
        EosTemporalProjectQueryService(
            repository=SqlAlchemyEosTemporalProjectQueryRepository(
                database_runtime.session_factory
            ),
            cursor_codec=temporal_cursor_codec,
        )
        if database_runtime is not None and temporal_cursor_codec is not None
        else None
    )
    organization_project_owner_service = (
        EosOrganizationProjectOwnerService(
            query_service=project_temporal_query_service,
            cursor_codec=temporal_cursor_codec,
            organization_scope=organization_scope_service,
            business_timezone=environ.get("NEX_EOS_BUSINESS_TIMEZONE", "Asia/Seoul"),
            fiscal_year_start_month=int(
                environ.get("NEX_EOS_FISCAL_YEAR_START_MONTH", "1")
            ),
        )
        if project_temporal_query_service is not None
        and temporal_cursor_codec is not None
        and database_runtime is not None
        and organization_scope_service is not None
        else None
    )
    organization_resource_cursor_codec = (
        EosOrganizationResourceCursorCodec(
            hashlib.sha256(
                (
                    environ.get("NEX_EOS_ORGANIZATION_RESOURCE_CURSOR_SECRET")
                    or environ.get("NEX_EOS_PROJECT_TEMPORAL_CURSOR_SECRET")
                    or oa_token
                ).encode("utf-8")
            ).digest()
        )
        if database_runtime is not None and oa_token
        else None
    )
    organization_proposal_owner_service = (
        EosOrganizationProposalOwnerService(
            repository=SqlAlchemyEosOrganizationProposalQueryRepository(
                database_runtime.session_factory
            ),
            organization_scope=organization_scope_service,
            cursor_codec=organization_resource_cursor_codec,
        )
        if database_runtime is not None
        and organization_scope_service is not None
        and organization_resource_cursor_codec is not None
        else None
    )
    organization_voucher_owner_service = (
        EosOrganizationVoucherOwnerService(
            repository=SqlAlchemyEosOrganizationVoucherQueryRepository(
                database_runtime.session_factory
            ),
            organization_scope=organization_scope_service,
            cursor_codec=organization_resource_cursor_codec,
        )
        if database_runtime is not None
        and organization_scope_service is not None
        and organization_resource_cursor_codec is not None
        else None
    )
    project_temporal_owner_service = (
        EosTemporalProjectOwnerService(
            query_service=project_temporal_query_service,
            cursor_codec=temporal_cursor_codec,
            decision_source=HttpOaHistoricalProjectDecisionBatchSource(
                base_url=environ.get("NEX_OA_BASE_URL", "http://127.0.0.1:8101"),
                service_token=oa_token,
                timeout_seconds=float(
                    environ.get("NEX_EOS_OA_PROJECT_TIMEOUT_SECONDS", "10")
                ),
            ),
            business_timezone=environ.get("NEX_EOS_BUSINESS_TIMEZONE", "Asia/Seoul"),
            fiscal_year_start_month=int(
                environ.get("NEX_EOS_FISCAL_YEAR_START_MONTH", "1")
            ),
            organization_owner=organization_project_owner_service,
        )
        if project_temporal_query_service is not None
        and temporal_cursor_codec is not None
        else None
    )
    spend_executions = (
        SqlAlchemyEosSpendExecutionRepository(
            database_runtime.session_factory,
            business_numbers=business_numbers,
            evidence_resolver=attachment_resolver,
        )
        if database_runtime is not None and business_numbers is not None
        else None
    )
    spend_execution_service = (
        EosSpendExecutionService(
            repository=spend_executions,
            project_authorizer=project_authorizer,
        )
        if spend_executions is not None and project_authorizer is not None
        else None
    )
    project_application_repository = (
        SqlAlchemyEosProjectApplicationRepository(database_runtime.session_factory)
        if database_runtime is not None
        else None
    )
    project_application_service = (
        EosProjectApplicationService(
            project_application_repository,
            authorization_source,
            projects,
        )
        if project_application_repository is not None
        and authorization_source is not None
        and projects is not None
        else None
    )
    project_application_approval_service = (
        EosProjectApplicationApprovalService(
            session_factory=database_runtime.session_factory,
            authorization_source=authorization_source,
            wc_client=HttpWcApprovalWorkItemClient(
                base_url=environ.get("NEX_WC_BASE_URL", DEFAULT_WC_BASE_URL),
                service_token=wc_token,
            ),
            approver_resolver=approver_resolution_service,
            project_agent_profile_policy_ref=environ[
                "NEX_EOS_PROJECT_AGENT_PROFILE_POLICY_REF"
            ],
        )
        if database_runtime is not None
        and authorization_source is not None
        and approver_resolution_service is not None
        and wc_token
        and environ.get("NEX_EOS_PROJECT_AGENT_PROFILE_POLICY_REF", "").strip()
        else None
    )
    project_initial_budget_detail_admission_service = (
        EosProjectInitialBudgetDetailAdmissionService(
            session_factory=database_runtime.session_factory,
            applications=project_application_repository,
            finalizer=EosProjectInitialBudgetFinalizer(
                session_factory=database_runtime.session_factory,
                coordinator=business_transactions,
            ),
            authorization_source=authorization_source,
        )
        if database_runtime is not None
        and business_transactions is not None
        and project_application_repository is not None
        and authorization_source is not None
        else None
    )
    approved_documents = (
        SqlAlchemyEosApprovedDocumentRepository(database_runtime.session_factory)
        if database_runtime is not None
        else None
    )
    approved_document_service = (
        EosApprovedDocumentService(
            approved_documents,
            authorization_source,
        )
        if approved_documents is not None and authorization_source is not None
        else None
    )
    scoped_approval_service = (
        EosScopedApprovalService(
            repository=SqlAlchemyEosScopedApprovalRepository(
                database_runtime.session_factory
            ),
            coordinator=business_transactions,
            authorization_source=authorization_source,
            project_authorizer=project_authorizer,
            wc_client=HttpWcApprovalWorkItemClient(
                base_url=environ.get("NEX_WC_BASE_URL", DEFAULT_WC_BASE_URL),
                service_token=wc_token,
            ),
            accounting_review_repository=(
                SqlAlchemyAccountingReviewContextRepository(
                    database_runtime.session_factory
                )
            ),
            candidate_review_repository=candidate_review_repository,
            candidate_validation_service=candidate_validation_service,
            document_signoff_repository=(
                SqlAlchemyDocumentSignoffContextRepository(
                    database_runtime.session_factory
                )
            ),
        )
        if database_runtime is not None
        and business_transactions is not None
        and authorization_source is not None
        and wc_token
        else None
    )
    accounting_display_service = (
        EosAccountingDisplayService(
            scoped_approvals=SqlAlchemyEosScopedApprovalRepository(
                database_runtime.session_factory
            ),
            accounting_reviews=SqlAlchemyAccountingReviewContextRepository(
                database_runtime.session_factory
            ),
            candidates=voucher_candidates,
            accounts=accounts,
            spend_executions=spend_executions,
        )
        if database_runtime is not None
        and voucher_candidates is not None
        and accounts is not None
        and spend_executions is not None
        else None
    )
    business_proposal_lifecycle = (
        EosBusinessProposalLifecycleService(
            proposals=business_proposals,
            scoped_approvals=scoped_approval_service,
            line_revisions=business_proposal_line_revisions,
            reference_router=(
                EosApprovalLineWcRouter(
                    line_revisions=business_proposal_line_revisions,
                    progress=None,
                    wc_client=HttpWcApprovalWorkItemClient(
                        base_url=environ.get("NEX_WC_BASE_URL", DEFAULT_WC_BASE_URL),
                        service_token=wc_token,
                    ),
                )
                if business_proposal_line_revisions is not None and wc_token
                else None
            ),
        )
        if business_proposals is not None and scoped_approval_service is not None
        else None
    )
    electronic_approval_workflow = (
        EosElectronicApprovalWorkflowService(
            documents=electronic_approval_documents,
            catalog=electronic_approval_catalog,
            policies=approval_policies,
            candidates=approval_candidate_authority,
            scoped_approvals=scoped_approval_service,
            projects=projects,
            authorization_source=authorization_source,
        )
        if electronic_approval_documents is not None
        and electronic_approval_catalog is not None
        and approval_policies is not None
        and scoped_approval_service is not None
        and projects is not None
        and oa_token
        else None
    )
    accounting_approval_service = (
        EosAccountingApprovalService(
            session_factory=database_runtime.session_factory,
            authorization_source=authorization_source,
            wc_client=HttpWcApprovalWorkItemClient(
                base_url=environ.get("NEX_WC_BASE_URL", DEFAULT_WC_BASE_URL),
                service_token=wc_token,
            ),
            candidate_review_repository=candidate_review_repository,
        )
        if database_runtime is not None
        and authorization_source is not None
        and wc_token
        else None
    )
    accounting_posting_admission_service = (
        EosAccountingPostingAdmissionService(
            session_factory=database_runtime.session_factory,
            authorization_source=authorization_source,
            project_authorizer=project_authorizer,
            admission_ttl_seconds=int(
                environ.get("NEX_EOS_ACCOUNTING_POSTING_ADMISSION_TTL_SECONDS", "30")
            ),
        )
        if database_runtime is not None
        and authorization_source is not None
        and project_authorizer is not None
        else None
    )
    journals = (
        SqlAlchemyEosJournalRepository(database_runtime.session_factory)
        if database_runtime is not None
        else None
    )
    journal_query_service = (
        EosJournalQueryService(
            repository=journals,
            authorization_source=authorization_source,
            project_authorizer=project_authorizer,
        )
        if journals is not None
        and authorization_source is not None
        and project_authorizer is not None
        else None
    )
    journal_posting_service = (
        EosJournalPostingService(
            session_factory=database_runtime.session_factory,
            coordinator=business_transactions,
            validation_service=candidate_validation_service,
            admission_service=accounting_posting_admission_service,
            journals=journals,
            business_numbers=business_numbers,
            write_policy="SPEND_BOUND_NUMBERED",
            consumption=EosApprovedDocumentConsumptionAdapter(),
            budget_execution=budget_execution_service,
        )
        if database_runtime is not None
        and business_transactions is not None
        and candidate_validation_service is not None
        and accounting_posting_admission_service is not None
        and journals is not None
        and business_numbers is not None
        else None
    )
    journal_operation_service = (
        EosJournalOperationService(database_runtime.session_factory)
        if database_runtime is not None
        else None
    )
    cost_source_pool_service = (
        EosCostSourcePoolService(
            source=SqlAlchemyEosCostSourceFactsSource(database_runtime.session_factory),
            repository=SqlAlchemyEosCostSourcePoolRepository(
                database_runtime.session_factory
            ),
        )
        if database_runtime is not None
        else None
    )
    allocation_plan_service = (
        EosAllocationPlanService(
            repository=SqlAlchemyEosAllocationPlanRepository(
                database_runtime.session_factory
            ),
            authorization_source=authorization_source,
        )
        if database_runtime is not None and authorization_source is not None
        else None
    )
    cost_allocation_service = (
        EosCostAllocationService(
            session_factory=database_runtime.session_factory,
            coordinator=business_transactions,
        )
        if database_runtime is not None and business_transactions is not None
        else None
    )
    allocation_reconciliation_service = (
        EosAllocationReconciliationService(
            database_runtime.session_factory,
            authorization_source=authorization_source,
        )
        if database_runtime is not None and authorization_source is not None
        else None
    )
    project_pnl_refresh_source_resolver = (
        EosAllocationPnlRefreshSourceResolver(
            session_factory=database_runtime.session_factory,
            reconciliation=allocation_reconciliation_service,
        )
        if database_runtime is not None
        and allocation_reconciliation_service is not None
        else None
    )
    budget_service = (
        EosBudgetService(
            repository=SqlAlchemyEosBudgetRepository(database_runtime.session_factory),
            coordinator=business_transactions,
            authorization_source=authorization_source,
        )
        if database_runtime is not None
        and business_transactions is not None
        and authorization_source is not None
        else None
    )
    budget_book_service = (
        EosBudgetBookService(
            repository=SqlAlchemyEosBudgetBookRepository(
                database_runtime.session_factory
            ),
            coordinator=business_transactions,
            authorization_source=authorization_source,
        )
        if database_runtime is not None
        and business_transactions is not None
        and authorization_source is not None
        else None
    )
    budget_commitment_service = (
        EosBudgetCommitmentService(
            database_runtime.session_factory,
            coordinator=business_transactions,
            authorization_source=authorization_source,
        )
        if database_runtime is not None
        and business_transactions is not None
        and authorization_source is not None
        else None
    )
    budget_request_service = (
        EosBudgetRequestService(
            repository=SqlAlchemyEosBudgetRequestRepository(
                database_runtime.session_factory
            ),
            authorization_source=authorization_source,
        )
        if database_runtime is not None and authorization_source is not None
        else None
    )
    budget_request_approval_service = (
        EosBudgetRequestApprovalService(
            session_factory=database_runtime.session_factory,
            coordinator=business_transactions,
            authorization_source=authorization_source,
            approval_instances=approval_instances,
            wc_adapter=business_formal_wc_adapter,
        )
        if database_runtime is not None
        and business_transactions is not None
        and authorization_source is not None
        and approval_instances is not None
        and business_formal_wc_adapter is not None
        else None
    )
    project_budget_binding_service = (
        EosProjectBudgetBindingService(
            repository=SqlAlchemyEosProjectBudgetBindingRepository(
                database_runtime.session_factory
            ),
            coordinator=business_transactions,
            authorization_source=authorization_source,
        )
        if database_runtime is not None
        and business_transactions is not None
        and authorization_source is not None
        else None
    )
    project_pnl_repository = (
        SqlAlchemyEosProjectPnlRepository(database_runtime.session_factory)
        if database_runtime is not None
        else None
    )
    project_pnl_projector = (
        build_eos_project_pnl_projector(
            database_runtime.session_factory, project_pnl_repository
        )
        if database_runtime is not None and project_pnl_repository is not None
        else None
    )
    project_pnl_refresh_service = (
        EosProjectPnlRefreshService(
            resolver=project_pnl_refresh_source_resolver,
            projector=project_pnl_projector,
            repository=project_pnl_repository,
        )
        if project_pnl_refresh_source_resolver is not None
        and project_pnl_projector is not None
        and project_pnl_repository is not None
        else None
    )
    pnl_privacy_repository = (
        SqlAlchemyEosPnlPrivacyRepository(database_runtime.session_factory)
        if database_runtime is not None
        else None
    )
    project_pnl_query_service = (
        EosProjectPnlQueryService(
            repository=project_pnl_repository,
            project_authorizer=project_authorizer,
            privacy_guard=EosProjectPnlPrivacyGuard(pnl_privacy_repository),
        )
        if project_pnl_repository is not None
        and project_authorizer is not None
        and pnl_privacy_repository is not None
        else None
    )
    project_pnl_temporal_service = (
        EosTemporalProjectPnlService(
            repository=SqlAlchemyEosTemporalProjectPnlRepository(
                database_runtime.session_factory
            ),
            temporal_projects=project_temporal_query_service,
            decision_source=HttpOaHistoricalProjectDecisionBatchSource(
                base_url=environ.get("NEX_OA_BASE_URL", "http://127.0.0.1:8101"),
                service_token=oa_token,
                timeout_seconds=float(
                    environ.get("NEX_EOS_OA_PROJECT_TIMEOUT_SECONDS", "10")
                ),
            ),
            privacy_guard=EosProjectPnlPrivacyGuard(pnl_privacy_repository),
            cursor_codec=EosTemporalProjectPnlCursorCodec(
                hashlib.sha256(
                    (
                        environ.get("NEX_EOS_PROJECT_PNL_TEMPORAL_CURSOR_SECRET")
                        or environ.get("NEX_EOS_PROJECT_TEMPORAL_CURSOR_SECRET")
                        or oa_token
                    ).encode("utf-8")
                ).digest()
            ),
            business_timezone=environ.get("NEX_EOS_BUSINESS_TIMEZONE", "Asia/Seoul"),
        )
        if database_runtime is not None
        and project_temporal_query_service is not None
        and pnl_privacy_repository is not None
        and oa_token
        else None
    )
    organization_project_pnl_service = (
        EosOrganizationProjectPnlService(
            repository=SqlAlchemyEosTemporalProjectPnlRepository(
                database_runtime.session_factory
            ),
            organization_projects=organization_project_owner_service,
            privacy_guard=EosProjectPnlPrivacyGuard(pnl_privacy_repository),
            cursor_codec=organization_resource_cursor_codec,
            business_timezone=environ.get("NEX_EOS_BUSINESS_TIMEZONE", "Asia/Seoul"),
            fiscal_year_start_month=int(
                environ.get("NEX_EOS_FISCAL_YEAR_START_MONTH", "1")
            ),
        )
        if database_runtime is not None
        and organization_project_owner_service is not None
        and organization_resource_cursor_codec is not None
        and pnl_privacy_repository is not None
        else None
    )
    project_pnl_reconcile_service = (
        EosProjectPnlReconcileService(
            source=SqlAlchemyEosProjectPnlReconcileSource(
                database_runtime.session_factory
            ),
            source_pool_service=cost_source_pool_service,
            projector=project_pnl_projector,
            repository=project_pnl_repository,
            project_authorizer=project_authorizer,
            privacy_guard=EosProjectPnlPrivacyGuard(pnl_privacy_repository),
        )
        if database_runtime is not None
        and cost_source_pool_service is not None
        and project_pnl_projector is not None
        and project_pnl_repository is not None
        and project_authorizer is not None
        and pnl_privacy_repository is not None
        else None
    )
    project_expense_query_service = (
        EosProjectExpenseQueryService(
            repository=SqlAlchemyEosProjectExpenseQueryRepository(
                database_runtime.session_factory
            ),
            pnl_repository=project_pnl_repository,
            project_authorizer=project_authorizer,
            privacy_guard=EosProjectPnlPrivacyGuard(pnl_privacy_repository),
        )
        if database_runtime is not None
        and project_pnl_repository is not None
        and project_authorizer is not None
        and pnl_privacy_repository is not None
        else None
    )
    payroll_labor_bridge_service = (
        EosPayrollLaborBridgeService(
            SqlAlchemyEosPayrollLaborBridgeRepository(database_runtime.session_factory)
        )
        if database_runtime is not None
        else None
    )
    payroll_project_allocation_service = (
        EosPayrollProjectAllocationService(
            repository=SqlAlchemyEosPayrollProjectAllocationRepository(
                database_runtime.session_factory
            ),
            cost_allocation_service=cost_allocation_service,
            coordinator=business_transactions,
        )
        if database_runtime is not None
        and cost_allocation_service is not None
        and business_transactions is not None
        else None
    )
    material_commitment_service = (
        EosMaterialCommitmentService(
            SqlAlchemyEosMaterialCommitmentRepository(database_runtime.session_factory)
        )
        if database_runtime is not None
        else None
    )
    material_consumption_service = (
        EosMaterialConsumptionService(
            SqlAlchemyEosMaterialConsumptionRepository(database_runtime.session_factory)
        )
        if database_runtime is not None
        else None
    )
    hr_cancellation_basis = build_hr_leave_basis_resolver(
        database_runtime.session_factory if database_runtime is not None else None,
        authorization_source,
        environ,
    )
    hr_cancellation = (
        EosHrLeaveCancellationService(
            database_runtime.session_factory,
            hr_cancellation_basis,
            approval_candidate_authority,
            scoped_approval_service,
        )
        if hr_cancellation_basis is not None
        and approval_candidate_authority is not None
        and scoped_approval_service is not None
        else None
    )
    document_signoff_service = (
        EosDocumentSignoffService(
            session_factory=database_runtime.session_factory,
            authorization_source=approval_candidate_authority,
            wc_client=HttpWcApprovalWorkItemClient(
                base_url=environ.get("NEX_WC_BASE_URL", DEFAULT_WC_BASE_URL),
                service_token=wc_token,
            ),
            document_repository=SqlAlchemyEosApprovedDocumentRepository(
                database_runtime.session_factory
            ),
            electronic_document_repository=electronic_approval_documents,
            electronic_terminal_observer=EosHrApprovalEffectObserver(
                business_transactions, cancellation=hr_cancellation
            ),
            terminal_observer=(
                EosBusinessProposalSignoffObserver(business_proposals)
                if business_proposals is not None
                else None
            ),
        )
        if database_runtime is not None
        and approval_candidate_authority is not None
        and wc_token
        else None
    )
    scoped_approval_decision_router = (
        EosScopedApprovalDecisionRouter(
            session_factory=database_runtime.session_factory,
            accounting_service=accounting_approval_service,
            document_signoff_service=document_signoff_service,
        )
        if database_runtime is not None
        and accounting_approval_service is not None
        and document_signoff_service is not None
        else None
    )
    project_operations = (
        EosGovernedProjectService(
            session_factory=database_runtime.session_factory,
            coordinator=business_transactions,
            authorization_source=authorization_source,
            project_authorizer=project_authorizer,
            allow_legacy_project_create=(
                environ.get("NEX_EOS_ALLOW_LEGACY_DIRECT_PROJECT_CREATE", "0") == "1"
            ),
            project_agent_profile_policy_ref=environ.get(
                "NEX_EOS_PROJECT_AGENT_PROFILE_POLICY_REF"
            ),
        )
        if database_runtime is not None
        and business_transactions is not None
        and oa_token
        else None
    )
    project_entitlement_reconciliation = (
        EosProjectEntitlementReconciliationService(
            session_factory=database_runtime.session_factory,
            projection_source=HttpOaProjectEntitlementProjectionSource(
                base_url=environ.get("NEX_OA_BASE_URL", "http://127.0.0.1:8101"),
                service_token=oa_token,
                timeout_seconds=float(
                    environ.get("NEX_EOS_OA_PROJECT_TIMEOUT_SECONDS", "10")
                ),
            ),
        )
        if database_runtime is not None and oa_token
        else None
    )
    project_business_service = (
        EosProjectBusinessService(
            session_factory=database_runtime.session_factory,
            coordinator=business_transactions,
            authorization_source=authorization_source,
            project_authorizer=project_authorizer,
        )
        if database_runtime is not None
        and business_transactions is not None
        and authorization_source is not None
        else None
    )
    project_work_assignment_service = (
        EosProjectWorkAssignmentService(
            session_factory=database_runtime.session_factory,
            coordinator=business_transactions,
            authorization_source=authorization_source,
            project_authorizer=project_authorizer,
        )
        if database_runtime is not None
        and business_transactions is not None
        and authorization_source is not None
        else None
    )
    employee_directory = (
        SqlAlchemyEosEmployeeDirectoryRepository(database_runtime.session_factory)
        if database_runtime is not None
        else None
    )
    legal_entity_service = (
        EosLegalEntityService(legal_entities, authorization_source)
        if legal_entities is not None and authorization_source is not None
        else None
    )
    account_catalog_service = (
        EosAccountCatalogService(account_catalog, authorization_source)
        if account_catalog is not None and authorization_source is not None
        else None
    )
    publication_admissions = environ.get("NEX_EOS_COA_PUBLICATION_ADMISSIONS_JSON", "")
    coa_operations_service = (
        EosCoaOperationsService(
            repository=SqlAlchemyEosCoaOperationsRepository(
                database_runtime.session_factory
            ),
            coordinator=business_transactions,
            authorization_source=authorization_source,
            publication_admission=PinnedCoaPublicationAdmission.from_json(
                publication_admissions
            ),
        )
        if business_transactions is not None
        and authorization_source is not None
        and publication_admissions
        else None
    )
    reporting_map_service = (
        EosReportingMapService(
            SqlAlchemyEosReportingMapRepository(database_runtime.session_factory),
            authorization_source,
        )
        if database_runtime is not None and authorization_source is not None
        else None
    )
    coa_release_admin_service = (
        EosCoaReleaseAdminService(
            SqlAlchemyEosCoaReleaseAdminRepository(database_runtime.session_factory),
            authorization_source,
        )
        if database_runtime is not None and authorization_source is not None
        else None
    )
    accounting_period_service = (
        EosAccountingPeriodService(
            SqlAlchemyEosAccountingPeriodRepository(database_runtime.session_factory),
            authorization_source,
        )
        if database_runtime is not None and authorization_source is not None
        else None
    )
    transaction_preparation_authority_service = (
        EosTransactionPreparationAuthorityService(
            legal_entities=legal_entities,
            projects=projects,
            accounts=SqlAlchemyEosCoaOperationsRepository(
                database_runtime.session_factory
            ),
            periods=SqlAlchemyEosAccountingPeriodRepository(
                database_runtime.session_factory
            ),
            approval_policies=approval_policies,
            project_authorizer=project_authorizer,
        )
        if database_runtime is not None
        and legal_entities is not None
        and projects is not None
        and approval_policies is not None
        and project_authorizer is not None
        else None
    )
    fx_rate_service = (
        EosFxRateService(
            SqlAlchemyEosFxRateRepository(database_runtime.session_factory),
            authorization_source,
        )
        if database_runtime is not None and authorization_source is not None
        else None
    )
    voucher_access_service = (
        EosVoucherAccessService(
            session_factory=database_runtime.session_factory,
            authorization_source=authorization_source,
        )
        if database_runtime is not None and authorization_source is not None
        else None
    )
    voucher_command_service = (
        EosCreateVoucherDraftService(
            coordinator=business_transactions,
            vouchers=vouchers,
            authorizer=EosVoucherAuthorizationClient(
                authorization_source,
                project_authorizer=project_authorizer,
            ),
            project_access=voucher_access_service,
            attachments=attachments,
        )
        if business_transactions is not None and vouchers is not None and oa_token
        else None
    )
    voucher_candidate_command_service = (
        EosCreateVoucherCandidateService(
            coordinator=business_transactions,
            candidates=voucher_candidates,
            authorizer=EosVoucherAuthorizationClient(
                authorization_source,
                required_scope=EOS_VOUCHER_CANDIDATE_CREATE_SCOPE,
                project_authorizer=project_authorizer,
            ),
            budget_commitments=budget_commitment_service,
        )
        if business_transactions is not None
        and voucher_candidates is not None
        and authorization_source is not None
        else None
    )
    voucher_candidate_revision_service = (
        EosReviseVoucherCandidateService(
            coordinator=business_transactions,
            candidates=voucher_candidates,
            reviews=candidate_review_repository,
            authorizer=EosVoucherAuthorizationClient(
                authorization_source,
                required_scope=EOS_VOUCHER_CANDIDATE_CREATE_SCOPE,
                project_authorizer=project_authorizer,
            ),
        )
        if business_transactions is not None
        and voucher_candidates is not None
        and candidate_review_repository is not None
        and authorization_source is not None
        else None
    )
    accounting_account_correction_service = (
        EosAccountingAccountCorrectionService(
            coordinator=business_transactions,
            candidates=voucher_candidates,
            reviews=candidate_review_repository,
            accounts=accounts,
            authorizer=EosVoucherAuthorizationClient(
                authorization_source,
                required_scope="finance:journal:approve",
                project_authorizer=project_authorizer,
            ),
        )
        if business_transactions is not None
        and voucher_candidates is not None
        and candidate_review_repository is not None
        and accounts is not None
        and authorization_source is not None
        else None
    )
    business_voucher_draft_service = (
        EosBusinessVoucherDraftService(
            coordinator=business_transactions,
            candidates=voucher_candidates,
            candidate_reviews=candidate_review_repository,
            create_service=voucher_candidate_command_service,
            validation_service=candidate_validation_service,
            scoped_approvals=scoped_approval_service,
            approval_policies=approval_policies,
            approved_documents=approved_documents,
            projects=projects,
            accounts=accounts,
            approval_candidate_authority=oa_membership_authority,
            spend_executions=spend_executions,
            budget_commitments=budget_commitment_service,
        )
        if business_transactions is not None
        and voucher_candidates is not None
        and candidate_review_repository is not None
        and voucher_candidate_command_service is not None
        and candidate_validation_service is not None
        and scoped_approval_service is not None
        and approval_policies is not None
        and approved_documents is not None
        and projects is not None
        and accounts is not None
        and oa_membership_authority is not None
        and spend_executions is not None
        and budget_commitment_service is not None
        else None
    )
    business_operation_query = (
        SqlAlchemyEosBusinessOperationQuery(database_runtime.session_factory)
        if database_runtime is not None
        else None
    )
    voucher_verification_query = (
        SqlAlchemyEosVoucherVerificationQuery(database_runtime.session_factory)
        if database_runtime is not None
        else None
    )
    return EosDependencies(
        organization_history_admissions=(
            EosOrganizationHistoryAdmissionService(
                database_runtime.session_factory, authorization_source,
                catalog=electronic_approval_catalog, documents=electronic_approval_documents,
                policies=approval_policies,
            )
            if database_runtime is not None and authorization_source is not None
            and electronic_approval_catalog is not None and electronic_approval_documents is not None
            and approval_policies is not None else None
        ),
        hr_approval_effect_source=EosHrApprovalEffectSource(database_runtime.session_factory) if database_runtime is not None else None,
        hr_leave_cancellation_basis=hr_cancellation_basis,
        hr_leave_cancellation=hr_cancellation,
        hr_cancellation_entry=(
            EosHrCancellationEntry(database_runtime.session_factory, authorization_source, hr_cancellation,
                HttpHrCancellationInspectionClient(environ.get("NEX_HR_BASE_URL", ""), environ.get("NEX_EOS_TO_HR_SERVICE_TOKEN", "")))
            if hr_cancellation is not None else None
        ),
        hr_workforce_authority_service=(
            EosHrWorkforceAuthorityService(
                database_runtime.session_factory, authorization_source
            )
            if database_runtime is not None and authorization_source is not None
            else None
        ),
        service_token_admission=build_service_token_admission_runtime(
            expected_audience=settings.service_id,
            environ=environ,
        ),
        readiness_checks=(build_configuration_readiness_check(settings),),
        database_runtime=database_runtime,
        business_transactions=business_transactions,
        organization=organization,
        employee_directory=employee_directory,
        tenant_business_foundation=tenant_business_foundation,
        approver_resolution_service=approver_resolution_service,
        projects=projects,
        project_application_service=project_application_service,
        project_application_approval_service=project_application_approval_service,
        project_initial_budget_detail_admission_service=(
            project_initial_budget_detail_admission_service
        ),
        project_memberships=project_memberships,
        project_operations=project_operations,
        project_temporal_query_service=project_temporal_query_service,
        project_temporal_owner_service=project_temporal_owner_service,
        organization_proposal_owner_service=organization_proposal_owner_service,
        organization_voucher_owner_service=organization_voucher_owner_service,
        project_entitlement_reconciliation=project_entitlement_reconciliation,
        project_business_service=project_business_service,
        project_work_assignment_service=project_work_assignment_service,
        legal_entities=legal_entities,
        legal_entity_service=legal_entity_service,
        accounts=accounts,
        account_catalog=account_catalog,
        account_catalog_service=account_catalog_service,
        coa_operations_service=coa_operations_service,
        reporting_map_service=reporting_map_service,
        coa_release_admin_service=coa_release_admin_service,
        accounting_period_service=accounting_period_service,
        accounting_approval_service=accounting_approval_service,
        accounting_display_service=accounting_display_service,
        accounting_posting_admission_service=accounting_posting_admission_service,
        journals=journals,
        journal_query_service=journal_query_service,
        journal_posting_service=journal_posting_service,
        journal_operation_service=journal_operation_service,
        cost_source_pool_service=cost_source_pool_service,
        allocation_plan_service=allocation_plan_service,
        cost_allocation_service=cost_allocation_service,
        allocation_reconciliation_service=allocation_reconciliation_service,
        project_pnl_refresh_source_resolver=project_pnl_refresh_source_resolver,
        project_pnl_refresh_service=project_pnl_refresh_service,
        budget_service=budget_service,
        budget_book_service=budget_book_service,
        budget_commitment_service=budget_commitment_service,
        budget_execution_service=budget_execution_service,
        budget_request_service=budget_request_service,
        budget_request_approval_service=budget_request_approval_service,
        project_budget_binding_service=project_budget_binding_service,
        project_pnl_repository=project_pnl_repository,
        project_pnl_projector=project_pnl_projector,
        pnl_privacy_repository=pnl_privacy_repository,
        project_pnl_query_service=project_pnl_query_service,
        project_pnl_temporal_service=project_pnl_temporal_service,
        organization_project_pnl_service=organization_project_pnl_service,
        project_pnl_reconcile_service=project_pnl_reconcile_service,
        project_expense_query_service=project_expense_query_service,
        payroll_labor_bridge_service=payroll_labor_bridge_service,
        payroll_project_allocation_service=payroll_project_allocation_service,
        material_commitment_service=material_commitment_service,
        material_consumption_service=material_consumption_service,
        document_signoff_service=document_signoff_service,
        scoped_approval_decision_router=scoped_approval_decision_router,
        fx_rate_service=fx_rate_service,
        approval_policies=approval_policies,
        approval_instances=approval_instances,
        approval_transition_service=approval_transition_service,
        approved_document_service=approved_document_service,
        approved_documents=approved_documents,
        scoped_approval_service=scoped_approval_service,
        business_formal_wc_adapter=business_formal_wc_adapter,
        business_numbers=business_numbers,
        business_proposals=business_proposals,
        business_proposal_approval=business_proposal_approval,
        business_proposal_lifecycle=business_proposal_lifecycle,
        spend_executions=spend_executions,
        spend_execution_service=spend_execution_service,
        electronic_approval_catalog=electronic_approval_catalog,
        electronic_approval_documents=electronic_approval_documents,
        electronic_approval_workflow=electronic_approval_workflow,
        vouchers=vouchers,
        attachments=attachments,
        voucher_command_service=voucher_command_service,
        voucher_access_service=voucher_access_service,
        business_operation_query=business_operation_query,
        voucher_verification_query=voucher_verification_query,
        voucher_candidates=voucher_candidates,
        voucher_candidate_command_service=voucher_candidate_command_service,
        voucher_candidate_revision_service=voucher_candidate_revision_service,
        accounting_account_correction_service=(accounting_account_correction_service),
        candidate_validation_service=candidate_validation_service,
        candidate_review_repository=candidate_review_repository,
        business_voucher_draft_service=business_voucher_draft_service,
        transaction_preparation_authority_service=(
            transaction_preparation_authority_service
        ),
    )
