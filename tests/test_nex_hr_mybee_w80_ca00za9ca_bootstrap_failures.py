from __future__ import annotations

import importlib

import pytest
from nex_hr.persistence import (
    HR_REQUIRED_MIGRATIONS,
    HrPersistenceError,
    build_hr_persistence_runtime,
)
from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker

ENV = {
    "NEX_PROFILE": "test",
    "NEX_HR_DATABASE_URL": "postgresql://nex_hr_user:component-secret@127.0.0.1/nex_hr_test",
}


def test_runtime_persistence_readiness_migration_inventory_and_secret_redaction():
    # Injected SQLite checks bootstrap wiring, not PostgreSQL SQL compatibility.
    engine = create_engine("sqlite:///:memory:")
    runtime = build_hr_persistence_runtime(
        environ=ENV,
        engine_factory=lambda *args, **kwargs: engine,
        session_factory_builder=sessionmaker,
    )
    try:
        projection = runtime.public_projection()
        assert projection["service_id"] == "nex-hr"
        assert "component-secret" not in str(projection)
        failed = runtime.migration_readiness()
        assert failed == {
            "name": "hr_migrations",
            "ok": False,
            "error_code": "HR_MIGRATION_READINESS_FAILED",
        }
        with engine.begin() as connection:
            connection.execute(
                text("CREATE TABLE schema_migrations (version TEXT PRIMARY KEY)")
            )
        missing = runtime.migration_readiness()
        assert missing["missing_versions"] == list(HR_REQUIRED_MIGRATIONS)
        with engine.begin() as connection:
            connection.execute(
                text("INSERT INTO schema_migrations(version) VALUES (:version)"),
                [{"version": value} for value in HR_REQUIRED_MIGRATIONS],
            )
        assert runtime.migration_readiness()["ok"] is True
        assert runtime.migration_readiness()["missing_versions"] == []
    finally:
        runtime.dispose()


def test_invalid_configuration_fails_before_engine_construction():
    calls = []
    with pytest.raises(HrPersistenceError):
        build_hr_persistence_runtime(
            environ={}, engine_factory=lambda *args, **kwargs: calls.append(args)
        )
    assert calls == []


@pytest.mark.parametrize("fail_after_engine", [False, True])
def test_failed_engine_or_session_initialization_disposes_only_created_engine(
    fail_after_engine, monkeypatch
):
    engine = create_engine("sqlite:///:memory:")
    disposed = []
    original = engine.dispose

    def dispose():
        disposed.append(True)
        original()

    def fail(*args, **kwargs):
        raise SQLAlchemyError("component connection failure")

    monkeypatch.setattr(engine, "dispose", dispose)
    with pytest.raises(HrPersistenceError, match="configuration is invalid"):
        build_hr_persistence_runtime(
            environ=ENV,
            engine_factory=(lambda *args, **kwargs: engine)
            if fail_after_engine
            else fail,
            session_factory_builder=fail,
        )
    assert len(disposed) == int(fail_after_engine)
    original()


def test_packaged_main_exports_hr_app_without_implicit_database_or_entitlement_activation(
    monkeypatch,
):
    monkeypatch.delenv("NEX_HR_DATABASE_URL", raising=False)
    monkeypatch.setenv("NEX_PROFILE", "local_mock")
    module = importlib.import_module("nex_hr.main")
    assert module.app.state.hr_settings.service_id == "nex-hr"
    assert module.app.state.hr_verified_approval_effect_service is None
    assert module.app.state.hr_component_compatibility_enabled is False
