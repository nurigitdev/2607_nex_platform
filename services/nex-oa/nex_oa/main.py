import os

from nex_runtime import (
    SERVICE_SPECS,
    attach_service_persistence_runtime,
    build_service_app,
    operational_event_emitter_from_app,
    register_service_job_control_routes,
    register_service_log_retention_routes,
    register_service_token_admission_routes,
)

from nex_oa.auth_boundary import register_identity_auth_boundary_routes
from nex_oa.auth_events import (
    build_auth_event_repository_for_runtime,
    register_auth_event_routes,
)
from nex_oa.authorization_repository import (
    bind_authorization_session_registry,
    build_authorization_repository_for_runtime,
)
from nex_oa.authorization_resolver import OaEffectiveAuthorizationResolver
from nex_oa.authorization_service import (
    OaAuthorizationService,
    register_authorization_routes,
)
from nex_oa.bootstrap_login_boundary import (
    register_user_bootstrap_login_boundary_routes,
)
from nex_oa.credential_delivery import (
    register_session_credential_delivery_boundary_routes,
)
from nex_oa.credential_security import (
    build_credential_security_repository_for_runtime,
    register_credential_security_routes,
)
from nex_oa.credentials import (
    build_credential_registry_for_runtime,
    register_local_credential_routes,
)
from nex_oa.employee_batch_resolution import (
    OaEmployeeBatchResolver,
    OaEmployeeCandidateResolver,
    register_employee_batch_resolution_routes,
    register_employee_candidate_resolution_routes,
)
from nex_oa.federated_identity_repository import (
    build_federated_identity_repository_for_runtime,
)
from nex_oa.federated_login import (
    CachingOidcVerifierProvider,
    HttpOidcDocumentSource,
    OaFederatedLoginService,
    register_federated_login_routes,
)
from nex_oa.identity_lifecycle_repository import (
    build_identity_lifecycle_repository_for_runtime,
)
from nex_oa.identity_lifecycle_service import (
    OaIdentityLifecycleService,
    register_identity_lifecycle_routes,
)
from nex_oa.memberships import (
    build_tenant_membership_registry_for_runtime,
    register_identity_membership_routes,
)
from nex_oa.project_entitlement_history import (
    build_project_entitlement_history_repository_for_runtime,
)
from nex_oa.project_entitlement_sync import (
    build_project_entitlement_inbox_for_runtime,
    register_project_entitlement_sync_routes,
)
from nex_oa.project_entitlements import (
    OaProjectAuthorizationDecisionService,
    build_project_grant_repository_for_runtime,
    register_project_entitlement_routes,
)
from nex_oa.project_historical_authorization import (
    OaHistoricalProjectAuthorizationDecisionService,
    register_project_historical_authorization_routes,
)
from nex_oa.service_auth import build_oa_local_service_token_admission
from nex_oa.service_principal_api import register_service_principal_routes
from nex_oa.service_principal_repository import (
    build_service_principal_repository_for_runtime,
)
from nex_oa.service_principal_service import OaServicePrincipalService
from nex_oa.sessions import (
    build_oa_session_registry_for_runtime,
    register_user_session_routes,
)
from nex_oa.signed_token_api import register_signed_token_routes
from nex_oa.signed_token_repository import build_signed_token_repository_for_runtime
from nex_oa.signing_key_service import OaSigningKeyService
from nex_oa.subject_verification import (
    OaHumanSubjectVerifier,
    register_subject_verification_routes,
)
from nex_oa.subjects import (
    build_subject_registry_for_runtime,
    register_subject_registry_routes,
)
from nex_oa.tenant_administration import (
    OaTenantAdministrationService,
    register_tenant_administration_routes,
)
from nex_oa.tenant_administration_repository import (
    bind_tenant_administration_session_registry,
    build_tenant_administration_repository_for_runtime,
)
from nex_oa.tenant_authorization_administration import (
    OaTenantAuthorizationAdministrationService,
    register_tenant_authorization_administration_routes,
)
from nex_oa.tenant_user_administration import (
    OaTenantUserAdministrationService,
    register_tenant_user_administration_routes,
)
from nex_oa.tenant_user_administration_repository import (
    build_tenant_user_administration_repository_for_runtime,
)
from nex_oa.token_exchange_service import (
    OaClientCredentialTokenExchangeService,
    service_token_exchange_profile_for_environment,
)
from nex_oa.token_signing import build_oa_signing_provider
from nex_oa.token_validation_service import OaSignedTokenValidationService
from nex_oa.trace_projection import (
    RepositoryOaTraceProjectionSource,
    register_oa_trace_projection_routes,
)
from nex_oa.user_login import OaUserLoginService, register_user_login_routes

SERVICE_SPEC = SERVICE_SPECS["nex-oa"]
app = build_service_app(SERVICE_SPEC, include_oa_mock_auth_routes=False)
SERVICE_PERSISTENCE = attach_service_persistence_runtime(app, SERVICE_SPEC)
AUTH_EVENT_REPOSITORY = build_auth_event_repository_for_runtime(SERVICE_PERSISTENCE)
SUBJECT_REGISTRY = build_subject_registry_for_runtime(SERVICE_PERSISTENCE)
TENANT_MEMBERSHIP_REGISTRY = build_tenant_membership_registry_for_runtime(
    SERVICE_PERSISTENCE,
    subject_registry=SUBJECT_REGISTRY,
)
LOCAL_CREDENTIAL_REGISTRY = build_credential_registry_for_runtime(
    SERVICE_PERSISTENCE,
    subject_registry=SUBJECT_REGISTRY,
)
EMPLOYEE_BATCH_RESOLVER = OaEmployeeBatchResolver(
    credential_registry=LOCAL_CREDENTIAL_REGISTRY,
    membership_registry=TENANT_MEMBERSHIP_REGISTRY,
)
SUBJECT_VERIFIER = OaHumanSubjectVerifier(
    subject_registry=SUBJECT_REGISTRY,
    membership_registry=TENANT_MEMBERSHIP_REGISTRY,
)
AUTHORIZATION_REPOSITORY = build_authorization_repository_for_runtime(
    SERVICE_PERSISTENCE
)
TENANT_ADMINISTRATION_REPOSITORY = build_tenant_administration_repository_for_runtime(
    SERVICE_PERSISTENCE,
    subject_registry=SUBJECT_REGISTRY,
    membership_registry=TENANT_MEMBERSHIP_REGISTRY,
    authorization_repository=AUTHORIZATION_REPOSITORY,
)
TENANT_ADMINISTRATION_SERVICE = OaTenantAdministrationService(
    TENANT_ADMINISTRATION_REPOSITORY
)
AUTHORIZATION_RESOLVER = OaEffectiveAuthorizationResolver(
    repository=AUTHORIZATION_REPOSITORY,
    platform_grant_source=TENANT_ADMINISTRATION_REPOSITORY,
)
PROJECT_GRANT_REPOSITORY = build_project_grant_repository_for_runtime(
    SERVICE_PERSISTENCE
)
USER_SESSION_REGISTRY = build_oa_session_registry_for_runtime(
    SERVICE_PERSISTENCE,
    membership_registry=TENANT_MEMBERSHIP_REGISTRY,
    authorization_resolver=AUTHORIZATION_RESOLVER,
)
bind_tenant_administration_session_registry(
    TENANT_ADMINISTRATION_REPOSITORY, USER_SESSION_REGISTRY
)
bind_authorization_session_registry(AUTHORIZATION_REPOSITORY, USER_SESSION_REGISTRY)
TENANT_USER_ADMINISTRATION_REPOSITORY = (
    build_tenant_user_administration_repository_for_runtime(
        SERVICE_PERSISTENCE,
        subject_registry=SUBJECT_REGISTRY,
        membership_registry=TENANT_MEMBERSHIP_REGISTRY,
        credential_registry=LOCAL_CREDENTIAL_REGISTRY,
        session_registry=USER_SESSION_REGISTRY,
        authorization_repository=AUTHORIZATION_REPOSITORY,
        auth_event_repository=AUTH_EVENT_REPOSITORY,
    )
)
EMPLOYEE_CANDIDATE_RESOLVER = OaEmployeeCandidateResolver(
    repository=TENANT_USER_ADMINISTRATION_REPOSITORY
)
TENANT_USER_ADMINISTRATION_SERVICE = OaTenantUserAdministrationService(
    repository=TENANT_USER_ADMINISTRATION_REPOSITORY,
    auth_event_repository=AUTH_EVENT_REPOSITORY,
)
AUTHORIZATION_SERVICE = OaAuthorizationService(
    repository=AUTHORIZATION_REPOSITORY,
    resolver=AUTHORIZATION_RESOLVER,
    membership_registry=TENANT_MEMBERSHIP_REGISTRY,
    project_grant_repository=PROJECT_GRANT_REPOSITORY,
)
TENANT_AUTHORIZATION_ADMINISTRATION_SERVICE = (
    OaTenantAuthorizationAdministrationService(
        authorization_service=AUTHORIZATION_SERVICE,
        authorization_repository=AUTHORIZATION_REPOSITORY,
        membership_registry=TENANT_MEMBERSHIP_REGISTRY,
    )
)
PROJECT_ENTITLEMENT_INBOX = build_project_entitlement_inbox_for_runtime(
    SERVICE_PERSISTENCE
)
PROJECT_ENTITLEMENT_HISTORY_REPOSITORY = (
    build_project_entitlement_history_repository_for_runtime(
        SERVICE_PERSISTENCE,
        inbox=PROJECT_ENTITLEMENT_INBOX,
    )
)
PROJECT_AUTHORIZATION_SERVICE = OaProjectAuthorizationDecisionService(
    repository=PROJECT_GRANT_REPOSITORY,
    authorization_source=AUTHORIZATION_SERVICE,
)
PROJECT_HISTORICAL_AUTHORIZATION_SERVICE = (
    OaHistoricalProjectAuthorizationDecisionService(
        authorization_source=AUTHORIZATION_SERVICE,
        entitlement_history=PROJECT_ENTITLEMENT_HISTORY_REPOSITORY,
    )
)
CREDENTIAL_SECURITY_REPOSITORY = build_credential_security_repository_for_runtime(
    SERVICE_PERSISTENCE,
    credential_registry=LOCAL_CREDENTIAL_REGISTRY,
    session_registry=USER_SESSION_REGISTRY,
)
USER_LOGIN_SERVICE = OaUserLoginService(
    credential_registry=LOCAL_CREDENTIAL_REGISTRY,
    session_registry=USER_SESSION_REGISTRY,
)
FEDERATED_IDENTITY_REPOSITORY = build_federated_identity_repository_for_runtime(
    SERVICE_PERSISTENCE
)
FEDERATED_LOGIN_SERVICE = OaFederatedLoginService(
    repository=FEDERATED_IDENTITY_REPOSITORY,
    session_issuer=USER_SESSION_REGISTRY,
    verifier_provider=CachingOidcVerifierProvider(HttpOidcDocumentSource()),
)
IDENTITY_LIFECYCLE_REPOSITORY = build_identity_lifecycle_repository_for_runtime(
    SERVICE_PERSISTENCE,
    subject_registry=SUBJECT_REGISTRY,
    membership_registry=TENANT_MEMBERSHIP_REGISTRY,
    session_registry=USER_SESSION_REGISTRY,
)
IDENTITY_LIFECYCLE_SERVICE = OaIdentityLifecycleService(
    subject_registry=SUBJECT_REGISTRY,
    membership_registry=TENANT_MEMBERSHIP_REGISTRY,
    repository=IDENTITY_LIFECYCLE_REPOSITORY,
)
SERVICE_PRINCIPAL_REPOSITORY = build_service_principal_repository_for_runtime(
    SERVICE_PERSISTENCE
)
SERVICE_PRINCIPAL_SERVICE = OaServicePrincipalService(
    repository=SERVICE_PRINCIPAL_REPOSITORY
)
SIGNED_TOKEN_REPOSITORY = build_signed_token_repository_for_runtime(SERVICE_PERSISTENCE)
SIGNING_KEY_SERVICE = OaSigningKeyService(
    repository=SIGNED_TOKEN_REPOSITORY,
)
TOKEN_SIGNING_PROVIDER = build_oa_signing_provider()
SERVICE_TOKEN_EXCHANGE_PROFILE = service_token_exchange_profile_for_environment(
    os.environ
)
TOKEN_EXCHANGE_SERVICE = OaClientCredentialTokenExchangeService(
    principal_service=SERVICE_PRINCIPAL_SERVICE,
    signing_key_service=SIGNING_KEY_SERVICE,
    signing_provider=TOKEN_SIGNING_PROVIDER,
    token_profile_name=SERVICE_TOKEN_EXCHANGE_PROFILE.name,
)
TOKEN_VALIDATION_SERVICE = OaSignedTokenValidationService(
    signing_key_service=SIGNING_KEY_SERVICE,
    principal_service=SERVICE_PRINCIPAL_SERVICE,
    accepted_service_token_profiles=(SERVICE_TOKEN_EXCHANGE_PROFILE.name,),
)
SERVICE_TOKEN_ADMISSION = build_oa_local_service_token_admission(
    signing_key_service=SIGNING_KEY_SERVICE,
    validation_service=TOKEN_VALIDATION_SERVICE,
)
app.state.service_token_admission = SERVICE_TOKEN_ADMISSION
register_service_token_admission_routes(app, spec=SERVICE_SPEC)
SERVICE_PRINCIPAL_AUDIT_EMITTER = operational_event_emitter_from_app(
    app,
    service_id="nex-oa",
    store=SERVICE_PERSISTENCE.operational_event_store,
)
OA_TRACE_PROJECTION_SOURCE = RepositoryOaTraceProjectionSource(
    AUTH_EVENT_REPOSITORY,
    SERVICE_PERSISTENCE.operational_event_store,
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
register_subject_registry_routes(app, registry=SUBJECT_REGISTRY)
register_identity_auth_boundary_routes(app)
register_local_credential_routes(app, registry=LOCAL_CREDENTIAL_REGISTRY)
register_credential_security_routes(
    app,
    repository=CREDENTIAL_SECURITY_REPOSITORY,
    auth_event_repository=AUTH_EVENT_REPOSITORY,
)
register_identity_membership_routes(
    app,
    registry=TENANT_MEMBERSHIP_REGISTRY,
    effective_candidate_source=AUTHORIZATION_SERVICE,
)
register_employee_batch_resolution_routes(app, resolver=EMPLOYEE_BATCH_RESOLVER)
register_employee_candidate_resolution_routes(
    app, resolver=EMPLOYEE_CANDIDATE_RESOLVER
)
register_subject_verification_routes(app, verifier=SUBJECT_VERIFIER)
register_authorization_routes(app, service=AUTHORIZATION_SERVICE)
register_tenant_authorization_administration_routes(
    app, service=TENANT_AUTHORIZATION_ADMINISTRATION_SERVICE
)
register_tenant_administration_routes(app, service=TENANT_ADMINISTRATION_SERVICE)
register_tenant_user_administration_routes(
    app, service=TENANT_USER_ADMINISTRATION_SERVICE
)
register_project_entitlement_routes(app, service=PROJECT_AUTHORIZATION_SERVICE)
register_project_historical_authorization_routes(
    app, service=PROJECT_HISTORICAL_AUTHORIZATION_SERVICE
)
register_project_entitlement_sync_routes(
    app,
    inbox=PROJECT_ENTITLEMENT_INBOX,
    repository=PROJECT_GRANT_REPOSITORY,
)
register_identity_lifecycle_routes(app, service=IDENTITY_LIFECYCLE_SERVICE)
register_service_principal_routes(
    app,
    service=SERVICE_PRINCIPAL_SERVICE,
    audit_emitter=SERVICE_PRINCIPAL_AUDIT_EMITTER,
)
register_signed_token_routes(
    app,
    token_exchange_service=TOKEN_EXCHANGE_SERVICE,
    validation_service=TOKEN_VALIDATION_SERVICE,
    signing_key_service=SIGNING_KEY_SERVICE,
    audit_emitter=SERVICE_PRINCIPAL_AUDIT_EMITTER,
    auth_event_repository=AUTH_EVENT_REPOSITORY,
)
register_user_session_routes(
    app,
    registry=USER_SESSION_REGISTRY,
    auth_event_repository=AUTH_EVENT_REPOSITORY,
)
register_user_login_routes(
    app,
    service=USER_LOGIN_SERVICE,
    auth_event_repository=AUTH_EVENT_REPOSITORY,
)
register_federated_login_routes(
    app,
    service=FEDERATED_LOGIN_SERVICE,
    auth_event_repository=AUTH_EVENT_REPOSITORY,
)
register_auth_event_routes(app, repository=AUTH_EVENT_REPOSITORY)
register_session_credential_delivery_boundary_routes(app)
register_user_bootstrap_login_boundary_routes(app)
register_oa_trace_projection_routes(app, source=OA_TRACE_PROJECTION_SOURCE)
