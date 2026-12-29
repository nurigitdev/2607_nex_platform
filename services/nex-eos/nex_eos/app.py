from __future__ import annotations

import os
from collections.abc import Mapping

from fastapi import FastAPI
from nex_runtime import (
    SERVICE_SPECS,
    build_service_app,
    register_service_log_retention_routes,
)

from .account_api import register_account_routes
from .account_policy_api import register_account_policy_routes
from .accounting_display_api import register_accounting_display_routes
from .accounting_period_api import register_accounting_period_routes
from .allocation_plan_api import register_allocation_plan_routes
from .approval_decision_api import register_approval_decision_routes
from .approval_policy_administration_api import (
    register_approval_policy_administration_routes,
)
from .approved_document_api import register_approved_document_routes
from .budget_api import register_budget_routes
from .budget_book_api import register_budget_book_routes
from .budget_commitment_api import register_budget_commitment_routes
from .budget_execution_api import register_budget_execution_routes
from .budget_request_api import register_budget_request_routes
from .business_proposal_api import register_business_proposal_routes
from .business_voucher_api import register_business_voucher_routes
from .coa_api import register_coa_routes
from .coa_release_admin_api import register_coa_release_admin_routes
from .config import EosSettings, load_eos_settings
from .cost_allocation_api import register_cost_allocation_routes
from .cost_source_pool_api import register_cost_source_pool_routes
from .dependencies import build_eos_dependencies
from .document_signoff import SqlAlchemyDocumentSignoffContextRepository
from .electronic_approval_api import register_electronic_approval_routes
from .employee_directory_api import register_employee_directory_routes
from .finance_v2_api import register_finance_v2_routes
from .fx_api import register_fx_rate_routes
from .hr_product_api import register_hr_product_routes
from .hr_leave_cancellation_api import register_hr_cancellation_routes
from .hr_product_commands import EosHrProductCommands
from .hr_workforce_api import register_hr_workforce_routes
from .legal_entity_api import register_legal_entity_routes
from .organization_api import register_organization_routes
from .organization_history_admission_api import (
    register_organization_history_admission_routes,
)
from .project_api import register_project_routes
from .project_application_api import register_project_application_routes
from .project_business_api import register_project_business_routes
from .project_entitlement_reconciliation_api import (
    register_project_entitlement_reconciliation_routes,
)
from .project_expense_api import register_project_expense_routes
from .project_pnl_api import register_project_pnl_routes
from .project_pnl_reconcile_api import register_project_pnl_reconcile_routes
from .project_pnl_refresh_api import register_project_pnl_refresh_routes
from .project_pnl_temporal_api import register_project_pnl_temporal_routes
from .project_temporal_api import register_project_temporal_routes
from .project_work_assignment_api import register_project_work_assignment_routes
from .reporting_map_api import register_reporting_map_routes
from .scoped_approval_api import register_scoped_approval_routes
from .spend_execution_api import register_spend_execution_routes
from .tenant_business_foundation_api import (
    register_tenant_business_foundation_routes,
)
from .transaction_preparation_authority_api import (
    register_transaction_preparation_authority_routes,
)
from .voucher_api import register_voucher_command_routes
from .wa_project_verification import (
    EosWaProjectVerifier,
    register_wa_project_verification_routes,
)

SERVICE_SPEC = SERVICE_SPECS["nex-eos"]
CONTRACT_CATALOG_VERSION = "mybee-w80-ca00s5"


def create_eos_app(
    *,
    environ: Mapping[str, str] | None = None,
    settings: EosSettings | None = None,
) -> FastAPI:
    env = dict(os.environ if environ is None else environ)
    resolved = settings or load_eos_settings(env)
    env.update(
        {
            "NEX_PROFILE": resolved.profile,
            "NEX_VERSION": resolved.version,
            "NEX_BUILD_SHA": resolved.build_sha,
        }
    )
    dependencies = build_eos_dependencies(resolved, environ=env)
    app = build_service_app(
        SERVICE_SPEC,
        readiness_checks=dependencies.readiness_checks,
        include_oa_mock_auth_routes=False,
        service_token_admission=dependencies.service_token_admission,
        environ=env,
        contract_catalog_version=CONTRACT_CATALOG_VERSION,
        description=(
            "NeX Enterprise Operations System service runtime. Business domain "
            "routes are intentionally activated only by their owning slices."
        ),
    )
    app.state.eos_settings = resolved
    app.state.eos_dependencies = dependencies
    app.state.eos_accounting_display_service = dependencies.accounting_display_service
    app.state.eos_database_runtime = dependencies.database_runtime
    app.state.nex_persistence = dependencies.database_runtime
    app.state.eos_business_transactions = dependencies.business_transactions
    app.state.eos_organization = dependencies.organization
    app.state.eos_employee_directory = dependencies.employee_directory
    app.state.eos_hr_workforce_authority = dependencies.hr_workforce_authority_service
    app.state.eos_hr_approval_effect_source = dependencies.hr_approval_effect_source
    app.state.eos_hr_leave_cancellation_basis = dependencies.hr_leave_cancellation_basis
    app.state.eos_hr_cancellation_entry = dependencies.hr_cancellation_entry
    app.state.eos_organization_history_admissions = (
        dependencies.organization_history_admissions
    )
    app.state.eos_hr_product_commands = (
        EosHrProductCommands(
            dependencies.hr_workforce_authority_service,
            dependencies.electronic_approval_catalog,
            dependencies.approval_policies,
            env.get("NEX_HR_BASE_URL", ""), env.get("NEX_EOS_TO_HR_SERVICE_TOKEN", ""),
        )
        if dependencies.hr_workforce_authority_service is not None
        and dependencies.electronic_approval_catalog is not None
        and dependencies.approval_policies is not None else None
    )
    app.state.eos_tenant_business_foundation = dependencies.tenant_business_foundation
    app.state.eos_approver_resolution_service = dependencies.approver_resolution_service
    app.state.eos_projects = dependencies.projects
    app.state.eos_project_application_service = dependencies.project_application_service
    app.state.eos_project_application_approval_service = (
        dependencies.project_application_approval_service
    )
    app.state.eos_project_initial_budget_detail_admission_service = (
        dependencies.project_initial_budget_detail_admission_service
    )
    app.state.eos_project_memberships = dependencies.project_memberships
    app.state.eos_project_operations = dependencies.project_operations
    app.state.eos_project_temporal_owner = dependencies.project_temporal_owner_service
    app.state.eos_organization_proposal_owner = (
        dependencies.organization_proposal_owner_service
    )
    app.state.eos_organization_voucher_owner = (
        dependencies.organization_voucher_owner_service
    )
    app.state.eos_project_entitlement_reconciliation = (
        dependencies.project_entitlement_reconciliation
    )
    app.state.eos_project_business_service = dependencies.project_business_service
    app.state.eos_project_work_assignment_service = (
        dependencies.project_work_assignment_service
    )
    app.state.eos_legal_entities = dependencies.legal_entities
    app.state.eos_legal_entity_service = dependencies.legal_entity_service
    app.state.eos_accounts = dependencies.accounts
    app.state.eos_account_catalog = dependencies.account_catalog
    app.state.eos_account_catalog_service = dependencies.account_catalog_service
    app.state.eos_coa_operations_service = dependencies.coa_operations_service
    app.state.eos_reporting_map_service = dependencies.reporting_map_service
    app.state.eos_coa_release_admin_service = dependencies.coa_release_admin_service
    app.state.eos_accounting_period_service = dependencies.accounting_period_service
    app.state.eos_accounting_approval_service = dependencies.accounting_approval_service
    app.state.eos_accounting_posting_admission_service = (
        dependencies.accounting_posting_admission_service
    )
    app.state.eos_journals = dependencies.journals
    app.state.eos_journal_query_service = dependencies.journal_query_service
    app.state.eos_journal_posting_service = dependencies.journal_posting_service
    app.state.eos_journal_operation_service = dependencies.journal_operation_service
    app.state.eos_cost_source_pool_service = dependencies.cost_source_pool_service
    app.state.eos_allocation_plan_service = dependencies.allocation_plan_service
    app.state.eos_cost_allocation_service = dependencies.cost_allocation_service
    app.state.eos_allocation_reconciliation_service = (
        dependencies.allocation_reconciliation_service
    )
    app.state.eos_project_pnl_refresh_source_resolver = (
        dependencies.project_pnl_refresh_source_resolver
    )
    app.state.eos_project_pnl_refresh_service = dependencies.project_pnl_refresh_service
    app.state.eos_budget_service = dependencies.budget_service
    app.state.eos_budget_book_service = dependencies.budget_book_service
    app.state.eos_budget_commitment_service = dependencies.budget_commitment_service
    app.state.eos_budget_execution_service = dependencies.budget_execution_service
    app.state.eos_budget_request_service = dependencies.budget_request_service
    app.state.eos_budget_request_approval_service = (
        dependencies.budget_request_approval_service
    )
    app.state.eos_project_budget_binding_service = (
        dependencies.project_budget_binding_service
    )
    app.state.eos_project_pnl_repository = dependencies.project_pnl_repository
    app.state.eos_project_pnl_projector = dependencies.project_pnl_projector
    app.state.eos_pnl_privacy_repository = dependencies.pnl_privacy_repository
    app.state.eos_project_pnl_query_service = dependencies.project_pnl_query_service
    app.state.eos_project_pnl_temporal_service = (
        dependencies.project_pnl_temporal_service
    )
    app.state.eos_organization_project_pnl = (
        dependencies.organization_project_pnl_service
    )
    app.state.eos_project_pnl_reconcile_service = (
        dependencies.project_pnl_reconcile_service
    )
    app.state.eos_project_expense_query_service = (
        dependencies.project_expense_query_service
    )
    app.state.eos_payroll_labor_bridge_service = (
        dependencies.payroll_labor_bridge_service
    )
    app.state.eos_payroll_project_allocation_service = (
        dependencies.payroll_project_allocation_service
    )
    app.state.eos_material_commitment_service = dependencies.material_commitment_service
    app.state.eos_material_consumption_service = (
        dependencies.material_consumption_service
    )
    app.state.eos_document_signoff_service = dependencies.document_signoff_service
    app.state.eos_document_signoff_contexts = (
        SqlAlchemyDocumentSignoffContextRepository(
            dependencies.database_runtime.session_factory
        )
        if dependencies.database_runtime is not None
        else None
    )
    app.state.eos_scoped_approval_decision_router = (
        dependencies.scoped_approval_decision_router
    )
    app.state.eos_fx_rate_service = dependencies.fx_rate_service
    app.state.eos_approval_policies = dependencies.approval_policies
    app.state.eos_approval_instances = dependencies.approval_instances
    app.state.eos_approval_transition_service = dependencies.approval_transition_service
    app.state.eos_approved_document_service = dependencies.approved_document_service
    app.state.eos_scoped_approval_service = dependencies.scoped_approval_service
    app.state.eos_business_formal_wc_adapter = dependencies.business_formal_wc_adapter
    app.state.eos_business_numbers = dependencies.business_numbers
    app.state.eos_business_proposals = dependencies.business_proposals
    app.state.eos_business_proposal_approval = dependencies.business_proposal_approval
    app.state.eos_business_proposal_lifecycle = dependencies.business_proposal_lifecycle
    app.state.eos_spend_executions = dependencies.spend_executions
    app.state.eos_spend_execution_service = dependencies.spend_execution_service
    app.state.eos_electronic_approval_catalog = dependencies.electronic_approval_catalog
    app.state.eos_electronic_approval_documents = (
        dependencies.electronic_approval_documents
    )
    app.state.eos_electronic_approval_workflow = (
        dependencies.electronic_approval_workflow
    )
    app.state.eos_vouchers = dependencies.vouchers
    app.state.eos_attachments = dependencies.attachments
    app.state.eos_voucher_command_service = dependencies.voucher_command_service
    app.state.eos_voucher_access_service = dependencies.voucher_access_service
    app.state.eos_business_operation_query = dependencies.business_operation_query
    app.state.eos_voucher_verification_query = dependencies.voucher_verification_query
    app.state.eos_voucher_candidates = dependencies.voucher_candidates
    app.state.eos_voucher_candidate_command_service = (
        dependencies.voucher_candidate_command_service
    )
    app.state.eos_voucher_candidate_revision_service = (
        dependencies.voucher_candidate_revision_service
    )
    app.state.eos_accounting_account_correction_service = (
        dependencies.accounting_account_correction_service
    )
    app.state.eos_candidate_validation_service = (
        dependencies.candidate_validation_service
    )
    app.state.eos_candidate_review_repository = dependencies.candidate_review_repository
    app.state.eos_business_voucher_drafts = dependencies.business_voucher_draft_service
    app.state.eos_transaction_preparation_authority_service = (
        dependencies.transaction_preparation_authority_service
    )
    register_voucher_command_routes(app)
    register_finance_v2_routes(app)
    register_cost_source_pool_routes(app)
    register_allocation_plan_routes(app)
    register_cost_allocation_routes(app)
    register_budget_routes(app)
    register_budget_book_routes(app)
    register_budget_commitment_routes(app)
    register_budget_execution_routes(app)
    register_budget_request_routes(app)
    register_project_pnl_routes(app)
    register_project_pnl_temporal_routes(app)
    register_project_expense_routes(app)
    register_project_pnl_refresh_routes(app)
    register_project_pnl_reconcile_routes(app)
    register_approval_decision_routes(app)
    register_approval_policy_administration_routes(app)
    register_approved_document_routes(app)
    register_business_proposal_routes(app)
    register_spend_execution_routes(app)
    register_electronic_approval_routes(app)
    register_business_voucher_routes(app)
    register_accounting_display_routes(app)
    register_scoped_approval_routes(app)
    register_organization_routes(app)
    register_organization_history_admission_routes(app)
    register_employee_directory_routes(app)
    register_hr_workforce_routes(app)
    register_hr_product_routes(app)
    register_hr_cancellation_routes(app)
    register_tenant_business_foundation_routes(app)
    register_project_application_routes(app)
    register_project_routes(app)
    register_project_temporal_routes(app)
    register_project_entitlement_reconciliation_routes(app)
    register_project_business_routes(app)
    register_project_work_assignment_routes(app)
    register_account_routes(app)
    register_account_policy_routes(app)
    register_coa_routes(app)
    register_coa_release_admin_routes(app)
    register_reporting_map_routes(app)
    register_legal_entity_routes(app)
    register_accounting_period_routes(app)
    register_fx_rate_routes(app)
    register_transaction_preparation_authority_routes(app)
    verifier = (
        EosWaProjectVerifier(
            projects=dependencies.projects,
            memberships=dependencies.project_memberships,
        )
        if dependencies.projects is not None
        and dependencies.project_memberships is not None
        else None
    )
    register_wa_project_verification_routes(app, verifier=verifier)
    register_service_log_retention_routes(
        app,
        service_id=SERVICE_SPEC.service_id,
        store=getattr(dependencies.database_runtime, "service_log_store", None),
    )
    return app
