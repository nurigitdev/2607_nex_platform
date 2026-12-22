from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/db"))

import run_migrations
from nex_hr.app import create_hr_app
from nex_hr.config import HrConfigurationError, load_hr_settings
from nex_hr.persistence import HR_REQUIRED_MIGRATIONS
from nex_runtime import SERVICE_SPECS
from nex_runtime.deployment_artifacts import build_current_deployment_artifact_catalog
from nex_runtime.deployment_entrypoints import build_current_packaged_runtime_manifest
from nex_runtime.service_endpoints import resolve_service_endpoint


def test_hr_identity_endpoint_and_package_are_canonical() -> None:
    spec = SERVICE_SPECS["nex-hr"]
    endpoint = resolve_service_endpoint("nex-hr", environ={})
    catalog = build_current_deployment_artifact_catalog()
    manifest = build_current_packaged_runtime_manifest(
        "local_mock", environ={}, python_executable="python"
    )

    assert spec.package_name == "nex_hr"
    assert spec.database_env == "NEX_HR_DATABASE_URL"
    assert spec.default_port == 8109
    assert endpoint.base_url == "http://127.0.0.1:8109"
    assert any(item.artifact_id == "nex-hr-runtime" for item in catalog.artifacts)
    hr_process = next(item for item in manifest.processes if item.process_id == "nex-hr-api")
    assert hr_process.owner == "nex-hr"
    assert hr_process.dependencies == ("nex-oa-api", "nex-eos-api", "nex-wc-api")


def test_hr_configuration_is_fail_closed() -> None:
    settings = load_hr_settings({})
    assert settings.public_projection() == {
        "service_id": "nex-hr",
        "profile": "local_mock",
        "version": "2.1.0-w80-ca00za2",
        "build_sha": "local",
        "database_env": "NEX_HR_DATABASE_URL",
    }
    with pytest.raises(HrConfigurationError, match="must be nex-hr"):
        load_hr_settings({"NEX_HR_SERVICE_ID": "nex-eos"})
    with pytest.raises(HrConfigurationError, match="unsupported HR runtime profile"):
        load_hr_settings({"NEX_PROFILE": "demo"})


def test_hr_api_is_live_but_not_ready_without_owner_database() -> None:
    app = create_hr_app(environ={})
    client = TestClient(app)

    assert client.get("/health").json()["health_status"] == "HEALTHY"
    readiness = client.get("/ready")
    assert readiness.status_code == 503
    assert readiness.json()["readiness_status"] == "NOT_READY"
    assert readiness.json()["checks"][0]["error_code"] == "DATABASE_URL_MISSING"
    assert client.get("/version").json()["contract_catalog_version"].startswith(
        "mybee-w80-ca00za"
    )


def test_hr_migration_chain_is_owned_and_admitted() -> None:
    migrations = run_migrations.load_migrations("nex-hr")
    dry_run = run_migrations.run_service_migrations(
        "nex-hr",
        database_url="postgresql://nex_hr_user:secret@localhost/nex_hr_test",
        dry_run=True,
        profile="test",
    )

    assert tuple(item.version for item in migrations) == HR_REQUIRED_MIGRATIONS
    assert dry_run.planned == HR_REQUIRED_MIGRATIONS
    assert run_migrations.service_database_env("nex-hr", profile="test") == (
        "NEX_HR_TEST_DATABASE_URL"
    )


def test_hr_oci_target_is_non_root_and_has_packaged_entrypoint() -> None:
    containerfile = (ROOT / "deployment/oci/python-service.Containerfile").read_text(
        encoding="utf-8"
    )
    assert "FROM python-source AS hr-runtime" in containerfile
    assert "USER 65532:65532" in containerfile
    assert "nex_hr.main:app" in containerfile
