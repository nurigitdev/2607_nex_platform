from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/deployment/run_mybee_w80_ca00q1_product_provisioning.py"
SPEC = importlib.util.spec_from_file_location("w80_ca00q1_product_provisioning", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
runner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runner)


def test_source_admission_freezes_product_provisioning_boundary() -> None:
    result = runner.run_product_provisioning({}, execute=False)

    assert result["status"] == "SOURCE_ADMITTED"
    assert result["slice"] == "W80-CA00Q.1"
    assert result["actual_test_postgres_required"] is True
    assert result["actual_compose_required"] is True
    assert result["actual_playwright_required"] is True
    assert result["remote_provider_required"] is False
    assert result["direct_business_database_writes_admissible"] is False
    assert result["profile_driven"] is True
    assert result["profile_schema_version"] == "mybee_product_live_profile.v2"
    assert result["reconciled_by"] == "W80-CA00U.3"
    assert result["platform_admin_bootstrap_boundary"] == "PROTECTED_OA_API"
    assert result["product_scenario_residue"] == []

    browser_source = (
        ROOT
        / "apps/nex-ae-web/scripts/runMyBeeW80Ca00Q1ProductProvisioning.mjs"
    ).read_text(encoding="utf-8")
    assert "NEX_MYBEE_W80_CA00Q1_EFFECTIVE_DATE" in browser_source
    assert "company.effective_from" in browser_source
    assert "value.scenarios?.project?.start_date" not in browser_source


def test_source_admission_rejects_missing_runner_and_package_command(
    tmp_path: Path,
) -> None:
    (tmp_path / "apps/nex-ae-web/scripts").mkdir(parents=True)
    (tmp_path / "scripts/deployment").mkdir(parents=True)
    (tmp_path / "contracts/schemas/common").mkdir(parents=True)

    with pytest.raises(runner.ProductProvisioningJourneyError) as missing:
        runner._source_admission(tmp_path)
    assert "source artifacts are missing" in str(missing.value)

    for relative in (
        "apps/nex-ae-web/scripts/runMyBeeW80Ca00Q1ProductProvisioning.mjs",
        "scripts/deployment/mybee_product_live_journey.py",
        "contracts/schemas/common/mybee_product_live_profile.v2.schema.json",
    ):
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n", encoding="utf-8")
    (tmp_path / "apps/nex-ae-web/package.json").write_text(
        json.dumps({"scripts": {}}), encoding="utf-8"
    )

    with pytest.raises(runner.ProductProvisioningJourneyError) as command:
        runner._source_admission(tmp_path)
    assert "Playwright command is not registered" in str(command.value)


def test_actor_lookup_and_provision_receipt_are_fail_closed_and_redacted() -> None:
    profile = {"actors": [{"alias": "requester", "employee_id": "EMP-1"}]}

    assert runner._actor(profile, "requester")["employee_id"] == "EMP-1"
    with pytest.raises(runner.ProductProvisioningJourneyError):
        runner._actor(profile, "missing")

    receipt = runner._redacted_provision_receipt(
        {
            "status": "PASS",
            "authority": {"requester": ["scope"]},
            "users": [{"subject_id": "EMP-1"}],
            "organization_count": 2,
        }
    )
    assert receipt == {"status": "PASS", "organization_count": 2}


def test_service_token_requests_required_oa_bootstrap_and_admin_scopes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    observed = {}

    def exchange(*_args, **kwargs):
        observed.update(kwargs["body"])
        return 200, {"access_token": "signed-token"}

    monkeypatch.setattr(runner.installed, "_https_json", exchange)
    materials = {
        "nex-ae-api": SimpleNamespace(
            credential_id="credential-id", client_secret="client-secret"
        )
    }

    token = runner._issue_service_token(
        runtime_dir=tmp_path, materials=materials, audience="nex-oa"
    )

    assert token == "signed-token"
    assert observed["audience"] == "nex-oa"
    assert observed["scope"].split() == [
        "service:call",
        "identity:bootstrap:write",
        "tenant:identity:admin",
    ]


def test_platform_administrator_bootstrap_uses_public_oa_routes_and_exact_replay(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls = []

    def request(_host, path, **kwargs):
        calls.append((path, kwargs))
        response = {
            "operation": path.rsplit("/", 1)[-1],
            "tenant_id": "platform-home",
            "subject_id": "platform-admin",
            "request_id": f"request-{len(calls)}",
            "trace_id": f"trace-{len(calls)}",
        }
        return 200, response

    monkeypatch.setattr(runner.installed, "_https_json", request)

    result = runner._bootstrap_platform_administrator(
        runtime_dir=tmp_path,
        token="signed-token",
        tenant_id="platform-home",
        subject_id="platform-admin",
        employee_id="platform-admin",
        display_name="Platform Admin",
        password="protected-password",
        command_id="bootstrap-command",
    )

    assert [path for path, _kwargs in calls] == [
        "/internal/v1/auth/local-credentials/ensure",
        "/internal/v1/auth/local-credentials/ensure",
        "/internal/v1/identity/memberships/ensure",
        "/internal/v1/identity/memberships/ensure",
        "/internal/v1/admin/platform-grants/bootstrap",
        "/internal/v1/admin/platform-grants/bootstrap",
    ]
    assert all(
        kwargs["headers"]["Authorization"] == "Bearer signed-token"
        for _path, kwargs in calls
    )
    assert result["replay_verified"] is True
    assert result["bootstrap_receipt_hash"].startswith("sha256:")
    assert "protected-password" not in json.dumps(result)
    assert "signed-token" not in json.dumps(result)


def test_platform_administrator_bootstrap_rejects_http_or_replay_drift(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    responses = iter(
        (
            (200, {"state": "ACTIVE"}),
            (200, {"state": "DISABLED"}),
        )
    )
    monkeypatch.setattr(
        runner.installed, "_https_json", lambda *_a, **_k: next(responses)
    )

    with pytest.raises(runner.ProductProvisioningJourneyError) as caught:
        runner._bootstrap_platform_administrator(
            runtime_dir=tmp_path,
            token="signed-token",
            tenant_id="platform-home",
            subject_id="platform-admin",
            employee_id="platform-admin",
            display_name="Platform Admin",
            password="protected-password",
            command_id="bootstrap-command",
        )
    assert "bootstrap drifted" in str(caught.value)
    assert '"changed_paths": ["$.state"]' in str(caught.value)
    assert '"payload_values_included": false' in str(caught.value)


def test_oa_bootstrap_drift_diagnostic_only_exposes_status_code_and_paths() -> None:
    diagnostic = runner._oa_bootstrap_drift_diagnostic(
        first_status=401,
        replay_status=200,
        first={
            "error_code": "TOKEN_SCOPE_MISSING",
            "detail": "sensitive first detail",
            "nested": {"secret": "first-secret"},
        },
        replay={
            "error_code": "TOKEN_SCOPE_ACCEPTED",
            "detail": "sensitive replay detail",
            "nested": {"secret": "replay-secret"},
        },
    )

    assert diagnostic == {
        "first_status": 401,
        "replay_status": 200,
        "first_error_code": "TOKEN_SCOPE_MISSING",
        "replay_error_code": "TOKEN_SCOPE_ACCEPTED",
        "changed_paths": ["$.detail", "$.error_code", "$.nested.secret"],
        "payload_values_included": False,
    }
    assert "sensitive" not in json.dumps(diagnostic)
    assert "first-secret" not in json.dumps(diagnostic)


def test_stable_oa_projection_removes_transport_identity_and_requires_object() -> None:
    assert runner._stable_oa_response_projection(
        {
            "request_id": "request-1",
            "trace_id": "trace-1",
            "nested": {"value": 1, "request_id": "request-2"},
            "items": [{"trace_id": "trace-2", "value": 2}],
        }
    ) == {"items": [{"value": 2}], "nested": {"value": 1}}

    with pytest.raises(runner.ProductProvisioningJourneyError):
        runner._stable_oa_response_projection({}.get("missing", []))


def test_credential_activation_accepts_trace_drift_and_exact_semantic_replay(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    common = {
        "response_schema_version": "oa_tenant_user_administration.v1",
        "operation": "INITIAL_CREDENTIAL_ACTIVATE",
        "command_id": "ca00q1:profile:credential:requester",
        "tenant_id": "VO00",
        "subject_id": "EMP-1",
        "employee_id": "EMP-1",
        "credential_id": "credential-1",
        "credential_status": "ACTIVE",
        "bootstrap_ref_hash": "sha256:" + "a" * 64,
        "secret_included": False,
    }
    responses = iter(
        (
            (200, {**common, "replay": False, "request_id": "request-1"}),
            (200, {**common, "replay": False, "request_id": "request-2"}),
        )
    )
    monkeypatch.setattr(
        runner.installed, "_https_json", lambda *_a, **_k: next(responses)
    )

    result = runner._activate_credential(
        runtime_dir=tmp_path,
        token="signed-token",
        tenant_id="VO00",
        actor_subject_id="ADMIN-1",
        subject_id="EMP-1",
        employee_id="EMP-1",
        profile_id="profile",
        actor_alias="requester",
        password="protected-password",
    )

    assert result["credential_status"] == "ACTIVE"
    assert result["replay"] is True
    assert "signed-token" not in json.dumps(result)
    assert "protected-password" not in json.dumps(result)


@pytest.mark.parametrize(
    ("first_replay", "second_replay", "drift"),
    ((True, False, False), (False, True, False), (False, False, True)),
)
def test_credential_activation_rejects_invalid_replay(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    first_replay: bool,
    second_replay: bool,
    drift: bool,
) -> None:
    first = {
        "response_schema_version": "oa.v1",
        "operation": "INITIAL_CREDENTIAL_ACTIVATE",
        "command_id": "command",
        "tenant_id": "VO00",
        "subject_id": "EMP-1",
        "employee_id": "EMP-1",
        "credential_id": "credential-1",
        "credential_status": "ACTIVE",
        "bootstrap_ref_hash": "sha256:" + "a" * 64,
        "replay": first_replay,
        "secret_included": False,
    }
    second = {
        **first,
        "credential_id": "credential-2" if drift else "credential-1",
        "replay": second_replay,
    }
    responses = iter(((200, first), (200, second)))
    monkeypatch.setattr(
        runner.installed, "_https_json", lambda *_a, **_k: next(responses)
    )

    with pytest.raises(runner.ProductProvisioningJourneyError) as caught:
        runner._activate_credential(
            runtime_dir=tmp_path,
            token="token",
            tenant_id="VO00",
            actor_subject_id="ADMIN-1",
            subject_id="EMP-1",
            employee_id="EMP-1",
            profile_id="profile",
            actor_alias="requester",
            password="password-value",
        )
    assert "replay" in str(caught.value)


def test_browser_runner_rejects_invalid_and_failed_receipts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        runner.subprocess,
        "run",
        lambda *_a, **_k: SimpleNamespace(
            stdout="not-json\n", stderr="browser failed", returncode=1
        ),
    )
    with pytest.raises(runner.ProductProvisioningJourneyError) as invalid:
        runner._run_browser({}, phase="platform")
    assert "output is invalid" in str(invalid.value)

    monkeypatch.setattr(
        runner.subprocess,
        "run",
        lambda *_a, **_k: SimpleNamespace(
            stdout=json.dumps({"status": "FAIL"}) + "\n",
            stderr="",
            returncode=1,
        ),
    )
    with pytest.raises(runner.ProductProvisioningJourneyError) as failed:
        runner._run_browser({}, phase="platform")
    assert "Playwright failed" in str(failed.value)


def test_browser_receipt_requires_matching_phase() -> None:
    runner._require_pass({"status": "PASS", "phase": "verify"}, "verify")

    with pytest.raises(runner.ProductProvisioningJourneyError):
        runner._require_pass({"status": "PASS", "phase": "platform"}, "verify")


def test_database_evidence_requires_complete_authoritative_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    values = {
        "oa_subjects": 3,
        "oa_tenant_memberships": 3,
        "oa_local_credentials": 3,
        "oa_auth_events": 3,
        "oa_pii": 0,
        "eos_tenant_business_foundation": 1,
        "eos_legal_entity": 1,
        "eos_org_unit": 2,
        "eos_org_membership": 3,
        "eos_position": 2,
        "eos_position_assignment": 2,
        "eos_employee_profile": 3,
    }

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def scalar(self, statement, _params):
            sql = str(statement)
            if "metadata::text" in sql:
                return values["oa_pii"]
            for table, value in values.items():
                if table in sql:
                    return value
            raise AssertionError(sql)

    class Engine:
        def connect(self):
            return Connection()

        def dispose(self):
            return None

    monkeypatch.setattr(runner, "create_engine", lambda *_a, **_k: Engine())

    result = runner._database_evidence(
        {"nex-oa": "postgresql://oa", "nex-eos": "postgresql://eos"},
        tenant_id="VO00",
        expected_actor_count=3,
        expected_org_count=2,
    )

    assert all(result["checks"].values())
    assert result["evidence_hash"].startswith("sha256:")
    assert result["secret_included"] is False
    assert result["contact_values_included"] is False


def test_post_restart_checks_separate_stable_state_from_growing_login_audit() -> None:
    initial = {
        "counts": {
            "oa": {
                "subjects": 2,
                "memberships": 2,
                "credentials": 2,
                "login_events": 3,
            },
            "eos": {"foundations": 1, "org_units": 2},
        }
    }
    recovered = {
        "counts": {
            "oa": {
                "subjects": 2,
                "memberships": 2,
                "credentials": 2,
                "login_events": 5,
            },
            "eos": {"foundations": 1, "org_units": 2},
        },
        "checks": {"identity": True, "organization": True},
    }

    checks = runner._post_restart_checks(
        initial=initial,
        recovered=recovered,
        authenticated_actor_count=2,
        expected_actor_count=2,
        checkpoint_replay=True,
    )

    assert all(checks.values())
    recovered["counts"]["oa"]["credentials"] = 3
    assert runner._post_restart_checks(
        initial=initial,
        recovered=recovered,
        authenticated_actor_count=2,
        expected_actor_count=2,
        checkpoint_replay=True,
    )["identity_state_stable"] is False


def test_javascript_runner_is_profile_driven_and_contains_no_business_fixture() -> None:
    source = (
        ROOT / "apps/nex-ae-web/scripts/runMyBeeW80Ca00Q1ProductProvisioning.mjs"
    ).read_text(encoding="utf-8")

    assert "NEX_MYBEE_LIVE_PROFILE_FILE" in source
    assert "NEX_MYBEE_LIVE_INITIAL_PASSWORD_FILE" in source
    assert "business-foundations" in source
    assert "employee-directory" in source
    assert 'foundation.body?.state !== "FOUNDATION_READY"' in source
    assert "foundation.body?.result?.state" not in source
    assert 'new Date(`${date}T00:00:00Z`)' in source
    assert source.count("effective_from: organizationEffectiveFrom") == 3
    assert 'getByRole("button", { name: "새로고침", exact: true })' in source
    assert 'getByRole("region", { name: "Tenant 조직도" })' in source
    assert "02-tenant-product-provisioning-failed.png" in source
    for forbidden in (
        "누리보이스",
        "조송만",
        "42030017",
        "TEST_MYBEE_001",
        "VO00",
    ):
        assert forbidden not in source


def test_installed_runner_explicitly_admits_live_journey_raw_evidence() -> None:
    source = SCRIPT.read_text(encoding="utf-8")

    assert '"NEX_DIAGNOSTIC_EVIDENCE_MODE": "LIVE_JOURNEY"' in source
    assert '"NEX_DIAGNOSTIC_EVIDENCE_INCLUDE_RAW": "true"' in source
    assert "*installed.CURRENT_DOMAIN_PROCESSES" in source
