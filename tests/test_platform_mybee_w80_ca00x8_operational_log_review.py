from __future__ import annotations

import importlib.util
import inspect
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = (
    ROOT
    / "scripts/deployment/run_mybee_w80_ca00x8_operational_log_operator_review.py"
)
SPEC = importlib.util.spec_from_file_location("w80_ca00x8_review", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
review = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(review)


def test_source_admission_requires_natural_traffic_and_full_installed_boundary() -> None:
    result = review.run_operational_log_review({}, execute=False)

    assert result == {
        "schema_version": "mybee_w80_ca00x8_operational_log_review.v1",
        "slice": "W80-CA00X.8",
        "source_admitted": True,
        "owner_service_count": 8,
        "natural_traffic_only": True,
        "actual_test_postgres_required": True,
        "actual_compose_required": True,
        "actual_playwright_required": True,
        "remote_provider_required": False,
        "secret_included": False,
        "status": "SOURCE_ADMITTED",
        "executed": False,
    }


def test_runner_prohibits_direct_log_insertion_and_reuses_installed_runtime() -> None:
    source = SCRIPT.read_text(encoding="utf-8")
    execute_source = inspect.getsource(review._execute)

    assert "build_" + "service_log_entry" not in source
    assert "SqlAlchemy" + "ServiceLogStore" not in source
    assert "administration._prepare_test_database_isolation" in execute_source
    assert "installed.execute_canonical_platform_acceptance" in execute_source
    assert '"nex-wa"' in execute_source
    assert "*installed.CURRENT_DOMAIN_PROCESSES" in execute_source
    assert 'arguments=("stop", "nex-mo")' in execute_source
    assert "post_restart_hook=post_restart_hook" in execute_source
    assert "_drop_isolated_schemas" in execute_source


def test_canonical_traefik_exposes_wa_to_internal_api_mode_consumers() -> None:
    overlay_path = ROOT / "deployment/compose/canonical-platform.override.yaml"
    overlay = overlay_path.read_text(encoding="utf-8")
    compose = yaml.safe_load(overlay)
    ag_environment = compose["services"]["nex-ag"]["environment"]

    assert "wa.nex-staging.test" in overlay
    assert ag_environment["NEX_WC_BASE_URL"] == "https://wc.nex-staging.test:8443"
    assert ag_environment["NEX_EOS_BASE_URL"] == "https://eos.nex-staging.test:8443"
    assert ag_environment["NEX_WA_BASE_URL"] == "https://wa.nex-staging.test:8443"


def test_natural_traffic_uses_one_trace_and_safe_read_only_routes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[str, str, dict[str, str]]] = []

    def request(host, path, *, ca_file, headers):
        assert ca_file == tmp_path / "tls/platform-ca.crt"
        calls.append((host, path, dict(headers)))
        if path.startswith("/health"):
            return 200, {"health_status": "HEALTHY"}
        if path.startswith("/ready"):
            return 200, {"readiness_status": "READY"}
        return 200, {"version": "test"}

    monkeypatch.setattr(review.installed, "_https_json", request)
    receipt = review._generate_natural_traffic(
        tmp_path,
        trace_id=review.TRACE_ID,
        query_canary="private-canary",
    )

    assert receipt["owner_count"] == 8
    assert receipt["call_count"] == 120
    assert receipt["database_log_insertion"] is False
    assert receipt["provider_contacted"] is False
    assert {item[0] for item in calls} == set(review.OWNER_HOSTS.values())
    assert all(
        headers["traceparent"].startswith(f"00-{review.TRACE_ID}-")
        for _, _, headers in calls
    )
    assert all(
        path.startswith(("/health", "/ready", "/version"))
        for _, path, _ in calls
    )
    assert sum("private-canary" in path for _, path, _ in calls) == 40
    assert all(
        sum(host == owner_host for host, _, _ in calls) == 15
        for owner_host in review.OWNER_HOSTS.values()
    )
    assert "private-canary" not in repr(receipt)


@pytest.mark.parametrize(
    ("endpoint", "payload", "message"),
    (
        ("/health", {"health_status": "UNHEALTHY"}, "not healthy"),
        ("/ready", {"readiness_status": "NOT_READY"}, "not ready"),
    ),
)
def test_natural_traffic_fails_closed_for_unhealthy_owner(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    endpoint: str,
    payload: dict[str, str],
    message: str,
) -> None:
    def request(host, path, *, ca_file, headers):
        del host, ca_file, headers
        if path.startswith(endpoint):
            return 200, payload
        if path.startswith("/health"):
            return 200, {"health_status": "HEALTHY"}
        if path.startswith("/ready"):
            return 200, {"readiness_status": "READY"}
        return 200, {"version": "test"}

    monkeypatch.setattr(review.installed, "_https_json", request)
    with pytest.raises(review.OperationalLogReviewError, match=message):
        review._generate_natural_traffic(
            tmp_path,
            trace_id=review.TRACE_ID,
            query_canary="private-canary",
        )


def test_playwright_contract_reviews_all_owners_and_numbers_evidence() -> None:
    source = review.PLAYWRIGHT_RUNNER.read_text(encoding="utf-8")

    assert 'padStart(3, "0")' in source
    assert "HTTP.REQUEST_COMPLETED" in source
    assert "Cross-service timeline" in source
    assert "tenant_raw_log_denied" in source
    assert "[401, 403].includes(raw.status)" in source
    assert "platform-degraded" in source
    assert "platform-restored" in source
    assert "post-restart" in source
    assert "OperationalLogPaginationCountMismatch" in source
    assert "totalAfterFilters" in source
    assert "totalCount < 100" in source
    assert "trace_pagination_second_page" in source
    assert "forbiddenValues" in source
    assert "unsafeInfrastructurePatterns" in source
    assert '"raw_prompt"' not in source[source.index("function assertSafePayload"):source.index("function inspectLogPage")]
    for service_id in review.OWNER_SERVICES:
        assert service_id in source


def test_summary_reports_installed_operator_review_without_secrets() -> None:
    assert review.summary_line(
        {
            "status": "PASS",
            "actual_test_postgres": True,
            "actual_compose": True,
            "actual_playwright": True,
            "screenshot_count": 16,
            "zero_residue": True,
        }
    ) == (
        "mybee_w80_ca00x8_operational_log_review=pass postgres=true "
        "compose=true playwright=true screens=16 zero_residue=true"
    )


def test_installed_execution_composes_live_degraded_restored_and_restart_review(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    screenshot_dir = tmp_path / "screens"
    screenshot_dir.mkdir()
    (screenshot_dir / "stale.png").write_bytes(b"stale")
    isolation = {
        "targets": ("oa", "ag"),
        "handles": ("oa-handle", "ag-handle"),
        "evidence": {"schema_version": "test-database-set.v1"},
    }
    monkeypatch.setattr(
        review.administration,
        "_prepare_test_database_isolation",
        lambda *_args, **_kwargs: ({"BASE": "runtime"}, isolation),
    )
    monkeypatch.setattr(
        review.administration, "_seed_platform_administrator", lambda *_args, **_kwargs: None
    )
    monkeypatch.setattr(
        review.administration,
        "_seed_existing_subject_credential",
        lambda *_args, **_kwargs: None,
    )
    monkeypatch.setattr(
        review.administration,
        "_drop_isolated_schemas",
        lambda handles: {"zero_residue": True, "handles": list(handles)},
    )
    monkeypatch.setattr(
        review,
        "_generate_natural_traffic",
        lambda *_args, **_kwargs: {"call_count": 120},
    )
    monkeypatch.setattr(review, "_wait_for_owner_ready", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(review.installed, "_assert_redacted", lambda *_args, **_kwargs: None)
    compose_calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(
        review.installed,
        "_compose",
        lambda _env, *, root, arguments, **_kwargs: compose_calls.append(tuple(arguments)),
    )

    required = {
        "all_owner_ready": True,
        "period_search_all_owner": True,
        "trace_search_all_owner": True,
        "pagination_verified": True,
        "owner_samples_reviewed": True,
        "sensitive_values_hidden": True,
        "degraded_source_visible": True,
        "restored_source_available": True,
        "tenant_raw_log_denied": True,
        "tenant_safe_projection_ready": True,
    }

    def browser(_env, *, phase):
        if phase == "bootstrap":
            return {"status": "PASS", "result": {"tenant_created": True}}
        if phase == "post-restart":
            return {
                "status": "PASS",
                "result": {
                    "restart_projection_restored": True,
                    "trace_search_all_owner": True,
                    "sensitive_values_hidden": True,
                },
            }
        return {"status": "PASS", "result": dict(required)}

    monkeypatch.setattr(review, "_run_playwright", browser)

    def acceptance(_env, *, live_hook, post_restart_hook, **kwargs):
        values = {
            "runtime_env": {"RUNTIME": "1"},
            "runtime_dir": tmp_path,
            "urls": {"nex-oa": "https://oa.internal"},
        }
        return {
            "status": "PASS",
            "actual_compose": True,
            "live": live_hook(**values),
            "post_restart": post_restart_hook(**values),
            "database_targets": list(kwargs["database_targets"]),
        }

    monkeypatch.setattr(
        review.installed, "execute_canonical_platform_acceptance", acceptance
    )
    result = review._execute(
        {"NEX_MYBEE_W80_CA00X8_SCREENSHOT_DIR": str(screenshot_dir)}, root=tmp_path
    )

    assert result["status"] == "PASS"
    assert result["zero_residue"] is True
    assert result["database_isolation"]["cleanup"]["zero_residue"] is True
    assert result["screenshot_directory"] == "screens"
    assert result["live"]["checks"] == required
    assert any(call[:2] == ("stop", "nex-mo") for call in compose_calls)
    assert any("nex-ae-web" in call for call in compose_calls)
    assert not (screenshot_dir / "stale.png").exists()


def test_installed_execution_preserves_cleanup_evidence_on_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        review.administration,
        "_prepare_test_database_isolation",
        lambda *_args, **_kwargs: ({}, {"targets": (), "handles": (), "evidence": {}}),
    )
    monkeypatch.setattr(
        review.installed,
        "execute_canonical_platform_acceptance",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("runtime failed")),
    )
    monkeypatch.setattr(
        review.administration,
        "_drop_isolated_schemas",
        lambda _handles: {"zero_residue": False},
    )
    with pytest.raises(review.OperationalLogReviewError, match="zero_residue=False"):
        review._execute(
            {"NEX_MYBEE_W80_CA00X8_SCREENSHOT_DIR": str(tmp_path / "screens")},
            root=tmp_path,
        )


def test_installed_execution_rejects_non_residue_free_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        review.administration,
        "_prepare_test_database_isolation",
        lambda *_args, **_kwargs: ({}, {"targets": (), "handles": (), "evidence": {}}),
    )
    monkeypatch.setattr(
        review.installed,
        "execute_canonical_platform_acceptance",
        lambda *_args, **_kwargs: {},
    )
    monkeypatch.setattr(
        review.administration,
        "_drop_isolated_schemas",
        lambda _handles: {"zero_residue": False},
    )
    with pytest.raises(review.OperationalLogReviewError, match="cleanup failed"):
        review._execute(
            {"NEX_MYBEE_W80_CA00X8_SCREENSHOT_DIR": str(tmp_path / "screens")},
            root=tmp_path,
        )


def test_run_receipt_fails_closed_without_disclosing_secret(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(review, "_source_admission", lambda _root: {"source": True})
    monkeypatch.setattr(
        review,
        "_execute",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("bounded failure")),
    )
    result = review.run_operational_log_review(
        {review.EXECUTION_ENV: "1"}, execute=True
    )
    assert result == {
        "source": True,
        "status": "FAIL",
        "executed": True,
        "issues": ["bounded failure"],
        "secret_included": False,
    }


def test_source_admission_rejects_missing_runner_command_and_direct_log_writer(
    tmp_path: Path,
) -> None:
    with pytest.raises(review.OperationalLogReviewError, match="runner is missing"):
        review._source_admission(tmp_path)

    runner = tmp_path / review.PLAYWRIGHT_RUNNER.relative_to(review.ROOT)
    runner.parent.mkdir(parents=True)
    runner.write_text("console.log('pass')\n", encoding="utf-8")
    package = tmp_path / "apps/nex-ae-web/package.json"
    package.write_text(json.dumps({"scripts": {}}), encoding="utf-8")
    with pytest.raises(review.OperationalLogReviewError, match="not registered"):
        review._source_admission(tmp_path)

    package.write_text(
        json.dumps(
            {"scripts": {"smoke:mybee-w80-ca00x8-operational-log-review": "node x"}}
        ),
        encoding="utf-8",
    )
    script = (
        tmp_path
        / "scripts/deployment/run_mybee_w80_ca00x8_operational_log_operator_review.py"
    )
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text("build_service_log_entry\n", encoding="utf-8")
    with pytest.raises(review.OperationalLogReviewError, match="must not insert"):
        review._source_admission(tmp_path)


def test_natural_traffic_transport_and_status_failures_are_bounded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        review.installed,
        "_https_json",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(OSError("closed")),
    )
    monkeypatch.setattr(
        review,
        "_https_response_metadata",
        lambda *_args, **_kwargs: {"status_code": None, "transport_error": "OSError"},
    )
    with pytest.raises(review.OperationalLogReviewError, match="transport="):
        review._generate_natural_traffic(
            tmp_path, trace_id=review.TRACE_ID, query_canary="canary"
        )

    monkeypatch.setattr(
        review.installed, "_https_json", lambda *_args, **_kwargs: (503, {})
    )
    with pytest.raises(review.OperationalLogReviewError, match="natural traffic failed"):
        review._generate_natural_traffic(
            tmp_path, trace_id=review.TRACE_ID, query_canary="canary"
        )


def test_https_metadata_returns_bounded_success_and_transport_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Response:
        status = 204

        def read(self, _limit):
            return b"{}"

        def getheader(self, _name):
            return "application/json"

    class Connection:
        fail = False

        def __init__(self, *_args, **_kwargs):
            self.closed = False

        def request(self, *_args, **_kwargs):
            if self.fail:
                raise OSError("transport")

        def getresponse(self):
            return Response()

        def close(self):
            self.closed = True

    monkeypatch.setattr(review.ssl, "create_default_context", lambda **_kwargs: object())
    monkeypatch.setattr(review.installed, "_ResolvedHttpsConnection", Connection)
    result = review._https_response_metadata(
        "oa.internal", "/ready", ca_file=tmp_path / "ca.crt", headers={}
    )
    assert result == {
        "status_code": 204,
        "content_type": "application/json",
        "content_length": 2,
    }

    Connection.fail = True
    failed = review._https_response_metadata(
        "oa.internal", "/ready", ca_file=tmp_path / "ca.crt", headers={}
    )
    assert failed["transport_error"] == "OSError"


def test_wait_for_owner_ready_retries_and_times_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    attempts = iter((OSError("booting"), (200, {"readiness_status": "READY"})))

    def request(*_args, **_kwargs):
        value = next(attempts)
        if isinstance(value, Exception):
            raise value
        return value

    monkeypatch.setattr(review.installed, "_https_json", request)
    monkeypatch.setattr(review.time, "sleep", lambda _seconds: None)
    review._wait_for_owner_ready(tmp_path, "nex-mo", timeout_seconds=2)

    moments = iter((0.0, 0.1, 0.2))
    monkeypatch.setattr(review.time, "monotonic", lambda: next(moments))
    monkeypatch.setattr(review.installed, "_https_json", lambda *_args, **_kwargs: (503, {}))
    with pytest.raises(review.OperationalLogReviewError, match="did not recover"):
        review._wait_for_owner_ready(tmp_path, "nex-mo", timeout_seconds=0.15)


@pytest.mark.parametrize(
    ("completed", "message"),
    (
        (SimpleNamespace(stdout="not-json", stderr="invalid", returncode=0), "output is invalid"),
        (
            SimpleNamespace(
                stdout=json.dumps({"status": "FAIL", "failure_code": "denied"}),
                stderr="",
                returncode=1,
            ),
            "Playwright failed: denied",
        ),
    ),
)
def test_playwright_failures_are_typed(
    monkeypatch: pytest.MonkeyPatch, completed: SimpleNamespace, message: str
) -> None:
    monkeypatch.setattr(review.subprocess, "run", lambda *_args, **_kwargs: completed)
    with pytest.raises(review.OperationalLogReviewError, match=message):
        review._run_playwright({}, phase="review")


def test_playwright_report_and_cli_success_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(
        review.subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(
            stdout=json.dumps({"status": "PASS", "result": {"ready": True}}),
            stderr="",
            returncode=0,
        ),
    )
    assert review._run_playwright({}, phase="review")["status"] == "PASS"

    report = tmp_path / "report.json"
    review._write_report(report, {"status": "PASS"})
    assert json.loads(report.read_text()) == {"status": "PASS"}

    monkeypatch.setattr(
        review,
        "run_operational_log_review",
        lambda **_kwargs: {"status": "SOURCE_ADMITTED"},
    )
    assert review.main(("--summary", "--report", str(report))) == 0
    assert "source_admitted" in capsys.readouterr().out
