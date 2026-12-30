"""DB-free builder/recovery orchestration, never a signed/installed PASS."""

import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest
import run_mybee_w80_ca00za9f_installed_trust as trust
import run_mybee_w80_ca00za9g_installed_product_entry as entry
import run_product_runtime_deployment_audit as deployment_audit
import yaml

from scripts.quality import (
    build_mybee_w80_ca00yb7_organization_read_artifacts as artifacts,
)
from scripts.quality import build_mybee_w80_ca00za9cc_read_admission as common
from scripts.quality import build_mybee_w80_ca00za9ea_read_admission as ea
from scripts.quality import build_mybee_w80_ca00za9ea_read_release as ea_release
from scripts.quality import build_mybee_w80_ca00za9g_read_admission as current
from scripts.quality import build_mybee_w80_ca00za9g_read_release as current_release
from scripts.quality import build_mybee_w80_ca00za9h2_read_admission as history_source
from scripts.quality import (
    build_mybee_w80_ca00za9h2_read_release as history_source_release,
)
from scripts.quality import (
    build_mybee_w80_ca00za9h3_read_admission as history_workforce,
)
from scripts.quality import (
    build_mybee_w80_ca00za9h3_read_release as history_workforce_release,
)


def test_historical_baseline_freeze_binds_git_bytes_and_refuses_rewrite(
    monkeypatch, tmp_path
):
    raw = json.dumps(
        {"openapi": "3.1.0", "paths": {"/unit": {"get": {"operationId": "UNIT.READ"}}}}
    ).encode()
    previous = {
        "openapi": {"path": "contracts/unit.openapi.yaml", "sha256": common._hash(raw)},
        "content_hash": "sha256:" + "1" * 64,
        "operations": [
            {
                "canonical_operation_id": "UNIT.READ",
                "openapi_operation_ref": "#/paths/~1unit/get",
            }
        ],
    }
    (tmp_path / "old.json").write_text(json.dumps(previous))
    commands = []

    def git(command, **kwargs):
        commands.append(command)
        assert kwargs["cwd"] == tmp_path
        return raw

    monkeypatch.setattr(common.subprocess, "check_output", git)
    arguments = {
        "root": tmp_path,
        "previous_path": Path("old.json"),
        "baseline_path": Path("baseline.json"),
        "source_revision": "immutable-unit",
    }
    common.freeze_baseline(**arguments)
    before = (tmp_path / "baseline.json").read_bytes()
    common.freeze_baseline(**arguments)
    assert commands[0] == ["git", "show", "immutable-unit:contracts/unit.openapi.yaml"]
    assert (tmp_path / "baseline.json").read_bytes() == before
    with pytest.raises(ValueError, match="Refusing"):
        common.freeze_baseline(**{**arguments, "source_revision": "changed-unit"})
    previous["openapi"]["sha256"] = "sha256:" + "0" * 64
    (tmp_path / "old.json").write_text(json.dumps(previous))
    with pytest.raises(ValueError, match="Historical source"):
        common.freeze_baseline(**arguments)


@pytest.mark.parametrize("status", ["SOURCE_ADMITTED", "PASS", "FAIL"])
def test_product_entry_cli_records_only_bounded_receipt(
    monkeypatch, tmp_path, capsys, status
):
    report = tmp_path / "receipt.json"
    loaded = []
    monkeypatch.setattr(
        entry.sys,
        "argv",
        [
            "unit",
            "--execute",
            "--env-file",
            str(tmp_path / "private.env"),
            "--report",
            str(report),
        ],
    )
    monkeypatch.setattr(entry, "load_env_file", loaded.append)
    monkeypatch.setattr(
        entry,
        "run_acceptance",
        lambda *a, **k: {"status": status, "secret_included": False},
    )
    assert entry.main() == (1 if status == "FAIL" else 0)
    assert json.loads(report.read_text())["status"] == status
    assert loaded == [tmp_path / "private.env"]
    assert status.lower() in capsys.readouterr().out


@pytest.mark.parametrize("mode", ["pass", "drift", "non-strict", "compile-error"])
def test_prior_read_builder_cli_preserves_immutable_and_strict_contract(
    monkeypatch, tmp_path, mode
):
    base = artifacts.base
    for name in (
        "ADMISSION",
        "D04_MANIFEST",
        "D12_MANIFEST",
        "PACK_VERSION",
        "ACTIVATION_OWNER",
    ):
        monkeypatch.setattr(base, name, getattr(base, name))
    monkeypatch.setattr(common, "ROOT", tmp_path)
    monkeypatch.setattr(common, "freeze_baseline", lambda: None)
    monkeypatch.setattr(common, "build_admission", lambda: {"unit": "contract"})
    monkeypatch.setattr(base, "_pack_manifest", lambda *a, **k: {"unit": k})
    monkeypatch.setattr(base, "_tool_catalog", lambda: {})
    monkeypatch.setattr(base, "_compile", lambda value: {})
    monkeypatch.setattr(
        base, "_verify", lambda *a: ["unit-invalid"] if mode == "compile-error" else []
    )
    monkeypatch.setattr(base, "OPENAPI_HASH_STRICT", mode != "non-strict")
    for relative in (
        common.ADMISSION,
        Path("domains/mybee/skills/d04_accounting/input"),
        Path("domains/mybee/skills/d12_project/input"),
    ):
        (tmp_path / relative).parent.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(common.sys, "argv", ["unit", "--write", "--freeze-baseline"])
    if mode in {"non-strict", "compile-error"}:
        with pytest.raises(ValueError, match="Strict|admission failed"):
            common.main()
    else:
        assert common.main() == 0
        monkeypatch.setattr(common.sys, "argv", ["unit"])
        if mode == "drift":
            (tmp_path / common.ADMISSION).write_text("{}")
            with pytest.raises(ValueError, match="drift"):
                common.main()
        else:
            assert common.main() == 0


@pytest.mark.parametrize(
    "mode,expected",
    [
        ("active-demo", "Demo runtime"),
        ("active-env", "Demo AE environment"),
        ("product-demo", "Demo boundary"),
        ("empty", "entrypoint is empty"),
        ("wrapper", "wrapper target drift"),
        ("transparent", "not transparent"),
        ("fixture", "fixture-like business input"),
        ("command", "canonical product entrypoint"),
        ("environment", "environment is unavailable"),
        ("executors", "executor profile is incomplete"),
        ("package-fixtures", "fixtures are packaged"),
        ("admission", "OCI active NEX_AE_PRODUCT_RUNTIME_ADMISSION_PATH"),
        ("historical", "historical Golden A"),
        ("registry", "registry must contain 1..64 entries"),
    ],
)
def test_current_deployment_audit_rejects_independent_residue_and_configuration_drift(
    tmp_path, mode, expected
):
    root = Path(__file__).resolve().parents[1]
    references = deployment_audit.validate_admitted_product_deployment(root)
    registry = references["NEX_AE_PRODUCT_CAPABILITY_REGISTRY_PATH"]
    for directory in ("deployment/locks", "deployment/environments"):
        shutil.copytree(root / directory, tmp_path / directory)
    for relative in dict.fromkeys(
        (
            *deployment_audit.ACTIVE_DEPLOYMENT_PATHS,
            *deployment_audit.CANONICAL_DEPLOYMENT_ENTRYPOINTS,
            *deployment_audit.LEGACY_DEPLOYMENT_WRAPPERS,
            *deployment_audit.PRODUCT_RUNTIME_PATHS,
            references["NEX_AE_PRODUCT_TOOL_CATALOG_PATH"],
        )
    ):
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((root / relative).read_bytes())
    assert (
        deployment_audit.audit_product_runtime_deployment(tmp_path)["status"] == "PASS"
    )
    relative, text = None, None
    if mode in {"active-demo", "active-env"}:
        relative = deployment_audit.ACTIVE_DEPLOYMENT_PATHS[0]
        text = (tmp_path / relative).read_text() + (
            "\n# nex_ae_api.demo_runtime"
            if mode == "active-demo"
            else "\n# NEX_AE_DEMO_UNIT"
        )
    elif mode in {"product-demo", "fixture"}:
        relative = deployment_audit.PRODUCT_RUNTIME_PATHS[0]
        text = (tmp_path / relative).read_text() + (
            "\n# nex_ae_api.demo_runtime"
            if mode == "product-demo"
            else "\n# protected_input"
        )
    elif mode == "empty":
        relative, text = deployment_audit.CANONICAL_DEPLOYMENT_ENTRYPOINTS[0], ""
    elif mode in {"wrapper", "transparent"}:
        relative = next(iter(deployment_audit.LEGACY_DEPLOYMENT_WRAPPERS))
        source = (tmp_path / relative).read_text()
        text = (
            source.replace("_TARGET =", "_OTHER =")
            if mode == "wrapper"
            else source.replace("sys.modules[__name__] =", "_result =")
        )
    elif mode in {"command", "environment", "executors"}:
        relative = "deployment/compose/canonical-platform.override.yaml"
        value = yaml.safe_load((tmp_path / relative).read_text())
        worker = value["services"]["nex-ae-agent-runtime-worker"]
        if mode == "command":
            worker["command"] = ["python", "incorrect"]
        elif mode == "environment":
            worker["environment"] = None
        else:
            worker["environment"]["NEX_AE_AGENT_WORKER_EXECUTOR_KINDS"] = "LOCAL_SKILL"
        text = yaml.safe_dump(value)
    elif mode == "registry":
        relative = registry
        value = json.loads((tmp_path / relative).read_text())
        value["registrations"] = []
        text = json.dumps(value)
    else:
        relative = "deployment/oci/canonical-platform-ae-runtime.Containerfile"
        source = (tmp_path / relative).read_text()
        text = (
            source.replace(
                references["NEX_AE_PRODUCT_RUNTIME_ADMISSION_PATH"],
                "unadmitted.json",
            )
            if mode == "admission"
            else source
            + (
                "\nCOPY --chown=65532:65532 fixtures /app/fixtures"
                if mode == "package-fixtures"
                else "\n# golden-a"
            )
        )
    (tmp_path / relative).write_text(text)
    proof = deployment_audit.audit_product_runtime_deployment(tmp_path)
    assert proof["status"] == "FAIL" and any(
        expected in issue for issue in proof["issues"]
    )


@pytest.mark.parametrize("error", [False, True])
def test_deployment_audit_cli_has_atomic_failure_receipt(monkeypatch, tmp_path, error):
    def audited():
        if error:
            raise ValueError("unit missing contract")
        return {"status": "PASS"}

    monkeypatch.setattr(deployment_audit, "audit_product_runtime_deployment", audited)
    report = tmp_path / "audit.json"
    assert deployment_audit.main(["--report", str(report)]) == int(error)
    assert json.loads(report.read_text())["status"] == ("FAIL" if error else "PASS")
    assert not report.with_suffix(".json.tmp").exists()


@pytest.mark.parametrize("outcome", ["pass", "public-failure", "cleanup-failure"])
def test_product_entry_orchestration_only_unit_not_installed(
    monkeypatch, tmp_path, outcome
):
    assert entry.run_acceptance({}, execute=True)["executed"] is False
    monkeypatch.setattr(
        entry.administration,
        "_prepare_test_database_isolation",
        lambda *a, **k: ({}, {"targets": (), "handles": (), "evidence": {}}),
    )
    monkeypatch.setattr(
        entry.administration,
        "_drop_isolated_schemas",
        lambda *a: {"zero_residue": outcome != "cleanup-failure"},
    )
    monkeypatch.setattr(
        entry.trust, "docker_residue", lambda *a: {"zero_residue": True}
    )
    monkeypatch.setattr(
        entry.trust, "verify_installed_owners", lambda *a: {"status": "UNIT_ONLY"}
    )
    monkeypatch.setattr(
        entry.administration, "_seed_platform_administrator", lambda *a, **k: None
    )
    monkeypatch.setattr(
        entry.administration, "_seed_existing_subject_credential", lambda *a, **k: None
    )
    monkeypatch.setattr(entry.installed, "_compose", lambda *a, **k: None)
    phases = []

    def browser(env, config, profile_file, phase, password):
        phases.append(phase)
        if outcome == "public-failure":
            raise RuntimeError("HR_SETUP_BROWSER_FAILED:unit")
        assert len(config["tenant_id"]) == 4 and password
        return {"status": "UNIT_ONLY", "close_id": "unit-close"}

    monkeypatch.setattr(entry, "browser_phase", browser)

    def installed(env, **kwargs):
        assert kwargs["additional_services"] == ("nex-hr", "nex-ae-web")
        values = {"urls": {"nex-oa": "unit"}, "runtime_env": {}}
        kwargs["live_hook"](**values)
        kwargs["post_restart_hook"](**values)
        return {"status": "UNIT_ONLY"}

    monkeypatch.setattr(
        entry.installed, "execute_canonical_platform_acceptance", installed
    )
    if outcome == "cleanup-failure":
        with pytest.raises(RuntimeError, match="TEST_SCHEMA_RESIDUE"):
            entry.run_acceptance({entry.EXECUTION_ENV: "1"}, execute=True)
    else:
        proof = entry.run_acceptance({entry.EXECUTION_ENV: "1"}, execute=True)
        assert proof["parent_a9_installed_acceptance"] == "NOT_GRANTED"
        assert proof["status"] == (
            "FAIL" if outcome == "public-failure" else "UNIT_ONLY"
        )
        assert proof["cleanup"]["zero_residue"]
        assert phases == (
            ["platform"]
            if outcome == "public-failure"
            else ["platform", "provision", "setup", "restart"]
        )


@pytest.mark.parametrize("output", ["valid", "invalid", "failed"])
def test_product_entry_browser_receipt_is_bounded_and_private(
    monkeypatch, tmp_path, output
):
    monkeypatch.setattr(
        entry.subprocess,
        "run",
        lambda *a, **k: SimpleNamespace(
            returncode=int(output == "failed"),
            stdout="not-json"
            if output == "invalid"
            else json.dumps(
                {
                    "status": "PASS" if output == "valid" else "FAIL",
                    "error": "unit-status",
                }
            ),
        ),
    )
    if output == "valid":
        assert (
            entry.browser_phase(
                {}, {}, tmp_path / "profile.json", "unit", "unit-private"
            )["status"]
            == "PASS"
        )
        assert (tmp_path / "profile.json").stat().st_mode & 0o777 == 0o600
    else:
        with pytest.raises(RuntimeError, match="HR_SETUP_BROWSER_") as exc:
            entry.browser_phase(
                {},
                {"screenshot_dir": str(tmp_path)},
                tmp_path / "profile.json",
                "unit",
                "unit-private",
            )
        assert "unit-private" not in str(exc.value)


@pytest.mark.parametrize("builder", [ea, current, history_source, history_workforce])
@pytest.mark.parametrize("mode", ["pass", "drift", "non-strict", "compile-error"])
def test_read_builder_orchestration_preserves_strictness_and_write_once(
    monkeypatch, tmp_path, builder, mode
):
    base = artifacts.base
    for name in (
        "ADMISSION",
        "D04_MANIFEST",
        "D12_MANIFEST",
        "PACK_VERSION",
        "ACTIVATION_OWNER",
    ):
        monkeypatch.setattr(base, name, getattr(base, name))
    monkeypatch.setattr(builder, "ROOT", tmp_path)
    for path in (builder.ADMISSION, *(item[0] for item in builder.MANIFESTS)):
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(
        builder, "build_admission", lambda: {"unit": "input-not-admission"}
    )
    calls = []
    monkeypatch.setattr(
        common, "freeze_baseline", lambda *a, **k: calls.append("freeze")
    )
    monkeypatch.setattr(
        base, "_pack_manifest", lambda value, **kwargs: {"unit": kwargs}
    )
    monkeypatch.setattr(base, "_tool_catalog", lambda: {})
    monkeypatch.setattr(base, "_compile", lambda catalog: {})
    monkeypatch.setattr(
        base,
        "_verify",
        lambda *args: ["unit-invalid"] if mode == "compile-error" else [],
    )
    monkeypatch.setattr(base, "OPENAPI_HASH_STRICT", mode != "non-strict")
    monkeypatch.setattr(builder.sys, "argv", ["unit", "--write", "--freeze-baseline"])
    if mode in {"non-strict", "compile-error"}:
        with pytest.raises(ValueError, match="Strict|admission failed"):
            builder.main()
    else:
        assert builder.main() == 0
        before = (tmp_path / builder.ADMISSION).read_bytes()
        monkeypatch.setattr(builder.sys, "argv", ["unit"])
        if mode == "drift":
            (tmp_path / builder.ADMISSION).write_text("{}")
            with pytest.raises(ValueError, match="drift"):
                builder.main()
        else:
            assert (
                builder.main() == 0
                and (tmp_path / builder.ADMISSION).read_bytes() == before
            )
            with pytest.raises(ValueError):
                common._write_once(tmp_path / builder.ADMISSION, {"unit": "changed"})
    assert calls == ["freeze"]


@pytest.mark.parametrize(
    "builder",
    [ea_release, current_release, history_source_release, history_workforce_release],
)
def test_release_configuration_uses_immutable_writer_and_no_new_capability(
    monkeypatch, tmp_path, builder
):
    fake = SimpleNamespace()
    monkeypatch.setattr(builder, "ROOT", tmp_path)
    if builder is not ea_release:
        monkeypatch.setattr(builder.previous, "configured_builder", lambda: fake)
    else:
        from scripts.quality import build_mybee_w80_ca00za9cc_read_release as old

        monkeypatch.setattr(old, "base", fake)
    configured = builder.configured_builder()
    assert configured is fake and configured.NEW_CAPABILITIES == frozenset()
    assert configured.REVERTED_CAPABILITIES == ()
    assert configured.ADMISSION != configured.PREVIOUS_ADMISSION
    output = tmp_path / "unit-release.json"
    configured._write({output: {"unit": "input"}})
    configured._write({output: {"unit": "input"}})
    with pytest.raises(ValueError):
        configured._write({output: {"unit": "changed"}})


@pytest.mark.parametrize(
    "outcome", ["pass", "ready-open", "liveness-failed", "recovery-timeout"]
)
def test_dependency_failure_probe_always_restores_eos_and_bounds_recovery(
    monkeypatch, outcome
):
    calls = []
    monkeypatch.setattr(
        trust.installed,
        "_compose",
        lambda env, **kwargs: calls.append(kwargs["arguments"]),
    )
    replies = iter(
        [
            (
                200 if outcome == "ready-open" else 503,
                {"readiness_status": "NOT_READY"},
            ),
            (
                200,
                {
                    "health_status": "FAILED"
                    if outcome == "liveness-failed"
                    else "HEALTHY"
                },
            ),
            (200 if outcome == "pass" else 503, {"readiness_status": "READY"}),
        ]
    )
    monkeypatch.setattr(trust.installed, "_https_json", lambda *a, **k: next(replies))
    ticks = iter((0, 0, 61))
    monkeypatch.setattr(trust.time, "monotonic", lambda: next(ticks))
    monkeypatch.setattr(trust.time, "sleep", lambda _: None)
    from pathlib import Path

    args = {"runtime_dir": Path("unit-runtime"), "runtime_env": {}}
    if outcome == "pass":
        assert trust.verify_dependency_recovery(args)["readiness_recovered"]
    else:
        with pytest.raises(RuntimeError):
            trust.verify_dependency_recovery(args)
    assert len(calls) == 2 and "nex-eos" in calls[-1]


@pytest.mark.parametrize("failure", [False, True])
def test_installed_cli_records_non_execution_or_redacted_error(
    monkeypatch, tmp_path, failure
):
    output = tmp_path / "trust.json"
    envfile = tmp_path / "unit.env"
    seen = []
    monkeypatch.setattr(
        trust.sys, "argv", ["unit", "--report", str(output), "--env-file", str(envfile)]
    )
    monkeypatch.setattr(trust, "load_env_file", lambda path: seen.append(path))
    if failure:

        def failed(*a, **k):
            raise RuntimeError("private-unit-token")

        monkeypatch.setattr(trust, "run_acceptance", failed)
    assert trust.main() == 1
    result = json.loads(output.read_text())
    assert result["status"] == ("FAIL" if failure else "NOT_EXECUTED")
    assert "private-unit-token" not in output.read_text() and seen == [envfile]
