from nex_runtime import (
    SERVICE_SPECS,
    attach_service_persistence_runtime,
    build_service_app,
    build_service_token_admission_runtime,
    register_service_job_control_routes,
    register_service_log_retention_routes,
)
from nex_ag.audit_evidence_api import register_audit_evidence_routes
from nex_ag.cross_service_trace import (
    build_default_cross_service_trace_aggregator,
    register_cross_service_trace_routes,
)
from nex_ag.audit_retention_operations import (
    build_ag_audit_retention_runtime_stores,
    register_ag_audit_retention_routes,
)
from nex_ag.generation_audit import register_generation_audit_routes
from nex_ag.federated_operator_operations import (
    attach_ag_federated_authorization_telemetry,
    register_ag_federated_operator_runtime_routes,
)
from nex_ag.mvp_acceptance_api import register_ag_mvp_acceptance_routes
from nex_ag.generation_quality_disposition import (
    register_generation_quality_disposition_routes,
)
from nex_ag.generation_remediation import (
    default_generation_remediation_task_store,
    register_generation_remediation_task_routes,
)
from nex_ag.generation_remediation_execution import (
    register_generation_remediation_execution_routes,
)
from nex_ag.operations import (
    attach_ag_operations_source_runtime,
    register_job_operation_routes,
    register_operation_source_readiness_routes,
    register_operational_event_taxonomy_routes,
    register_operational_event_routes,
    register_service_log_routes,
    register_unified_operation_routes,
)
from nex_ag.service_log_aggregation import (
    build_default_ag_service_log_api_aggregator,
)
from nex_ag.operator_reviews import (
    default_operator_evidence_export_store,
    default_operator_review_note_store,
    register_operator_review_note_routes,
)
from nex_ag.operator_review_cases import (
    default_operator_review_case_store,
    default_operator_review_escalation_dispatch_store,
    default_operator_review_escalation_store,
    register_operator_review_case_routes,
)
from nex_ag.operator_review_liveness_ack import (
    default_operator_review_liveness_ack_state_store,
)
from nex_ag.operator_review_workbench import register_operator_review_workbench_routes
from nex_ag.artifact_operations import register_artifact_operation_routes
from nex_ag.processing_operations import (
    build_cx_processing_run_operation_stores,
    register_cx_processing_run_operation_routes,
)
from nex_ag.platform_observability_operations import (
    build_platform_observability_operations,
    register_platform_observability_routes,
)
from nex_ag.readiness import register_readiness_routes
from nex_ag.tenant_observability import register_ag_tenant_observability_routes
from nex_ag.remediation_execution_operations import (
    build_remediation_execution_operations_projection,
    build_remediation_execution_operation_stores,
    register_remediation_execution_operation_routes,
)
from nex_ag.retrieval_policies import register_retrieval_policy_routes
from nex_ag.retrieval_operations import (
    build_retrieval_package_operation_stores,
    register_retrieval_package_operation_routes,
)


SERVICE_SPEC = SERVICE_SPECS["nex-ag"]
SERVICE_TOKEN_ADMISSION = build_service_token_admission_runtime(
    expected_audience=SERVICE_SPEC.service_id
)
app = build_service_app(
    SERVICE_SPEC,
    service_token_admission=SERVICE_TOKEN_ADMISSION,
)
SERVICE_PERSISTENCE = attach_service_persistence_runtime(app, SERVICE_SPEC)
FEDERATED_AUTHORIZATION_TELEMETRY = attach_ag_federated_authorization_telemetry(app)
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
OPERATIONS_SOURCE_RUNTIME = attach_ag_operations_source_runtime(app)
OPERATIONS_SOURCE_REGISTRY = OPERATIONS_SOURCE_RUNTIME.registry
SERVICE_LOG_API_AGGREGATOR = (
    build_default_ag_service_log_api_aggregator()
    if OPERATIONS_SOURCE_RUNTIME.mode == "api"
    else None
)
RETRIEVAL_PACKAGE_OPERATION_STORES = build_retrieval_package_operation_stores(
    runtime=OPERATIONS_SOURCE_RUNTIME
)
CX_PROCESSING_RUN_OPERATION_STORES = build_cx_processing_run_operation_stores(
    runtime=OPERATIONS_SOURCE_RUNTIME
)
REMEDIATION_EXECUTION_OPERATION_STORES = build_remediation_execution_operation_stores(
    runtime=OPERATIONS_SOURCE_RUNTIME
)
GENERATION_REMEDIATION_TASK_STORE = default_generation_remediation_task_store(app)
GENERATION_REMEDIATION_TASK_STORES = {
    "nex-ag": GENERATION_REMEDIATION_TASK_STORE,
}
OPERATOR_REVIEW_NOTE_STORE = default_operator_review_note_store(app)
OPERATOR_EVIDENCE_EXPORT_STORE = default_operator_evidence_export_store(app)
OPERATOR_REVIEW_CASE_STORE = default_operator_review_case_store(app)
OPERATOR_REVIEW_ESCALATION_STORE = default_operator_review_escalation_store(app)
OPERATOR_REVIEW_ESCALATION_DISPATCH_STORE = (
    default_operator_review_escalation_dispatch_store(app)
)
OPERATOR_REVIEW_LIVENESS_ACK_STATE_STORE = (
    default_operator_review_liveness_ack_state_store(app)
)
AUDIT_RETENTION_STORES = build_ag_audit_retention_runtime_stores(SERVICE_PERSISTENCE)
CROSS_SERVICE_TRACE_AGGREGATOR = build_default_cross_service_trace_aggregator()
PLATFORM_OBSERVABILITY_OPERATIONS = build_platform_observability_operations(
    SERVICE_PERSISTENCE
)
register_readiness_routes(app)
register_ag_tenant_observability_routes(app)
register_platform_observability_routes(
    app,
    operations=PLATFORM_OBSERVABILITY_OPERATIONS,
    audit_event_store=SERVICE_PERSISTENCE.operational_event_store,
)
register_ag_federated_operator_runtime_routes(
    app,
    telemetry=FEDERATED_AUTHORIZATION_TELEMETRY,
)
register_generation_audit_routes(app)
register_generation_quality_disposition_routes(
    app,
    audit_event_store=SERVICE_PERSISTENCE.operational_event_store,
)
register_generation_remediation_task_routes(
    app,
    store=GENERATION_REMEDIATION_TASK_STORE,
    audit_event_store=SERVICE_PERSISTENCE.operational_event_store,
)
register_generation_remediation_execution_routes(
    app,
    store=GENERATION_REMEDIATION_TASK_STORE,
)
register_operator_review_note_routes(
    app,
    store=OPERATOR_REVIEW_NOTE_STORE,
    export_store=OPERATOR_EVIDENCE_EXPORT_STORE,
    audit_event_store=SERVICE_PERSISTENCE.operational_event_store,
)
register_audit_evidence_routes(
    app,
    event_store=SERVICE_PERSISTENCE.operational_event_store,
    export_store=OPERATOR_EVIDENCE_EXPORT_STORE,
    audit_event_store=SERVICE_PERSISTENCE.operational_event_store,
    persistence_runtime=SERVICE_PERSISTENCE,
)
register_ag_audit_retention_routes(app, **AUDIT_RETENTION_STORES)
register_ag_mvp_acceptance_routes(app)
register_cross_service_trace_routes(
    app,
    aggregator=CROSS_SERVICE_TRACE_AGGREGATOR,
    event_store=SERVICE_PERSISTENCE.operational_event_store,
)
register_operator_review_case_routes(
    app,
    store=OPERATOR_REVIEW_CASE_STORE,
    escalation_store=OPERATOR_REVIEW_ESCALATION_STORE,
    dispatch_store=OPERATOR_REVIEW_ESCALATION_DISPATCH_STORE,
    audit_event_store=SERVICE_PERSISTENCE.operational_event_store,
)
register_operator_review_workbench_routes(
    app,
    note_store=OPERATOR_REVIEW_NOTE_STORE,
    export_store=OPERATOR_EVIDENCE_EXPORT_STORE,
)
register_retrieval_policy_routes(app)
register_cx_processing_run_operation_routes(
    app,
    stores=CX_PROCESSING_RUN_OPERATION_STORES,
    runtime=OPERATIONS_SOURCE_RUNTIME,
)
register_retrieval_package_operation_routes(
    app,
    stores=RETRIEVAL_PACKAGE_OPERATION_STORES,
    runtime=OPERATIONS_SOURCE_RUNTIME,
)
register_remediation_execution_operation_routes(
    app,
    task_stores=GENERATION_REMEDIATION_TASK_STORES,
    execution_stores=REMEDIATION_EXECUTION_OPERATION_STORES,
    runtime=OPERATIONS_SOURCE_RUNTIME,
)
register_artifact_operation_routes(app)
register_operation_source_readiness_routes(app, runtime=OPERATIONS_SOURCE_RUNTIME)
register_unified_operation_routes(
    app,
    event_store=SERVICE_PERSISTENCE.operational_event_store,
    retrieval_package_stores=RETRIEVAL_PACKAGE_OPERATION_STORES,
    cx_processing_run_stores=CX_PROCESSING_RUN_OPERATION_STORES,
    generation_remediation_task_stores=GENERATION_REMEDIATION_TASK_STORES,
    remediation_execution_task_stores=GENERATION_REMEDIATION_TASK_STORES,
    remediation_execution_stores=REMEDIATION_EXECUTION_OPERATION_STORES,
    remediation_execution_projection_builder=(
        build_remediation_execution_operations_projection
    ),
    operator_review_note_store=OPERATOR_REVIEW_NOTE_STORE,
    operator_review_export_store=OPERATOR_EVIDENCE_EXPORT_STORE,
    operator_review_case_store=OPERATOR_REVIEW_CASE_STORE,
    operator_review_escalation_store=OPERATOR_REVIEW_ESCALATION_STORE,
    operator_review_escalation_dispatch_store=(
        OPERATOR_REVIEW_ESCALATION_DISPATCH_STORE
    ),
    operator_review_liveness_ack_state_store=(OPERATOR_REVIEW_LIVENESS_ACK_STATE_STORE),
    registry=OPERATIONS_SOURCE_REGISTRY,
    runtime=OPERATIONS_SOURCE_RUNTIME,
)
register_operational_event_taxonomy_routes(app)
if OPERATIONS_SOURCE_REGISTRY is None:
    register_operational_event_routes(
        app,
        store=SERVICE_PERSISTENCE.operational_event_store,
    )
    register_service_log_routes(
        app,
        service_log_stores={"nex-ag": SERVICE_PERSISTENCE.service_log_store},
        audit_event_store=SERVICE_PERSISTENCE.operational_event_store,
        api_aggregator=SERVICE_LOG_API_AGGREGATOR,
    )
else:
    register_operational_event_routes(app, registry=OPERATIONS_SOURCE_REGISTRY)
    register_service_log_routes(
        app,
        registry=OPERATIONS_SOURCE_REGISTRY,
        audit_event_store=SERVICE_PERSISTENCE.operational_event_store,
        api_aggregator=SERVICE_LOG_API_AGGREGATOR,
    )
register_job_operation_routes(
    app,
    event_store=SERVICE_PERSISTENCE.operational_event_store,
    registry=OPERATIONS_SOURCE_REGISTRY,
    audit_event_store=SERVICE_PERSISTENCE.operational_event_store,
)
