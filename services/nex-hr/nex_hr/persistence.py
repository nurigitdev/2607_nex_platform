from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from typing import Any

from nex_runtime import (
    DatabaseConfigError,
    DatabasePoolSettings,
    DatabaseSettings,
    SqlAlchemyServiceLogStore,
    build_engine,
    build_session_factory,
    database_pool_settings,
    service_database_settings,
)
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from .approval_effects import SqlAlchemyApprovalEffectStore
from .attendance_events import SqlAlchemyAttendanceEventStore
from .attendance_projection import SqlAlchemyAttendanceProjectionSource
from .config import DATABASE_ENV, SERVICE_ID
from .daily_attendance import SqlAlchemyDailyEvidenceSource, SqlAlchemyDayRevisionStore
from .monthly_attendance import (
    SqlAlchemyMonthlyAttendanceEvidenceSource,
    SqlAlchemyMonthlyAttendanceStore,
)
from .work_authority import SqlAlchemyWorkAuthorityStore

HR_REQUIRED_MIGRATIONS = (
    "2700_hr_schema_migrations_baseline",
    "2701_hr_service_logs",
    "2702_hr_service_log_retention_history",
    "2703_hr_work_calendar_schedule",
    "2704_hr_attendance_event_admission",
    "2705_hr_leave_exception_effect",
    "2706_hr_attendance_day_revision",
    "2707_hr_attendance_period_close",
    "2708_hr_effect_source_authority",
    "2709_hr_leave_entitlement_authority",
    "2710_hr_leave_cancellation_contract",
    "2711_hr_leave_cancellation_day_binding",
)

EngineFactory = Callable[..., Engine]
SessionFactoryBuilder = Callable[[Engine], sessionmaker[Session]]


class HrPersistenceError(ValueError):
    pass


@dataclass(frozen=True)
class HrPersistenceRuntime:
    settings: DatabaseSettings
    api_pool_settings: DatabasePoolSettings
    engine: Engine
    session_factory: sessionmaker[Session]
    service_log_store: SqlAlchemyServiceLogStore
    work_authority_store: SqlAlchemyWorkAuthorityStore
    attendance_event_store: SqlAlchemyAttendanceEventStore
    approval_effect_store: SqlAlchemyApprovalEffectStore
    daily_evidence_source: SqlAlchemyDailyEvidenceSource
    day_revision_store: SqlAlchemyDayRevisionStore
    monthly_attendance_source: SqlAlchemyMonthlyAttendanceEvidenceSource
    monthly_attendance_store: SqlAlchemyMonthlyAttendanceStore
    attendance_projection_source: SqlAlchemyAttendanceProjectionSource

    def migration_readiness(self) -> dict[str, Any]:
        try:
            with self.session_factory() as session:
                rows = session.execute(text("SELECT version FROM schema_migrations")).all()
            applied = {str(row[0]) for row in rows}
        except SQLAlchemyError:
            return {
                "name": "hr_migrations",
                "ok": False,
                "error_code": "HR_MIGRATION_READINESS_FAILED",
            }
        missing = [item for item in HR_REQUIRED_MIGRATIONS if item not in applied]
        return {
            "name": "hr_migrations",
            "ok": not missing,
            "required_count": len(HR_REQUIRED_MIGRATIONS),
            "missing_versions": missing,
        }

    def public_projection(self) -> dict[str, Any]:
        return {
            "service_id": self.settings.service_id,
            "database_env": self.settings.database_env,
            "redacted_database_url": self.settings.redacted_database_url,
            "api_pool": asdict(self.api_pool_settings),
            "service_log_store": self.service_log_store.__class__.__name__,
        }

    def dispose(self) -> None:
        self.engine.dispose()


def build_hr_persistence_runtime(
    *,
    environ: Mapping[str, str],
    database_env: str = DATABASE_ENV,
    engine_factory: EngineFactory = build_engine,
    session_factory_builder: SessionFactoryBuilder = build_session_factory,
) -> HrPersistenceRuntime:
    engine: Engine | None = None
    try:
        settings = service_database_settings(
            service_id=SERVICE_ID,
            database_env=database_env,
            environ=environ,
        )
        pool = database_pool_settings(SERVICE_ID, workload="api", environ=environ)
        engine = engine_factory(settings.database_url, pool_settings=pool)
        sessions = session_factory_builder(engine)
    except (DatabaseConfigError, SQLAlchemyError) as exc:
        if engine is not None:
            engine.dispose()
        raise HrPersistenceError("NeX-HR persistence configuration is invalid") from exc
    return HrPersistenceRuntime(
        settings=settings,
        api_pool_settings=pool,
        engine=engine,
        session_factory=sessions,
        service_log_store=SqlAlchemyServiceLogStore(sessions),
        work_authority_store=SqlAlchemyWorkAuthorityStore(sessions),
        attendance_event_store=SqlAlchemyAttendanceEventStore(sessions),
        approval_effect_store=SqlAlchemyApprovalEffectStore(sessions),
        daily_evidence_source=SqlAlchemyDailyEvidenceSource(sessions),
        day_revision_store=SqlAlchemyDayRevisionStore(sessions),
        monthly_attendance_source=SqlAlchemyMonthlyAttendanceEvidenceSource(sessions),
        monthly_attendance_store=SqlAlchemyMonthlyAttendanceStore(sessions),
        attendance_projection_source=SqlAlchemyAttendanceProjectionSource(sessions),
    )
