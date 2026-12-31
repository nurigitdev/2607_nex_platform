from __future__ import annotations

import os
from collections.abc import Callable, Mapping
from typing import Any

from fastapi import FastAPI
from nex_runtime import (
    SERVICE_SPECS,
    build_service_app,
    build_service_token_admission_runtime,
    register_service_log_retention_routes,
)

from .approval_effect_api import register_approval_effect_routes
from .approval_effects import ApprovalEffectService
from .attendance_authority import AuthenticatedAttendanceCommands
from .attendance_event_api import register_attendance_event_routes
from .attendance_events import AttendanceEventService
from .attendance_projection import AttendanceProjectionService
from .attendance_projection_api import register_attendance_projection_routes
from .attendance_review import AuthenticatedAttendanceReview
from .config import HrSettings, load_hr_settings
from .daily_attendance import DailyAttendanceService, SignedWorkforceReceiptResolver
from .daily_attendance_api import register_daily_attendance_routes
from .leave_cancellation_basis import HrLeaveCancellationBasisSource
from .leave_cancellation_basis_api import (
    register_leave_cancellation_basis_routes,
    register_leave_cancellation_inspection_routes,
)
from .leave_cancellation_inspection import HrCancellationInspectionSource
from .leave_entitlement_api import register_leave_entitlement_routes
from .leave_entitlements import (
    HrLeaveEntitlementService,
    ManualHrEntitlementAuthoritySource,
)
from .monthly_attendance import MonthlyAttendanceService
from .monthly_attendance_api import register_monthly_attendance_routes
from .owner_authority_client import build_hr_owner_authority_client
from .payroll_attendance import AuthenticatedPayrollAttendanceReader
from .payroll_attendance_api import register_payroll_attendance_routes
from .payroll_attestation import build_signed_payroll_service
from .persistence import HrPersistenceRuntime, build_hr_persistence_runtime
from .readiness import HrRuntimeReadiness
from .setup_authority import AuthenticatedHrSetupCommands
from .verified_approval_effects import VerifiedHrApprovalEffectService
from .work_authority import WorkAuthorityService
from .work_authority_api import register_work_authority_routes

SERVICE_SPEC = SERVICE_SPECS["nex-hr"]
CONTRACT_CATALOG_VERSION = "mybee-w80-ca00za9i2a"
PersistenceBuilder = Callable[..., HrPersistenceRuntime]


def create_hr_app(
    *,
    environ: Mapping[str, str] | None = None,
    settings: HrSettings | None = None,
    persistence_builder: PersistenceBuilder = build_hr_persistence_runtime,
) -> FastAPI:
    env = dict(os.environ if environ is None else environ)
    resolved = settings or load_hr_settings(env)
    env.update(
        {
            "NEX_PROFILE": resolved.profile,
            "NEX_VERSION": resolved.version,
            "NEX_BUILD_SHA": resolved.build_sha,
        }
    )
    token_admission = build_service_token_admission_runtime(
        expected_audience=resolved.service_id,
        environ=env,
    )
    persistence = (
        persistence_builder(environ=env) if env.get(resolved.database_env) else None
    )
    readiness_checks: tuple[Callable[[], Mapping[str, Any]], ...] = (
        (persistence.migration_readiness,) if persistence is not None else ()
    )
    app = build_service_app(
        SERVICE_SPEC,
        readiness_checks=(*readiness_checks, lambda: HrRuntimeReadiness(app, env)()),
        include_oa_mock_auth_routes=False,
        service_token_admission=token_admission,
        environ=env,
        contract_catalog_version=CONTRACT_CATALOG_VERSION,
        description="NeX-HR attendance system-of-record service.",
    )
    app.state.hr_settings = resolved
    app.state.hr_owner_authority_client = build_hr_owner_authority_client(env)
    app.state.hr_service_token_admission = token_admission
    app.state.hr_persistence = persistence
    app.state.nex_persistence = persistence
    app.state.hr_work_authority_service = (
        WorkAuthorityService(persistence.work_authority_store)
        if persistence is not None
        else None
    )
    app.state.hr_attendance_event_service = (
        AttendanceEventService(persistence.attendance_event_store)
        if persistence is not None
        else None
    )
    app.state.hr_approval_effect_service = (
        ApprovalEffectService(
            persistence.approval_effect_store,
            app.state.hr_work_authority_service,
        )
        if persistence is not None
        else None
    )
    app.state.hr_verified_approval_effect_service = (
        VerifiedHrApprovalEffectService(app.state.hr_owner_authority_client,persistence.approval_effect_store,persistence.work_authority_store)
        if persistence is not None and app.state.hr_owner_authority_client is not None else None
    )
    app.state.hr_component_compatibility_enabled = False
    app.state.hr_leave_cancellation_basis_source = (
        HrLeaveCancellationBasisSource(persistence.session_factory)
        if persistence is not None else None
    )
    app.state.hr_leave_cancellation_inspection_source = (
        HrCancellationInspectionSource(persistence.session_factory, app.state.hr_owner_authority_client)
        if persistence is not None and app.state.hr_owner_authority_client is not None else None
    )
    app.state.hr_authenticated_setup_commands = (
        AuthenticatedHrSetupCommands(
            app.state.hr_owner_authority_client,
            app.state.hr_work_authority_service,
            app.state.hr_attendance_event_service,
        )
        if persistence is not None and app.state.hr_owner_authority_client is not None
        else None
    )
    app.state.hr_leave_entitlement_service = (
        HrLeaveEntitlementService(
            persistence.approval_effect_store,
            ManualHrEntitlementAuthoritySource(app.state.hr_owner_authority_client),
        )
        if persistence is not None and app.state.hr_owner_authority_client is not None else None
    )
    app.state.hr_daily_attendance_service = (
        DailyAttendanceService(
            persistence.daily_evidence_source,
            persistence.day_revision_store,
            SignedWorkforceReceiptResolver(),
        )
        if persistence is not None
        else None
    )
    app.state.hr_monthly_attendance_service = (
        MonthlyAttendanceService(
            persistence.monthly_attendance_source,
            persistence.monthly_attendance_store,
        )
        if persistence is not None
        else None
    )
    app.state.hr_payroll_attendance_reader = (
        AuthenticatedPayrollAttendanceReader(
            app.state.hr_owner_authority_client,
            persistence.monthly_attendance_store,
        )
        if persistence is not None and app.state.hr_owner_authority_client is not None
        else None
    )
    app.state.hr_signed_payroll_service = build_signed_payroll_service(env, app.state.hr_payroll_attendance_reader)
    register_payroll_attendance_routes(app)
    app.state.hr_authenticated_attendance_commands = (
        AuthenticatedAttendanceCommands(
            app.state.hr_owner_authority_client,
            app.state.hr_daily_attendance_service,
            app.state.hr_monthly_attendance_service,
        )
        if persistence is not None and app.state.hr_owner_authority_client is not None
        else None
    )
    app.state.hr_attendance_projection_service = (
        AttendanceProjectionService(persistence.attendance_projection_source)
        if persistence is not None
        else None
    )
    app.state.hr_authenticated_attendance_review = (
        AuthenticatedAttendanceReview(app.state.hr_owner_authority_client, app.state.hr_attendance_projection_service)
        if persistence is not None and app.state.hr_owner_authority_client is not None else None
    )
    register_work_authority_routes(app)
    register_attendance_event_routes(app)
    register_approval_effect_routes(app)
    register_leave_entitlement_routes(app)
    register_leave_cancellation_basis_routes(app)
    register_leave_cancellation_inspection_routes(app)
    register_daily_attendance_routes(app)
    register_monthly_attendance_routes(app)
    register_attendance_projection_routes(app)
    register_service_log_retention_routes(
        app,
        service_id=resolved.service_id,
        store=getattr(persistence, "service_log_store", None),
    )
    return app
