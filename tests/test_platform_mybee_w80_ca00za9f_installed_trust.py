"""DB-free orchestration tests; not installed Compose or signed-token evidence."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import run_mybee_w80_ca00za9f_installed_trust as runner
from nex_runtime.canonical_platform_trust import (
    CANONICAL_PLATFORM_OWNERS,
    CANONICAL_PLATFORM_SECRET_BINDINGS,
    CANONICAL_PLATFORM_TRUST_GRANTS,
)
from nex_runtime.demo_database import CURRENT_PLATFORM_DEVELOPMENT_DATABASE_TARGETS
from nex_runtime.openbao_provisioning import _validate_inventory


def test_test_database_identity_inventory_is_current_and_owner_scoped():
    targets = runner.current_test_databases()
    assert len(targets) == len(CURRENT_PLATFORM_DEVELOPMENT_DATABASE_TARGETS) == 9
    assert len({row[3] for row in targets}) == len(targets)
    assert next(row for row in targets if row[0] == "nex-hr") == (
        "nex-hr",
        "NEX_HR_DATABASE_URL",
        "NEX_HR_TEST_DATABASE_URL",
        "nex_hr_test",
        "nex_hr_user",
    )


def test_openbao_provisioning_uses_the_same_current_owner_inventory():
    assert (
        _validate_inventory(
            CANONICAL_PLATFORM_SECRET_BINDINGS, CANONICAL_PLATFORM_OWNERS
        )
        == CANONICAL_PLATFORM_OWNERS
    )


def test_secret_input_includes_real_hr_url_and_preserves_schema_options():
    urls = {
        target.service_id: f"postgresql://{target.expected_role_name}:unit@localhost/{target.expected_database_name}?options=-csearch_path%3Disolated"
        for target in CURRENT_PLATFORM_DEVELOPMENT_DATABASE_TARGETS
    }
    values = runner.installed._secret_values({}, urls=urls, object_credentials={})
    assert "host.docker.internal" in values["NEX_HR_DATABASE_URL"]
    assert "options=" in values["NEX_HR_DATABASE_URL"]
    assert "NEX_WC_TO_HR_SERVICE_TOKEN" not in values
    with pytest.raises(KeyError):
        runner.installed._secret_values(
            {},
            urls={k: v for k, v in urls.items() if k != "nex-hr"},
            object_credentials={},
        )


def test_source_only_invocation_cannot_contact_docker_or_databases(monkeypatch):
    monkeypatch.setattr(
        runner.administration,
        "_prepare_test_database_isolation",
        lambda *_a, **_kw: pytest.fail("unexpected database"),
    )
    assert runner.run_acceptance({}, execute=True)["status"] == "NOT_EXECUTED"
    assert (
        runner.run_acceptance({runner.EXECUTION_ENV: "1"})["status"] == "NOT_EXECUTED"
    )


@pytest.mark.parametrize("fail", [False, True])
def test_existing_runner_hooks_restart_scope_and_cleanup_are_reused(monkeypatch, fail):
    seen = {}
    isolation = {
        "targets": ("nine-scoped-targets",),
        "handles": ("scoped-handle",),
        "evidence": {"database_count": 9},
    }

    def prepare(env, **kwargs):
        seen["project"] = env["NEX_CANONICAL_PLATFORM_COMPOSE_PROJECT"]
        assert kwargs["test_databases"] == runner.current_test_databases()
        return env, isolation

    def execute(env, **kwargs):
        assert kwargs["database_profile"] == "test"
        assert kwargs["database_targets"] == isolation["targets"]
        assert kwargs["additional_services"] == ("nex-hr",)
        assert "nex-hr" in kwargs["restart_services"]
        assert set(runner.installed.CURRENT_DOMAIN_PROCESSES).issubset(
            kwargs["restart_services"]
        )
        if fail:
            raise RuntimeError("private-credential-material")
        assert kwargs["live_hook"]()["status"] == "PASS"
        assert kwargs["post_restart_hook"]()["status"] == "PASS"
        return {"status": "PASS"}

    monkeypatch.setattr(
        runner.administration, "_prepare_test_database_isolation", prepare
    )
    monkeypatch.setattr(
        runner.installed, "execute_canonical_platform_acceptance", execute
    )
    monkeypatch.setattr(
        runner, "verify_installed_owners", lambda values: {"status": "PASS"}
    )
    monkeypatch.setattr(
        runner,
        "verify_dependency_recovery",
        lambda values: {"readiness_recovered": True},
    )
    monkeypatch.setattr(
        runner.administration,
        "_drop_isolated_schemas",
        lambda handles: seen.update(cleaned=handles) or {"zero_residue": True},
    )
    monkeypatch.setattr(
        runner,
        "docker_residue",
        lambda project: {"zero_residue": project == seen["project"]},
    )
    result = runner.run_acceptance({runner.EXECUTION_ENV: "1"}, execute=True)
    assert result["status"] == ("FAIL" if fail else "PASS")
    assert result["cleanup"]["zero_residue"]
    assert seen["cleaned"] == isolation["handles"]
    assert "private-credential-material" not in json.dumps(result)


def test_migration_failure_removes_the_schema_that_was_already_created(monkeypatch):
    seen = {}

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, statement, *args):
            return SimpleNamespace(fetchone=lambda: ("nex_hr_test", "nex_hr_user"))

    monkeypatch.setattr(
        runner.administration.psycopg, "connect", lambda *_a, **_kw: Connection()
    )
    monkeypatch.setattr(
        runner.administration,
        "run_service_migrations",
        lambda *_a, **_kw: (_ for _ in ()).throw(RuntimeError("migration failed")),
    )
    monkeypatch.setattr(
        runner.administration,
        "_drop_isolated_schemas",
        lambda handles: seen.update(handles=tuple(handles)),
    )
    hr = next(row for row in runner.current_test_databases() if row[0] == "nex-hr")
    with pytest.raises(RuntimeError, match="migration failed"):
        runner.administration._prepare_test_database_isolation(
            {
                "NEX_HR_TEST_DATABASE_URL": "postgresql://nex_hr_user:unit@localhost/nex_hr_test"
            },
            test_databases=(hr,),
        )
    assert len(seen["handles"]) == 1 and seen["handles"][0]["schema_name"].startswith(
        "w80_ca00m9_"
    )


@pytest.mark.parametrize("project", ["../unsafe", "-invalid", "UPPER", "x" * 100])
def test_compose_project_selection_is_validated_before_subprocess(monkeypatch, project):
    monkeypatch.setattr(
        runner.installed.subprocess,
        "run",
        lambda *_a, **_kw: pytest.fail("unexpected Docker call"),
    )
    with pytest.raises(
        runner.installed.CanonicalPlatformInstalledAcceptanceError, match="project"
    ):
        runner.installed._compose(
            {"NEX_CANONICAL_PLATFORM_COMPOSE_PROJECT": project},
            root=Path.cwd(),
            arguments=("ps",),
        )


def test_docker_cleanup_evidence_checks_only_our_project(monkeypatch):
    calls = []
    monkeypatch.setattr(
        runner.subprocess,
        "run",
        lambda args, **kwargs: calls.append(args) or SimpleNamespace(stdout=""),
    )
    assert runner.docker_residue("hr-unit") == {
        "containers": 0,
        "volumes": 0,
        "networks": 0,
        "zero_residue": True,
    }
    assert len(calls) == 3
    assert all(
        command[-1] == "label=com.docker.compose.project=hr-unit" for command in calls
    )


@pytest.mark.parametrize("recover", [False, True])
def test_hr_restart_wait_is_bounded_and_requires_installed_signed_readiness(
    monkeypatch, recover
):
    clock = iter([0, 0, 1, 2])
    monkeypatch.setattr(runner.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(runner.time, "sleep", lambda _: None)
    responses = iter(
        [
            (200, {"readiness_status": "READY", "checks": []}),
            (
                200,
                {
                    "readiness_status": "READY",
                    "checks": [
                        {
                            "name": "hr_authenticated_owner_dependencies",
                            "ok": True,
                            "installed_runtime": recover,
                        }
                    ],
                },
            ),
        ]
    )
    monkeypatch.setattr(
        runner.installed, "_https_json", lambda *_a, **_kw: next(responses)
    )
    if recover:
        runner.wait_for_hr_readiness("ca", timeout_seconds=2)
    else:
        with pytest.raises(RuntimeError, match="HR_AUTHENTICATED_READINESS_TIMED_OUT"):
            runner.wait_for_hr_readiness("ca", timeout_seconds=2)


def test_installed_trust_probe_uses_exact_grants_and_no_business_seed(
    monkeypatch, tmp_path
):
    grants = {(g.owner, g.audience): g for g in CANONICAL_PLATFORM_TRUST_GRANTS}
    materials = {
        owner: SimpleNamespace(credential_id=owner, client_secret="unit-private-secret")
        for owner in ("nex-hr", "nex-eos", "nex-ae-api", "nex-wc")
    }
    issued = {}

    def request(host, path, **kwargs):
        if path.endswith("/service-token"):
            body = kwargs["body"]
            key = (body["credential_id"], body["audience"])
            grant = grants.get(key)
            if grant is None or set(body["scope"].split()) != set(grant.scopes):
                return 403, {}
            token = "unit-" + str(len(issued))
            issued[token] = grant
            return 200, {"access_token": token}
        if path == "/openapi.json":
            owner = next(k for k, v in runner.HOSTS.items() if v == host)
            return 200, {"paths": dict.fromkeys(runner.REQUIRED_ROUTES[owner])}
        if path == "/ready":
            return 200, {
                "readiness_status": "READY",
                "checks": [
                    {
                        "name": "hr_authenticated_owner_dependencies",
                        "ok": True,
                        "installed_runtime": True,
                    }
                ],
            }
        token = kwargs["headers"]["Authorization"].removeprefix("Bearer ")
        if token not in issued:
            return 401, {}
        grant = issued[token]
        return 200, {
            "service_id": grant.audience,
            "claim_status": "ACTIVE",
            "claims": {
                "service_id": grant.owner,
                "audience": grant.audience,
                "token_kind": "SIGNED",
                "introspection_status": "ACTIVE",
                "scopes": list(grant.scopes),
            },
        }

    monkeypatch.setattr(runner.installed, "_https_json", request)
    result = runner.verify_installed_owners(
        {"runtime_dir": tmp_path, "materials": materials}
    )
    assert result["status"] == "PASS" and len(result["signed_claims"]) == 4
    assert "unit-private-secret" not in json.dumps(result)
