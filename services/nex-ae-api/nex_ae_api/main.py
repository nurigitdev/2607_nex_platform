import os
from dataclasses import replace

from nex_runtime import (
    SERVICE_SPECS,
    attach_service_persistence_runtime,
    build_service_app,
    build_service_token_admission_runtime,
    register_service_job_control_routes,
    register_service_log_retention_routes,
)
from nex_runtime.compatibility import register_generation_compatibility_routes
from nex_runtime.prompts import register_prompt_registry_routes
from nex_runtime.recovery import register_generation_recovery_policy_routes

from nex_ae_api.administration_facade import register_administration_facade_routes
from nex_ae_api.agent_authority import build_agent_authority_synchronizer
from nex_ae_api.agent_identity import SqlAlchemyAgentIdentityRegistry
from nex_ae_api.agent_registry_api import register_agent_registry_routes
from nex_ae_api.agent_results import SqlAlchemyAgentResultRepository
from nex_ae_api.agent_runtime_foundation import attach_agent_runtime_foundation
from nex_ae_api.agent_runtime_operations import (
    SqlAlchemyAgentRuntimeOperationsSource,
    UnavailableAgentRuntimeOperationsSource,
    register_agent_runtime_operations_routes,
)
from nex_ae_api.analytics import (
    DEFAULT_PROMPT_ANALYTICS_STORE,
    register_prompt_analytics_routes,
)
from nex_ae_api.approval_decision_event_api import (
    ApprovalDecisionEventRouter,
    EosProductApprovalReceiptAdmission,
    HttpEosBusinessApprovalDecisionClient,
    SqlAlchemyNslApprovalDecisionAdmission,
    register_approval_decision_event_routes,
)
from nex_ae_api.approval_facade import register_approval_facade_routes
from nex_ae_api.artifacts import (
    SqlAlchemyArtifactRecordStore,
    register_artifact_handoff_routes,
)
from nex_ae_api.attendance_facade import register_attendance_facade_routes
from nex_ae_api.auth_sessions import register_auth_session_routes
from nex_ae_api.background_planning import build_installed_claim_handoff_admission
from nex_ae_api.business_proposal_facade import (
    register_business_proposal_facade_routes,
)
from nex_ae_api.business_voucher_facade import (
    register_business_voucher_facade_routes,
)
from nex_ae_api.chat import register_chat_routes
from nex_ae_api.claim_handoff_api import register_claim_handoff_routes
from nex_ae_api.documents import register_document_library_routes
from nex_ae_api.electronic_approval_facade import (
    register_electronic_approval_facade_routes,
)
from nex_ae_api.eos_outbox_event_api import register_eos_outbox_event_routes
from nex_ae_api.generation_feedback import register_generation_feedback_routes
from nex_ae_api.interaction_agent_result_api import (
    register_interaction_agent_result_routes,
)
from nex_ae_api.interaction_execution_progress import (
    SqlAlchemyInteractionExecutionProgressSource,
    register_interaction_execution_progress_routes,
)
from nex_ae_api.mvp_acceptance_api import register_ae_mvp_acceptance_routes
from nex_ae_api.nsl_approval_events import SqlAlchemyNslApprovalEventService
from nex_ae_api.organization_history_admission_facade import (
    register_organization_history_admission_facade,
)
from nex_ae_api.organization_resource_read import (
    HttpEosOrganizationResourceReadClient,
    register_organization_resource_read_routes,
)
from nex_ae_api.private_object_store import (
    AePrivateObjectStorageError,
    build_ae_private_object_store,
)
from nex_ae_api.product_coordinator_activation import (
    build_activated_m1_product_planning_composition,
)
from nex_ae_api.product_planning_event_api import (
    register_product_planning_event_routes,
)
from nex_ae_api.product_planning_runtime import (
    build_contract_m1_product_planning_composition,
)
from nex_ae_api.product_preparation_persistence import (
    SqlAlchemyGeneralizedWaitEventRepository,
)
from nex_ae_api.project_agent_lifecycle import (
    AdmittedProjectAgentProfilePolicy,
    SqlAlchemyProjectAgentLifecycleService,
)
from nex_ae_api.project_agent_lifecycle_api import (
    register_project_agent_lifecycle_routes,
)
from nex_ae_api.project_application_facade import (
    register_project_application_facade_routes,
)
from nex_ae_api.project_budget_facade import register_project_budget_facade_routes
from nex_ae_api.project_facade import register_project_facade_routes
from nex_ae_api.project_pnl_temporal_read import (
    HttpEosTemporalProjectPnlReadClient,
    register_project_pnl_temporal_read_routes,
)
from nex_ae_api.project_temporal_read import (
    HttpEosTemporalProjectReadClient,
    register_project_temporal_read_routes,
)
from nex_ae_api.prompts import build_default_ae_prompt_store
from nex_ae_api.recovery_requests import register_generation_recovery_request_routes
from nex_ae_api.repaired_response_decisions import (
    register_repaired_response_decision_routes,
)
from nex_ae_api.repaired_responses import register_repaired_response_handoff_routes
from nex_ae_api.retrieval import register_retrieval_routes
from nex_ae_api.runtime_policy_api import register_runtime_policy_routes
from nex_ae_api.semantic_candidate_admission import (
    attach_semantic_candidate_admission,
)
from nex_ae_api.spend_execution_facade import register_spend_execution_facade_routes
from nex_ae_api.trace_projection import (
    InMemoryAeTraceProjectionSource,
    SqlAlchemyAeTraceProjectionSource,
    register_ae_trace_projection_routes,
)
from nex_ae_api.upload_progress import register_upload_progress_routes
from nex_ae_api.uploads import register_upload_routes
from nex_ae_api.voucher_attachment_api import register_voucher_attachment_routes
from nex_ae_api.voucher_attachment_storage import VoucherAttachmentObjectGateway
from nex_ae_api.voucher_attachments import SqlAlchemyVoucherAttachmentRepository
from nex_ae_api.wa_source_projections import (
    SqlAlchemyAgentResultWaProjectionSource,
    SqlAlchemyArtifactWaProjectionSource,
    register_wa_agent_result_source_routes,
    register_wa_artifact_source_routes,
)
from nex_ae_api.web_operations import (
    build_ae_web_operations_summary,
    register_ae_web_operations_routes,
)
from nex_ae_api.work_result_event_api import register_work_result_event_routes
from nex_ae_api.work_result_events import SqlAlchemyWorkResultEventService
from nex_ae_api.workspace import register_workspace_routes
from nex_ae_api.workspace_result_publication import (
    SqlAlchemyInteractionAgentResultSource,
)

SERVICE_SPEC = SERVICE_SPECS["nex-ae-api"]
SERVICE_TOKEN_ADMISSION = build_service_token_admission_runtime(
    expected_audience=SERVICE_SPEC.service_id
)
app = build_service_app(
    SERVICE_SPEC,
    service_token_admission=SERVICE_TOKEN_ADMISSION,
)
SERVICE_PERSISTENCE = attach_service_persistence_runtime(app, SERVICE_SPEC)
AE_PROMPT_STORE = build_default_ae_prompt_store(app)
AE_TRACE_PROJECTION_SOURCE = (
    SqlAlchemyAeTraceProjectionSource(SERVICE_PERSISTENCE.api_session_factory)
    if SERVICE_PERSISTENCE.api_session_factory is not None
    else InMemoryAeTraceProjectionSource()
)
register_service_job_control_routes(
    app,
    service_id=SERVICE_SPEC.service_id,
    job_queue=SERVICE_PERSISTENCE.job_queue,
)
register_service_log_retention_routes(
    app,
    service_id=SERVICE_SPEC.service_id,
    store=SERVICE_PERSISTENCE.service_log_store,
)
register_auth_session_routes(app)
register_attendance_facade_routes(app)
register_administration_facade_routes(app)
register_business_proposal_facade_routes(app)
register_electronic_approval_facade_routes(app)
register_organization_history_admission_facade(app)
register_spend_execution_facade_routes(app)
register_project_facade_routes(app)
register_project_temporal_read_routes(
    app,
    eos_client=HttpEosTemporalProjectReadClient(
        base_url=os.environ.get(
            "NEX_EOS_BASE_URL",
            f"http://127.0.0.1:{SERVICE_SPECS['nex-eos'].default_port}",
        ),
        service_token=os.environ.get("NEX_AE_TO_EOS_SERVICE_TOKEN"),
    ),
)
register_project_pnl_temporal_read_routes(
    app,
    eos_client=HttpEosTemporalProjectPnlReadClient(
        base_url=os.environ.get(
            "NEX_EOS_BASE_URL",
            f"http://127.0.0.1:{SERVICE_SPECS['nex-eos'].default_port}",
        ),
        service_token=os.environ.get("NEX_AE_TO_EOS_SERVICE_TOKEN"),
    ),
)
register_organization_resource_read_routes(
    app,
    eos_client=HttpEosOrganizationResourceReadClient(
        base_url=os.environ.get(
            "NEX_EOS_BASE_URL",
            f"http://127.0.0.1:{SERVICE_SPECS['nex-eos'].default_port}",
        ),
        service_token=os.environ.get("NEX_AE_TO_EOS_SERVICE_TOKEN"),
    ),
)
register_project_application_facade_routes(app)
register_project_budget_facade_routes(app)
register_workspace_routes(app)
register_upload_routes(app)
register_upload_progress_routes(app)
AE_VOUCHER_ATTACHMENT_REPOSITORY = (
    SqlAlchemyVoucherAttachmentRepository(SERVICE_PERSISTENCE.api_session_factory)
    if SERVICE_PERSISTENCE.api_session_factory is not None
    else None
)
try:
    AE_VOUCHER_ATTACHMENT_GATEWAY = (
        VoucherAttachmentObjectGateway(
            build_ae_private_object_store(),
            AE_VOUCHER_ATTACHMENT_REPOSITORY,
        )
        if AE_VOUCHER_ATTACHMENT_REPOSITORY is not None
        else None
    )
except AePrivateObjectStorageError:
    AE_VOUCHER_ATTACHMENT_GATEWAY = None
register_business_voucher_facade_routes(
    app,
    attachment_gateway=AE_VOUCHER_ATTACHMENT_GATEWAY,
)
register_approval_facade_routes(
    app,
    attachment_gateway=AE_VOUCHER_ATTACHMENT_GATEWAY,
)
register_voucher_attachment_routes(
    app,
    repository=AE_VOUCHER_ATTACHMENT_REPOSITORY,
    gateway=AE_VOUCHER_ATTACHMENT_GATEWAY,
)
register_document_library_routes(app)
register_artifact_handoff_routes(app)
register_generation_compatibility_routes(app, expected_audience="nex-ae-api")
register_generation_recovery_policy_routes(app, expected_audience="nex-ae-api")
register_generation_recovery_request_routes(app)
register_chat_routes(
    app,
    analytics_store=DEFAULT_PROMPT_ANALYTICS_STORE,
    prompt_store=AE_PROMPT_STORE,
)
register_interaction_agent_result_routes(
    app,
    source=(
        SqlAlchemyInteractionAgentResultSource(SERVICE_PERSISTENCE.api_session_factory)
        if SERVICE_PERSISTENCE.api_session_factory is not None
        else None
    ),
)
register_interaction_execution_progress_routes(
    app,
    source=(
        SqlAlchemyInteractionExecutionProgressSource(
            SERVICE_PERSISTENCE.api_session_factory
        )
        if SERVICE_PERSISTENCE.api_session_factory is not None
        else None
    ),
)
register_wa_agent_result_source_routes(
    app,
    source=(
        SqlAlchemyAgentResultWaProjectionSource(
            SqlAlchemyAgentResultRepository(SERVICE_PERSISTENCE.api_session_factory)
        )
        if SERVICE_PERSISTENCE.api_session_factory is not None
        else None
    ),
)
register_wa_artifact_source_routes(
    app,
    source=(
        SqlAlchemyArtifactWaProjectionSource(
            SqlAlchemyArtifactRecordStore(SERVICE_PERSISTENCE.api_session_factory)
        )
        if SERVICE_PERSISTENCE.api_session_factory is not None
        else None
    ),
)
AE_AGENT_AUTHORITY = build_agent_authority_synchronizer()
AE_AGENT_RUNTIME = attach_agent_runtime_foundation(
    app,
    SERVICE_PERSISTENCE,
    application=app.state.ae_chat_application_service,
    authority_synchronizer=AE_AGENT_AUTHORITY,
)
AE_WORK_RESULT_EVENTS = (
    SqlAlchemyWorkResultEventService(
        SERVICE_PERSISTENCE.api_session_factory,
        runtime_jobs=AE_AGENT_RUNTIME.jobs,
    )
    if SERVICE_PERSISTENCE.api_session_factory is not None
    and AE_AGENT_RUNTIME.jobs is not None
    else None
)
app.state.ae_work_result_events = AE_WORK_RESULT_EVENTS
register_work_result_event_routes(app, admission=AE_WORK_RESULT_EVENTS)
register_eos_outbox_event_routes(
    app,
    store=SERVICE_PERSISTENCE.operational_event_store,
)
AE_PROJECT_AGENT_LIFECYCLE = None
_project_agent_policy_path = os.getenv(
    "NEX_AE_PROJECT_AGENT_PROFILE_POLICY_PATH", ""
).strip()
if SERVICE_PERSISTENCE.api_session_factory is not None and _project_agent_policy_path:
    AE_PROJECT_AGENT_LIFECYCLE = SqlAlchemyProjectAgentLifecycleService(
        SERVICE_PERSISTENCE.api_session_factory,
        profile_policy=AdmittedProjectAgentProfilePolicy.from_path(
            _project_agent_policy_path
        ),
        authority_synchronizer=AE_AGENT_AUTHORITY,
    )
register_project_agent_lifecycle_routes(
    app,
    service=AE_PROJECT_AGENT_LIFECYCLE,
)
register_agent_registry_routes(
    app,
    registry=(
        SqlAlchemyAgentIdentityRegistry(
            SERVICE_PERSISTENCE.api_session_factory,
            authority_synchronizer=AE_AGENT_AUTHORITY,
        )
        if SERVICE_PERSISTENCE.api_session_factory is not None
        else None
    ),
)
AE_SEMANTIC_CANDIDATE_ADMISSION = attach_semantic_candidate_admission(
    app,
    SERVICE_PERSISTENCE,
    AE_AGENT_RUNTIME,
    prompt_store=AE_PROMPT_STORE,
)
AE_PRODUCT_PLANNING = None
if (
    SERVICE_PERSISTENCE.api_session_factory is not None
    and AE_SEMANTIC_CANDIDATE_ADMISSION.service is not None
):
    _product_capabilities = (
        AE_SEMANTIC_CANDIDATE_ADMISSION.service.product_capability_registry
    )
    if os.getenv("NEX_AE_PRODUCT_COORDINATOR_ACTIVATION_PATH", "").strip():
        AE_PRODUCT_PLANNING = build_activated_m1_product_planning_composition(
            sessions=SERVICE_PERSISTENCE.api_session_factory,
            product_capabilities=_product_capabilities,
            environ=os.environ,
        )
    else:
        AE_PRODUCT_PLANNING = build_contract_m1_product_planning_composition(
            sessions=SERVICE_PERSISTENCE.api_session_factory,
            product_capabilities=_product_capabilities,
        )
    AE_SEMANTIC_CANDIDATE_ADMISSION = replace(
        AE_SEMANTIC_CANDIDATE_ADMISSION,
        service=replace(
            AE_SEMANTIC_CANDIDATE_ADMISSION.service,
            product_planning_router=AE_PRODUCT_PLANNING.public_router,
        ),
    )
    app.state.ae_semantic_candidate_admission = AE_SEMANTIC_CANDIDATE_ADMISSION
app.state.ae_product_planning = AE_PRODUCT_PLANNING
app.state.ae_product_review_events = (
    None
    if AE_PRODUCT_PLANNING is None
    else AE_PRODUCT_PLANNING.requester_review_admission
)
register_product_planning_event_routes(
    app,
    admission=(
        None if AE_PRODUCT_PLANNING is None else AE_PRODUCT_PLANNING.event_admission
    ),
)
AE_APPROVAL_DECISION_EVENTS = None
if (
    SERVICE_PERSISTENCE.api_session_factory is not None
    and AE_AGENT_RUNTIME.jobs is not None
    and os.getenv("NEX_AE_TO_EOS_SERVICE_TOKEN", "").strip()
):
    _eos_approval_client = HttpEosBusinessApprovalDecisionClient(
        base_url=os.getenv("NEX_EOS_BASE_URL", "http://127.0.0.1:8107"),
        service_token=os.environ["NEX_AE_TO_EOS_SERVICE_TOKEN"],
    )
    AE_APPROVAL_DECISION_EVENTS = ApprovalDecisionEventRouter(
        nsl_admission=SqlAlchemyNslApprovalDecisionAdmission(
            SERVICE_PERSISTENCE.api_session_factory,
            event_service=SqlAlchemyNslApprovalEventService(
                SERVICE_PERSISTENCE.api_session_factory,
                runtime_jobs=AE_AGENT_RUNTIME.jobs,
            ),
        ),
        business_admission=EosProductApprovalReceiptAdmission(
            eos_client=_eos_approval_client,
            wait_contexts=SqlAlchemyGeneralizedWaitEventRepository(
                SERVICE_PERSISTENCE.api_session_factory
            ),
            product_events=(
                None
                if AE_PRODUCT_PLANNING is None
                else AE_PRODUCT_PLANNING.event_admission
            ),
        ),
    )
app.state.ae_approval_decision_events = AE_APPROVAL_DECISION_EVENTS
register_approval_decision_event_routes(
    app,
    admission=AE_APPROVAL_DECISION_EVENTS,
)
AE_INSTALLED_CLAIM_HANDOFF = build_installed_claim_handoff_admission(
    agent_runtime=AE_AGENT_RUNTIME,
    semantic_runtime=AE_SEMANTIC_CANDIDATE_ADMISSION,
    session_factory=SERVICE_PERSISTENCE.api_session_factory,
)
app.state.ae_installed_claim_handoff = AE_INSTALLED_CLAIM_HANDOFF
register_claim_handoff_routes(
    app,
    admission=AE_INSTALLED_CLAIM_HANDOFF,
)
register_ae_web_operations_routes(
    app,
    source=lambda: build_ae_web_operations_summary(
        database_available=SERVICE_PERSISTENCE.api_session_factory is not None,
        agent_runtime_available=AE_AGENT_RUNTIME.jobs is not None,
        provider_route_configured=bool(os.getenv("NEX_MO_BASE_URL", "").strip()),
    ),
)
register_agent_runtime_operations_routes(
    app,
    source=(
        SqlAlchemyAgentRuntimeOperationsSource(
            SERVICE_PERSISTENCE.api_session_factory,
            queue_name=(
                AE_AGENT_RUNTIME.dispatcher.config.queue_name
                if AE_AGENT_RUNTIME.dispatcher is not None
                else "ae-runtime"
            ),
        )
        if SERVICE_PERSISTENCE.api_session_factory is not None
        else UnavailableAgentRuntimeOperationsSource()
    ),
)
register_generation_feedback_routes(app)
register_repaired_response_handoff_routes(app)
register_repaired_response_decision_routes(app)
register_retrieval_routes(app)
register_prompt_analytics_routes(app, store=DEFAULT_PROMPT_ANALYTICS_STORE)
register_prompt_registry_routes(
    app,
    store=AE_PROMPT_STORE,
    expected_audience="nex-ae-api",
)
register_runtime_policy_routes(app, store=AE_PROMPT_STORE)
register_ae_mvp_acceptance_routes(app)
register_ae_trace_projection_routes(app, source=AE_TRACE_PROJECTION_SOURCE)
