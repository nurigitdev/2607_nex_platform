from __future__ import annotations

import importlib.util
import inspect
from pathlib import Path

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
