from __future__ import annotations

import json
import os
import shlex
import subprocess
from pathlib import Path

import pytest
import run_tiered_quality_gate as gate


def _minimal_root(tmp_path: Path) -> Path:
    for path in (
        "tests/test_nex_cx_alpha.py",
        "tests/test_cx_beta.py",
        "tests/test_nex_wc_alpha.py",
        "tests/test_focused.py",
        "tests/test_nex_ae_web_static.py",
        "tests/test_ae_web_runtime_audit.py",
        "tests/test_ae_p4_contract.py",
        "tests/test_ae_p5_plan.py",
        "tests/test_ae_p6_runtime.py",
        "tests/mybee_phase1/test_boundary_imports.py",
        "tests/mybee_phase1/test_mybee_skill_admission.py",
        "tests/mybee_phase1/test_w40_ca02_installed_configuration_wiring.py",
        "tests/mybee_phase1/test_w40_ca02_installed_product_integration.py",
        "tests/mybee_phase1/test_w40_ca02_runtime_ownership_audit.py",
        "tests/mybee_phase1/test_w70_cp_m1_ga_ret_01.py",
        "tests/mybee_phase1/test_w70_cp_m1_ga_ret_02.py",
        "tests/mybee_phase1/test_w70_s8_01b_tool_contract_admission.py",
        "tests/mybee_phase1/test_w70_s8_01d_registry_bundle_locks.py",
        "tests/mybee_phase1/test_w70_s8_01e_foundation_gate.py",
        "tests/test_gb2_ca00_s20b_trust_approval_boundaries.py",
        "tests/test_gb2_ca00_s20a_active_runtime_branches.py",
        "tests/test_gb2_ca00_s20c_wc_durable_boundaries.py",
        "tests/test_nex_eos_alpha.py",
        "tests/test_nex_oa_eos_mybee_project_entitlement_lifecycle.py",
        "tests/test_nex_oa_eos_mybee_project_entitlement_sync.py",
        "tests/test_nex_platform_p8_demo_domain_composition.py",
        "tests/test_nex_runtime_p8_demo_domain_activation.py",
        "tests/test_platform_alpha.py",
        "tests/test_s97_example_closure.py",
        "scripts/smoke/run_current_smoke.py",
        "scripts/quality/report_ae_coverage_ownership.py",
        "services/nex-cx/nex_cx/module.py",
        "domains/mybee/mybee_ax/module.py",
        "scripts/smoke/extra.py",
    ):
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("# fixture\n", encoding="utf-8")
    return tmp_path


def test_slice_plan_includes_service_regression_focused_coverage_and_smoke(
    tmp_path: Path,
) -> None:
    root = _minimal_root(tmp_path)

    plan = gate.build_slice_plan(
        root=root,
        python_bin="python-test",
        service="nex-cx",
        focused_tests=["tests/test_focused.py", "tests/test_nex_cx_alpha.py"],
        coverage_targets=["scripts/smoke/extra.py"],
        smoke_scripts=["scripts/smoke/run_current_smoke.py"],
    )

    pytest_command = plan.commands[0]
    assert plan.tier == "slice"
    assert plan.service == "nex-cx"
    assert plan.test_count == 3
    assert pytest_command.count("tests/test_nex_cx_alpha.py") == 1
    assert "tests/test_cx_beta.py" in pytest_command
    assert "tests/test_focused.py" in pytest_command
    assert "--cov=services/nex-cx/nex_cx" in pytest_command
    assert "--cov=extra" in pytest_command
    assert "94" in plan.commands[1]
    assert plan.commands[2][-1] == "scripts/smoke/extra.py"
    assert plan.commands[-1] == (
        "python-test",
        "scripts/smoke/run_current_smoke.py",
        "--summary",
    )
    assert plan.full_gate_fallback == "scripts/quality/run_quality_gate.sh"


def test_checkpoint_plan_excludes_historical_closures_and_keeps_full_sources(
    tmp_path: Path,
) -> None:
    root = _minimal_root(tmp_path)

    plan = gate.build_checkpoint_plan(
        root=root,
        python_bin="python-test",
        focused_tests=["tests/test_focused.py"],
        coverage_targets=[
            "services/nex-cx/nex_cx/module.py",
            "scripts/smoke/extra.py",
        ],
        smoke_scripts=["scripts/smoke/run_current_smoke.py"],
    )

    pytest_command = plan.commands[0]
    assert plan.tier == "checkpoint"
    assert plan.service is None
    assert "tests" in pytest_command
    assert "--ignore-glob=tests/test_s*_closure.py" in pytest_command
    assert "tests/test_focused.py" not in pytest_command
    assert "--cov=services" in pytest_command
    assert "--cov=providers" in pytest_command
    assert "--cov=nex_cx.module" not in pytest_command
    assert "--cov=extra" in pytest_command
    assert "services/nex-cx/nex_cx/module.py" in plan.commands[2]
    assert plan.commands[-1][-1] == "--summary"


def test_ae_web_slice_profile_selects_browser_regression_without_python_service(
    tmp_path: Path,
) -> None:
    root = _minimal_root(tmp_path)

    plan = gate.build_slice_plan(
        root=root,
        python_bin="python-test",
        service="nex-ae-web",
    )

    pytest_command = plan.commands[0]
    assert plan.test_count == 2
    assert "tests/test_nex_ae_web_static.py" in pytest_command
    assert "tests/test_ae_web_runtime_audit.py" in pytest_command
    assert not any(
        item.startswith("--cov=services/nex-ae-api") for item in pytest_command
    )
    assert not any(item.startswith("--cov") for item in pytest_command)
    assert not any(
        "check_coverage_thresholds.py" in command for command in plan.commands
    )
    assert plan.coverage_enabled is False
    assert plan.commands[1] == (
        "python-test",
        "scripts/quality/validate_contracts.py",
    )


def test_ae_web_slice_profile_enables_coverage_for_explicit_python_scope(
    tmp_path: Path,
) -> None:
    root = _minimal_root(tmp_path)

    plan = gate.build_slice_plan(
        root=root,
        python_bin="python-test",
        service="nex-ae-web",
        coverage_targets=["scripts/smoke/extra.py"],
    )

    assert plan.coverage_enabled is True
    assert "--cov=extra" in plan.commands[0]
    assert "scripts/quality/check_coverage_thresholds.py" in plan.commands[1]


def test_ae_api_slice_profile_includes_owned_transition_runtime_regression(
    tmp_path: Path,
) -> None:
    root = _minimal_root(tmp_path)

    plan = gate.build_slice_plan(
        root=root,
        python_bin="python-test",
        service="nex-ae-api",
    )

    assert gate.SERVICE_PROFILES["nex-ae-api"].test_patterns == (
        "test_nex_ae_*.py",
        "test_ae_*.py",
    )
    assert gate.SERVICE_PROFILES["nex-ae-api"].owned_tests == (
        "tests/mybee_phase1/test_mybee_skill_admission.py",
        "tests/mybee_phase1/test_w40_ca02_installed_configuration_wiring.py",
        "tests/mybee_phase1/test_w40_ca02_runtime_ownership_audit.py",
        "tests/mybee_phase1/test_w70_cp_m1_ga_ret_02.py",
        "tests/mybee_phase1/test_w70_s8_01d_registry_bundle_locks.py",
        "tests/mybee_phase1/test_w70_s8_01e_foundation_gate.py",
    )
    assert gate.SERVICE_PROFILES["nex-ae-api"].coverage_reporters == (
        "scripts/quality/report_ae_coverage_ownership.py",
    )
    assert "tests/test_ae_p4_contract.py" in plan.commands[0]
    assert "tests/test_ae_p5_plan.py" in plan.commands[0]
    assert "tests/test_ae_p6_runtime.py" in plan.commands[0]
    assert set(gate.AE_EXPLICIT_OWNED_TESTS) <= set(plan.commands[0])
    assert plan.test_count == 11
    assert plan.commands[-1] == (
        "python-test",
        "scripts/quality/report_ae_coverage_ownership.py",
        "--coverage",
        "reports/quality/slice-nex-ae-api.coverage.json",
        "--output",
        (
            "reports/coverage/slice-nex-ae-api.coverage."
            "report_ae_coverage_ownership.json"
        ),
        "--summary",
    )


def test_ae_api_owned_tests_are_stable_deduplicated_and_narrow(
    tmp_path: Path,
) -> None:
    root = _minimal_root(tmp_path)

    first = gate.build_slice_plan(
        root=root,
        python_bin="python-test",
        service="nex-ae-api",
        focused_tests=[
            "tests/mybee_phase1/test_w70_s8_01d_registry_bundle_locks.py"
        ],
    )
    second = gate.build_slice_plan(
        root=root,
        python_bin="python-test",
        service="nex-ae-api",
        focused_tests=[
            "tests/mybee_phase1/test_w70_s8_01d_registry_bundle_locks.py"
        ],
    )

    selected = first.commands[0]
    assert selected == second.commands[0]
    assert selected.count(
        "tests/mybee_phase1/test_w70_s8_01d_registry_bundle_locks.py"
    ) == 1
    assert first.test_count == 11
    assert "tests/mybee_phase1/test_boundary_imports.py" not in selected
    assert (
        "tests/mybee_phase1/test_w40_ca02_installed_product_integration.py"
        not in selected
    )
    assert "tests/mybee_phase1/test_w70_cp_m1_ga_ret_01.py" not in selected
    assert (
        "tests/mybee_phase1/test_w70_s8_01b_tool_contract_admission.py"
        not in selected
    )


def test_wc_slice_profile_includes_cross_named_product_boundaries(
    tmp_path: Path,
) -> None:
    root = _minimal_root(tmp_path)

    plan = gate.build_slice_plan(
        root=root,
        python_bin="python-test",
        service="nex-wc",
    )

    assert gate.SERVICE_PROFILES["nex-wc"].owned_tests == (
        "tests/test_gb2_ca00_s20a_active_runtime_branches.py",
        "tests/test_gb2_ca00_s20c_wc_durable_boundaries.py",
    )
    assert set(gate.WC_EXPLICIT_OWNED_TESTS) <= set(plan.commands[0])
    assert plan.test_count == 3
    assert "--cov=services/nex-wc/nex_wc" in plan.commands[0]


def test_supplemental_coverage_report_path_is_deterministic() -> None:
    assert gate._supplemental_coverage_report_path(
        "reports/quality/custom.coverage.json",
        "scripts/quality/report_ae_coverage_ownership.py",
    ) == (
        "reports/coverage/custom.coverage.report_ae_coverage_ownership.json"
    )


def test_eos_slice_profile_includes_cross_service_owned_regression(
    tmp_path: Path,
) -> None:
    root = _minimal_root(tmp_path)

    plan = gate.build_slice_plan(
        root=root,
        python_bin="python-test",
        service="nex-eos",
    )

    pytest_command = plan.commands[0]
    expected = {
        "tests/test_nex_eos_alpha.py",
        "tests/test_gb2_ca00_s20b_trust_approval_boundaries.py",
        "tests/test_nex_oa_eos_mybee_project_entitlement_lifecycle.py",
        "tests/test_nex_oa_eos_mybee_project_entitlement_sync.py",
        "tests/test_nex_platform_p8_demo_domain_composition.py",
        "tests/test_nex_runtime_p8_demo_domain_activation.py",
    }
    assert expected <= set(pytest_command)
    assert plan.test_count == len(expected)
    assert "--cov=services/nex-eos/nex_eos" in pytest_command


def test_platform_slice_profile_requires_explicit_changed_coverage_scope(
    tmp_path: Path,
) -> None:
    root = _minimal_root(tmp_path)

    plan = gate.build_slice_plan(
        root=root,
        python_bin="python-test",
        service="platform",
        focused_tests=["tests/test_focused.py"],
        coverage_targets=["scripts/smoke/extra.py"],
    )

    pytest_command = plan.commands[0]
    assert plan.test_count == 2
    assert "tests/test_platform_alpha.py" in pytest_command
    assert "tests/test_focused.py" in pytest_command
    assert "--cov=extra" in pytest_command
    assert not any(item == "--cov=services" for item in pytest_command)


@pytest.mark.parametrize(
    ("builder", "kwargs", "message"),
    [
        (
            gate.build_slice_plan,
            {"service": "unknown"},
            "unsupported service profile",
        ),
        (
            gate.build_slice_plan,
            {"service": "nex-cx", "focused_tests": ["../private.py"]},
            "repository-relative",
        ),
        (
            gate.build_slice_plan,
            {"service": "nex-cx", "smoke_scripts": ["tests/test_focused.py"]},
            "allowed scripts/smoke boundary",
        ),
        (
            gate.build_slice_plan,
            {"service": "nex-cx", "focused_tests": ["tests/missing.py"]},
            "required file does not exist",
        ),
        (
            gate.build_slice_plan,
            {"service": "nex-cx", "coverage_targets": ["--erase"]},
            "invalid coverage target",
        ),
        (
            gate.build_slice_plan,
            {"service": "nex-cx", "coverage_targets": ["nex_cx.module"]},
            "services/, providers/, scripts/, or domains/ path",
        ),
        (
            gate.build_slice_plan,
            {
                "service": "nex-cx",
                "coverage_targets": ["scripts/smoke/missing.py"],
            },
            "coverage path does not exist",
        ),
        (
            gate.build_checkpoint_plan,
            {"report_path": "../coverage.json"},
            "reports/quality",
        ),
        (
            gate.build_checkpoint_plan,
            {"focused_tests": ["tests/test_s97_example_closure.py"]},
            "closure tests belong to the full gate",
        ),
    ],
)
def test_gate_plan_rejects_unsafe_or_unsupported_configuration(
    tmp_path: Path,
    builder,
    kwargs,
    message: str,
) -> None:
    root = _minimal_root(tmp_path)

    with pytest.raises(ValueError, match=message):
        builder(root=root, python_bin="python-test", **kwargs)


def test_slice_plan_rejects_profile_without_tests(tmp_path: Path) -> None:
    (tmp_path / "services/nex-cx/nex_cx").mkdir(parents=True)

    with pytest.raises(ValueError, match="selected no regression tests"):
        gate.build_slice_plan(
            root=tmp_path,
            python_bin="python-test",
            service="nex-cx",
        )


def test_execute_plan_stops_on_failure_and_writes_safe_evidence(
    tmp_path: Path,
) -> None:
    plan = gate.GatePlan(
        tier="slice",
        service="nex-cx",
        test_count=2,
        report_path="reports/quality/slice.json",
        full_gate_fallback=gate.FULL_GATE_PATH,
        commands=(("first",), ("second",), ("never",)),
    )
    calls: list[tuple[str, ...]] = []
    times = iter((10.0, 10.1, 10.6, 10.7, 12.0, 12.5))

    def runner(command, _root, _env):
        calls.append(tuple(command))
        return 7 if command[0] == "second" else 0

    result = gate.execute_plan(
        plan,
        root=tmp_path,
        environ={"PRIVATE": "not-persisted"},
        runner=runner,
        clock=lambda: next(times),
    )

    assert calls == [("first",), ("second",)]
    assert result["status"] == "FAIL"
    assert result["failed_command"] == 2
    assert result["completed_command_count"] == 1
    assert result["exit_code"] == 7
    assert result["duration_seconds"] == 2.5
    assert result["command_timings"] == [
        {
            "index": 1,
            "label": "first",
            "duration_seconds": 0.5,
            "exit_code": 0,
        },
        {
            "index": 2,
            "label": "second",
            "duration_seconds": 1.3,
            "exit_code": 7,
        },
    ]
    persisted = json.loads(
        (tmp_path / "reports/quality/slice-latest.json").read_text(encoding="utf-8")
    )
    assert persisted == result
    assert "PRIVATE" not in str(persisted)


def test_execute_plan_success_and_helpers(tmp_path: Path) -> None:
    source_root = _minimal_root(tmp_path / "source")
    plan = gate.GatePlan(
        tier="checkpoint",
        service=None,
        test_count=None,
        report_path="reports/quality/checkpoint.json",
        full_gate_fallback=gate.FULL_GATE_PATH,
        commands=(("first",), ("second",)),
    )
    times = iter((1.0, 1.01, 1.06, 1.07, 1.17, 1.25))

    result = gate.execute_plan(
        plan,
        root=tmp_path,
        environ={},
        runner=lambda *_args: 0,
        clock=lambda: next(times),
    )

    assert result["status"] == "PASS"
    assert result["completed_command_count"] == 2
    assert result["failed_command"] is None
    assert [item["label"] for item in result["command_timings"]] == [
        "first",
        "second",
    ]
    assert gate._command_label(("python", "-m", "pytest")) == "pytest"
    assert gate._command_label(("python", "scripts/quality/check.py")) == "check.py"
    assert gate._deduplicated(("a", "b", "a")) == ["a", "b"]
    assert gate._format_threshold(95.0) == "95"
    assert gate._format_threshold(94.5) == "94.5"
    assert gate._format_threshold(96.3984625512306) == "96.3984625512306"
    assert gate._format_threshold(94.41685679774527) == "94.41685679774527"
    assert gate._plan_payload(plan)["commands"] == [["first"], ["second"]]
    assert (
        gate._coverage_source_argument("services/nex-cx/nex_cx/generation.py")
        == "nex_cx.generation"
    )
    assert (
        gate._coverage_source_argument(
            "providers/nex-compatible-provider/nex_compatible_provider/app.py"
        )
        == "nex_compatible_provider.app"
    )
    assert (
        gate._coverage_source_argument(
            "domains/mybee/mybee_ax/compatibility.py"
        )
        == "mybee_ax.compatibility"
    )
    assert gate._coverage_source_argument("services/nex-cx/nex_cx") == (
        "services/nex-cx/nex_cx"
    )
    assert gate._validated_coverage_target(
        source_root, "domains/mybee/mybee_ax"
    ) == "domains/mybee/mybee_ax"
    with pytest.raises(ValueError, match="outside an import root"):
        gate._coverage_source_argument("scripts/nested/path/module.py")


def test_subprocess_adapter_returns_child_exit_code(
    monkeypatch, tmp_path: Path
) -> None:
    observed = {}

    class Completed:
        returncode = 6

    def fake_run(command, *, cwd, env, check):
        observed.update({"command": command, "cwd": cwd, "env": env, "check": check})
        return Completed()

    monkeypatch.setattr(gate.subprocess, "run", fake_run)

    assert gate._run_command(("command", "arg"), tmp_path, {"SAFE": "1"}) == 6
    assert observed == {
        "command": ("command", "arg"),
        "cwd": tmp_path,
        "env": {"SAFE": "1"},
        "check": False,
    }


def test_main_dry_run_and_configuration_errors(monkeypatch, capsys) -> None:
    monkeypatch.setattr(gate, "ROOT", Path(__file__).resolve().parents[1])

    assert gate.main(["slice", "--service", "nex-cx", "--dry-run"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["tier"] == "slice"
    assert payload["full_gate_fallback"] == gate.FULL_GATE_PATH

    assert gate.main(["slice"]) == 2
    assert "requires --service" in capsys.readouterr().err
    assert gate.main(["checkpoint", "--service", "nex-cx"]) == 2
    assert "does not accept --service" in capsys.readouterr().err


def test_main_executes_plan_and_propagates_exit_code(monkeypatch, capsys) -> None:
    plan = gate.GatePlan(
        tier="checkpoint",
        service=None,
        test_count=None,
        report_path="reports/quality/checkpoint.json",
        full_gate_fallback=gate.FULL_GATE_PATH,
        commands=(("pytest",),),
    )
    monkeypatch.setattr(gate, "build_checkpoint_plan", lambda **_kwargs: plan)
    monkeypatch.setattr(
        gate,
        "execute_plan",
        lambda _plan: {
            "status": "FAIL",
            "tier": "checkpoint",
            "service": None,
            "completed_command_count": 0,
            "command_count": 1,
            "duration_seconds": 0.1,
            "full_gate_fallback": gate.FULL_GATE_PATH,
            "exit_code": 9,
        },
    )

    assert gate.main(["checkpoint"]) == 9
    assert "tiered_quality_gate=fail" in capsys.readouterr().out


def test_full_gate_admits_two_lane_parallel_with_serial_fallback() -> None:
    root = Path(__file__).resolve().parents[1]
    full_gate = (root / gate.FULL_GATE_PATH).read_text(encoding="utf-8")
    slice_wrapper = (root / "scripts/quality/run_slice_gate.sh").read_text(
        encoding="utf-8"
    )
    checkpoint_wrapper = (root / "scripts/quality/run_checkpoint_gate.sh").read_text(
        encoding="utf-8"
    )

    assert "--cov=services" in full_gate
    assert "--cov=scripts" in full_gate
    assert "--cov=providers" in full_gate
    assert "scripts/quality/validate_contracts.py" in full_gate
    assert "run_s97_cx_grounded_generation_runtime_closure.py" in full_gate
    assert "run_tiered_quality_gate.py" not in full_gate
    assert 'EXECUTION_MODE="${NEX_QUALITY_GATE_EXECUTION:-parallel}"' in full_gate
    assert 'PARALLEL_MAX="${NEX_QUALITY_GATE_MAX_PARALLEL:-2}"' in full_gate
    assert 'FULL_PROFILE="${NEX_QUALITY_GATE_FULL_PROFILE:-ca00i7}"' in full_gate
    assert '--full-profile "$FULL_PROFILE"' in full_gate
    assert "scripts/quality/run_parallel_quality_gate.py" in full_gate
    assert "full-test-phase" in full_gate
    assert "requires exactly 2 lanes" in full_gate
    assert "does not accept pytest selectors" in full_gate
    assert "NEX_QUALITY_GATE_EXECUTION" in full_gate
    assert "run_tiered_quality_gate.py slice" in slice_wrapper
    assert "run_tiered_quality_gate.py checkpoint" in checkpoint_wrapper
    assert "run_parallel_quality_gate.py checkpoint" in checkpoint_wrapper
    assert "NEX_QUALITY_GATE_EXECUTION" in checkpoint_wrapper
    assert 'PARALLEL_MAX="${NEX_QUALITY_GATE_MAX_PARALLEL:-2}"' in checkpoint_wrapper
    assert "parallel Checkpoint Gate requires exactly 2 lanes" in checkpoint_wrapper
    assert '--max-parallel "$PARALLEL_MAX"' in checkpoint_wrapper
    react_commands = [
        shlex.split(line)
        for line in full_gate.splitlines()
        if line.startswith("npm --prefix apps/nex-ae-web run test:react")
    ]
    assert react_commands == [
        [
            "npm",
            "--prefix",
            "apps/nex-ae-web",
            "run",
            "test:react",
            "--",
            "--maxWorkers=2",
        ]
    ]


def test_parallel_full_gate_rejects_non_admitted_lane_count() -> None:
    root = Path(__file__).resolve().parents[1]
    environment = os.environ.copy()
    environment.update(
        {
            "NEX_QUALITY_GATE_EXECUTION": "parallel",
            "NEX_QUALITY_GATE_MAX_PARALLEL": "3",
        }
    )

    result = subprocess.run(
        ("bash", "scripts/quality/run_quality_gate.sh"),
        cwd=root,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 2
    assert "parallel Full Gate requires exactly 2 lanes" in result.stderr


def test_parallel_checkpoint_gate_rejects_non_admitted_lane_count() -> None:
    root = Path(__file__).resolve().parents[1]
    environment = os.environ.copy()
    environment.update(
        {
            "NEX_QUALITY_GATE_EXECUTION": "parallel",
            "NEX_QUALITY_GATE_MAX_PARALLEL": "3",
        }
    )

    result = subprocess.run(
        ("bash", "scripts/quality/run_checkpoint_gate.sh"),
        cwd=root,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 2
    assert "parallel Checkpoint Gate requires exactly 2 lanes" in result.stderr


def test_parallel_full_gate_rejects_partial_pytest_selector() -> None:
    root = Path(__file__).resolve().parents[1]
    environment = os.environ.copy()
    environment.update(
        {
            "NEX_QUALITY_GATE_EXECUTION": "parallel",
            "NEX_QUALITY_GATE_MAX_PARALLEL": "2",
        }
    )

    result = subprocess.run(
        ("bash", "scripts/quality/run_quality_gate.sh", "tests/test_example.py"),
        cwd=root,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 2
    assert "parallel Full Gate does not accept pytest selectors" in result.stderr
