"""DB-free builder/recovery orchestration, never a signed/installed PASS."""

import json
from types import SimpleNamespace

import pytest
import run_mybee_w80_ca00za9f_installed_trust as trust
import run_mybee_w80_ca00za9g_installed_product_entry as entry

from scripts.quality import (
    build_mybee_w80_ca00yb7_organization_read_artifacts as artifacts,
)
from scripts.quality import build_mybee_w80_ca00za9cc_read_admission as common
from scripts.quality import build_mybee_w80_ca00za9ea_read_admission as ea
from scripts.quality import build_mybee_w80_ca00za9ea_read_release as ea_release
from scripts.quality import build_mybee_w80_ca00za9g_read_admission as current
from scripts.quality import build_mybee_w80_ca00za9g_read_release as current_release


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


@pytest.mark.parametrize("builder", [ea, current])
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


@pytest.mark.parametrize("builder", [ea_release, current_release])
def test_release_configuration_uses_immutable_writer_and_no_new_capability(
    monkeypatch, tmp_path, builder
):
    fake = SimpleNamespace()
    monkeypatch.setattr(builder, "ROOT", tmp_path)
    if builder is current_release:
        monkeypatch.setattr(ea_release, "configured_builder", lambda: fake)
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
