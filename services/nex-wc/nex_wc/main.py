import os

from nex_runtime import (
    SERVICE_SPECS,
    attach_service_persistence_runtime,
    build_service_app,
    build_service_token_admission_runtime,
    register_service_job_control_routes,
    register_service_log_retention_routes,
)

from nex_wc.approval_api import register_approval_routes
from nex_wc.approval_claims import (
    ApprovalClaimService,
    InMemoryApprovalClaimRepository,
    SqlAlchemyApprovalClaimRepository,
)
from nex_wc.approvals import (
    ApprovalDecisionAuthorizer,
    ApprovalDecisionService,
    ApprovalDetailService,
    ApprovalInboxService,
    ApprovalWorkItemService,
    InMemoryApprovalWorkItemRepository,
    SqlAlchemyApprovalWorkItemRepository,
)
from nex_wc.coordination import (
    InMemoryCoordinationRepository,
    SqlAlchemyCoordinationRepository,
    WorkCoordinationService,
)
from nex_wc.coordination_api import register_coordination_routes
from nex_wc.coordination_clients import (
    HttpAgentCandidateSource,
    HttpAuthorizationSource,
)
from nex_wc.handoff_delivery import HttpClaimHandoffClient
from nex_wc.work_item_api import register_work_item_routes
from nex_wc.work_items import (
    InMemoryWorkItemRepository,
    SqlAlchemyWorkItemRepository,
    WorkItemService,
)
from nex_wc.work_result_api import register_work_result_routes
from nex_wc.work_result_delivery import HttpWorkResultEventClient
from nex_wc.work_result_source_projection import (
    WorkResultWaProjectionSource,
    register_wa_work_result_source_routes,
)
from nex_wc.work_results import (
    InMemoryWorkResultRepository,
    SqlAlchemyWorkResultRepository,
    WorkResultService,
)

SERVICE_SPEC = SERVICE_SPECS["nex-wc"]
SERVICE_TOKEN_ADMISSION = build_service_token_admission_runtime(
    expected_audience=SERVICE_SPEC.service_id
)
app = build_service_app(
    SERVICE_SPEC,
    service_token_admission=SERVICE_TOKEN_ADMISSION,
)
SERVICE_PERSISTENCE = attach_service_persistence_runtime(app, SERVICE_SPEC)
AUTHORIZATION_SOURCE = HttpAuthorizationSource(
    base_url=os.getenv("NEX_WC_OA_BASE_URL", "http://127.0.0.1:8101"),
    service_token=os.getenv("NEX_WC_TO_OA_SERVICE_TOKEN", ""),
)
APPROVAL_REPOSITORY = (
    SqlAlchemyApprovalWorkItemRepository(SERVICE_PERSISTENCE.api_session_factory)
    if SERVICE_PERSISTENCE.api_session_factory is not None
    else InMemoryApprovalWorkItemRepository()
)
APPROVAL_CLAIM_REPOSITORY = (
    SqlAlchemyApprovalClaimRepository(SERVICE_PERSISTENCE.api_session_factory)
    if SERVICE_PERSISTENCE.api_session_factory is not None
    else InMemoryApprovalClaimRepository()
)
APPROVAL_INBOX = ApprovalInboxService(
    APPROVAL_REPOSITORY,
    authorization_source=AUTHORIZATION_SOURCE,
    claim_source=APPROVAL_CLAIM_REPOSITORY,
)
APPROVAL_WORK_ITEMS = ApprovalWorkItemService(APPROVAL_REPOSITORY)
APPROVAL_DETAIL = ApprovalDetailService(
    APPROVAL_REPOSITORY,
    authorization_source=AUTHORIZATION_SOURCE,
    claim_source=APPROVAL_CLAIM_REPOSITORY,
)
APPROVAL_DECISIONS = ApprovalDecisionService(
    APPROVAL_REPOSITORY,
    authorizer=ApprovalDecisionAuthorizer(
        AUTHORIZATION_SOURCE,
        claim_source=APPROVAL_CLAIM_REPOSITORY,
    ),
)
APPROVAL_CLAIMS = ApprovalClaimService(
    APPROVAL_REPOSITORY,
    APPROVAL_CLAIM_REPOSITORY,
    authorization_source=AUTHORIZATION_SOURCE,
)
app.state.wc_approval_repository = APPROVAL_REPOSITORY
app.state.wc_approval_work_items = APPROVAL_WORK_ITEMS
app.state.wc_approval_inbox = APPROVAL_INBOX
app.state.wc_approval_detail = APPROVAL_DETAIL
app.state.wc_approval_decisions = APPROVAL_DECISIONS
app.state.wc_approval_claims = APPROVAL_CLAIMS
WORK_ITEM_REPOSITORY = (
    SqlAlchemyWorkItemRepository(SERVICE_PERSISTENCE.api_session_factory)
    if SERVICE_PERSISTENCE.api_session_factory is not None
    else InMemoryWorkItemRepository()
)
COORDINATION_REPOSITORY = (
    SqlAlchemyCoordinationRepository(SERVICE_PERSISTENCE.api_session_factory)
    if SERVICE_PERSISTENCE.api_session_factory is not None
    else InMemoryCoordinationRepository(WORK_ITEM_REPOSITORY)
)
if isinstance(WORK_ITEM_REPOSITORY, InMemoryWorkItemRepository):
    WORK_ITEM_REPOSITORY.bind_parent_claim_authority_source(
        COORDINATION_REPOSITORY
    )
WORK_ITEMS = WorkItemService(
    WORK_ITEM_REPOSITORY,
    authorization_source=AUTHORIZATION_SOURCE,
    delegation_guard_enabled=True,
)
app.state.wc_work_items = WORK_ITEMS
COORDINATION = WorkCoordinationService(
    COORDINATION_REPOSITORY,
    candidate_source=HttpAgentCandidateSource(
        base_url=os.getenv("NEX_WC_AE_BASE_URL", "http://127.0.0.1:8103"),
        service_token=os.getenv("NEX_WC_TO_AE_SERVICE_TOKEN", ""),
    ),
    authorization_source=AUTHORIZATION_SOURCE,
)
app.state.wc_coordination = COORDINATION
HANDOFF_CLIENT = HttpClaimHandoffClient(
    base_url=os.getenv("NEX_WC_AE_BASE_URL", "http://127.0.0.1:8103"),
    service_token=os.getenv("NEX_WC_TO_AE_SERVICE_TOKEN", ""),
)
app.state.wc_handoff_outbox_store = COORDINATION_REPOSITORY
app.state.wc_handoff_delivery_client = HANDOFF_CLIENT
WORK_RESULT_REPOSITORY = (
    SqlAlchemyWorkResultRepository(SERVICE_PERSISTENCE.api_session_factory)
    if SERVICE_PERSISTENCE.api_session_factory is not None
    else InMemoryWorkResultRepository(COORDINATION_REPOSITORY)
)
WORK_RESULTS = WorkResultService(
    WORK_RESULT_REPOSITORY,
    authorization_source=AUTHORIZATION_SOURCE,
)
app.state.wc_work_results = WORK_RESULTS
app.state.wc_work_result_outbox_store = WORK_RESULT_REPOSITORY
app.state.wc_work_result_event_client = HttpWorkResultEventClient(
    base_url=os.getenv("NEX_WC_AE_BASE_URL", "http://127.0.0.1:8103"),
    service_token=os.getenv("NEX_WC_TO_AE_SERVICE_TOKEN", ""),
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
register_work_item_routes(app, service=WORK_ITEMS)
register_coordination_routes(app, service=COORDINATION)
register_work_result_routes(app, service=WORK_RESULTS)
register_wa_work_result_source_routes(
    app,
    source=WorkResultWaProjectionSource(WORK_RESULT_REPOSITORY),
)
register_approval_routes(
    app,
    inbox_service=APPROVAL_INBOX,
    work_item_service=APPROVAL_WORK_ITEMS,
    detail_service=APPROVAL_DETAIL,
    decision_service=APPROVAL_DECISIONS,
    claim_service=APPROVAL_CLAIMS,
)
