#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET
from collections import Counter
from collections.abc import Mapping
from concurrent.futures import (
    Future,
    ThreadPoolExecutor,
    TimeoutError as FutureTimeoutError,
    as_completed,
)
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Callable, Sequence
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[2]
SHARED_SERVICE_ROOT = ROOT / "services" / "_shared"
if str(SHARED_SERVICE_ROOT) not in sys.path:  # pragma: no cover - direct CLI path
    sys.path.insert(0, str(SHARED_SERVICE_ROOT))

from nex_runtime.semantic_hashes import semantic_sha256_hash_ref  # noqa: E402
from run_tiered_quality_gate import SERVICE_PROFILES  # noqa: E402

INVENTORY_SCHEMA_VERSION = "nex.parallel_quality_test_inventory.v2"
ORCHESTRATOR_SCHEMA_VERSION = "nex.parallel_quality_owner_lanes.v1"
SERIAL_INTEGRATION_LANE = "serial-integration"
SERIAL_REPOSITORY_LANE = "serial-repository"
REPOSITORY_CONCURRENT_LANE = "repository-concurrent"
REPOSITORY_PROTECTED_LANE = "repository-protected"
REPOSITORY_MANIFEST_SCHEMA_VERSION = "nex.repository_test_ownership.v1"
REPOSITORY_MANIFEST_PATH = Path("scripts/quality/repository_test_ownership.v1.json")
CHECKPOINT_POST_OWNER_LANES = (
    SERIAL_INTEGRATION_LANE,
    REPOSITORY_CONCURRENT_LANE,
    REPOSITORY_PROTECTED_LANE,
)
FULL_POST_OWNER_PARALLEL_LANES = (
    SERIAL_INTEGRATION_LANE,
    REPOSITORY_CONCURRENT_LANE,
)
FULL_POST_OWNER_SERIAL_LANES = (
    REPOSITORY_PROTECTED_LANE,
)
POST_OWNER_WARMUP_ENV = "NEX_QUALITY_GATE_POST_OWNER_WARMUP_SECONDS"
DEFAULT_POST_OWNER_WARMUP_SECONDS = 300.0
MAX_POST_OWNER_WARMUP_SECONDS = 600.0
FULL_OWNER_DURATION_HINT_SECONDS: Mapping[str, float] = {
    "nex-ae-api": 899.986,
    "nex-cx": 472.020,
    "nex-eos": 411.370,
    "nex-ag": 332.706,
    "nex-oa": 309.558,
    "nex-runtime": 193.646,
    "nex-mo": 136.449,
    "nex-wc": 70.831,
    "nex-wa": 63.108,
}
EXECUTION_CLASSES = {
    "OWNER_SERVICE",
    "REPOSITORY_CONCURRENT",
    "SERIAL_INTEGRATION",
    "REPOSITORY_PROTECTED",
}
FULL_PROFILES = {"ca00i6", "ca00i7"}
INITIAL_OWNER_LANES = ("nex-ae-api", "nex-eos", "nex-wc", "nex-oa")
CHECKPOINT_STATEMENT_MIN = "95"
CHECKPOINT_BRANCH_MIN = "94"
RUN_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9._-]{0,95}$")
LANE_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
DATABASE_ENV_PATTERN = re.compile(r"\bNEX_[A-Z0-9_]+_DATABASE_URL\b")

REPOSITORY_OWNER_SOURCE_TOKENS: Mapping[str, tuple[str, ...]] = {
    "nex-ae-api": ("nex_ae_api", "services/nex-ae-api", "nex-ae-api"),
    "nex-ag": ("nex_ag", "services/nex-ag", "nex-ag"),
    "nex-cx": ("nex_cx", "services/nex-cx", "nex-cx"),
    "nex-eos": ("nex_eos", "services/nex-eos", "nex-eos"),
    "nex-mo": ("nex_mo", "services/nex-mo", "nex-mo"),
    "nex-oa": ("nex_oa", "services/nex-oa", "nex-oa"),
    "nex-runtime": ("nex_runtime", "services/_shared/nex_runtime"),
    "nex-wa": ("nex_wa", "services/nex-wa", "nex-wa"),
    "nex-hr": ("nex_hr", "services/nex-hr", "nex-hr"),
    "nex-wc": ("nex_wc", "services/nex-wc", "nex-wc"),
}

REPOSITORY_RISK_PATTERNS: Mapping[str, tuple[re.Pattern[str], ...]] = {
    "DATABASE_REFERENCE": (
        re.compile(r"\bpostgres(?:ql)?\b", re.IGNORECASE),
        re.compile(r"\b(?:[A-Z0-9_]+_)?TEST_DATABASE_URL\b"),
        re.compile(r"\bnex_[a-z0-9_]+_test\b", re.IGNORECASE),
    ),
    "DATABASE_MUTATION": (
        re.compile(
            r"\b(?:INSERT\s+INTO|UPDATE\s+\w+\s+SET|DELETE\s+FROM|TRUNCATE|DROP\s+TABLE|CREATE\s+TABLE)\b",
            re.IGNORECASE,
        ),
        re.compile(r"\.execute\s*\([^)]*(?:insert|update|delete|truncate)", re.IGNORECASE),
    ),
    "MIGRATION_OR_RESET": (
        re.compile(r"\balembic\b|\bmigration\b|\bmigrate\b", re.IGNORECASE),
        re.compile(r"\b(?:database_)?reset\b|\btruncate\b", re.IGNORECASE),
    ),
    "DOCKER_OR_COMPOSE": (
        re.compile(r"\bdocker\b|docker[- ]compose|compose\.ya?ml", re.IGNORECASE),
    ),
    "SHARED_PORT_OR_DAEMON": (
        re.compile(r"\b(?:localhost|127\.0\.0\.1)\b", re.IGNORECASE),
        re.compile(r"\b(?:port|daemon|server)\b", re.IGNORECASE),
    ),
    "BROWSER_OR_SCREENSHOT": (
        re.compile(r"\bplaywright\b|\bscreenshot\b|\bbrowser\b", re.IGNORECASE),
    ),
    "REMOTE_PROVIDER_OR_LIVE": (
        re.compile(r"\bvllm\b|remote[_ -]?provider|live[_ -]?(?:smoke|provider|journey)", re.IGNORECASE),
        re.compile(r"\bNEX_[A-Z0-9_]*(?:LIVE|VLLM|PROVIDER)[A-Z0-9_]*\b"),
    ),
    "PROCESS_OR_RESTART": (
        re.compile(r"\bsubprocess\b|\bPopen\b|\brestart\b", re.IGNORECASE),
    ),
    "REPORT_OR_SHARED_ARTIFACT": (
        re.compile(r"reports/|reports\\", re.IGNORECASE),
        re.compile(r"\b(?:write_text|write_bytes|unlink|rmtree|rename|replace)\b"),
    ),
}


@dataclass(frozen=True)
class TestAssignment:
    path: str
    lane: str
    reason: str
    candidate_owners: tuple[str, ...]
    execution_class: str
    resolved_owner: str | None


@dataclass(frozen=True)
class LaneArtifactPaths:
    run_id: str
    lane: str
    base_dir: Path
    raw_coverage: Path
    coverage_json: Path
    junit_xml: Path
    stdout_log: Path
    stderr_log: Path
    evidence_json: Path

    def relative_payload(self, root: Path) -> dict[str, str]:
        return {
            "run_id": self.run_id,
            "lane": self.lane,
            "base_dir": self.base_dir.relative_to(root).as_posix(),
            "raw_coverage": self.raw_coverage.relative_to(root).as_posix(),
            "coverage_json": self.coverage_json.relative_to(root).as_posix(),
            "junit_xml": self.junit_xml.relative_to(root).as_posix(),
            "stdout_log": self.stdout_log.relative_to(root).as_posix(),
            "stderr_log": self.stderr_log.relative_to(root).as_posix(),
            "evidence_json": self.evidence_json.relative_to(root).as_posix(),
        }


@dataclass(frozen=True)
class LaneExecutionPlan:
    lane: str
    tests: tuple[str, ...]
    command: tuple[str, ...]
    artifacts: LaneArtifactPaths


def discover_test_files(root: Path, *, tier: str) -> tuple[str, ...]:
    if tier not in {"checkpoint", "full"}:
        raise ValueError("tier must be checkpoint or full")
    tests_root = root / "tests"
    files = []
    for path in tests_root.rglob("test_*.py"):
        relative = path.relative_to(root).as_posix()
        if tier == "checkpoint" and _is_checkpoint_closure(relative):
            continue
        files.append(relative)
    return tuple(sorted(files))


def build_test_ownership_inventory(
    *,
    root: Path,
    tier: str,
    revision: str,
    generated_at: str | None = None,
) -> dict[str, object]:
    test_files = discover_test_files(root, tier=tier)
    profile_files = _profile_test_files(root)
    manifest_entries, manifest_digest = _load_repository_ownership_manifest(root)
    assignments: list[TestAssignment] = []
    source_unowned = 0
    source_multi_owned = 0
    observed_unowned_paths: set[str] = set()

    for path in test_files:
        candidates = tuple(
            service for service, files in profile_files.items() if path in files
        )
        if candidates == ("platform",):
            lane = SERIAL_INTEGRATION_LANE
            reason = "PLATFORM_CROSS_SERVICE"
            execution_class = "SERIAL_INTEGRATION"
            resolved_owner = None
        elif len(candidates) == 1:
            lane = candidates[0]
            reason = "OWNER_SERVICE_PROFILE"
            execution_class = "OWNER_SERVICE"
            resolved_owner = lane
        elif len(candidates) > 1:
            source_multi_owned += 1
            lane = SERIAL_INTEGRATION_LANE
            reason = "MULTI_OWNER_CROSS_SERVICE"
            execution_class = "SERIAL_INTEGRATION"
            resolved_owner = None
        else:
            source_unowned += 1
            observed_unowned_paths.add(path)
            manifest_entry = manifest_entries.get(path)
            if manifest_entry is None:
                raise ValueError(f"repository ownership manifest is missing: {path}")
            observation = _repository_risk_observation(root=root, path=path)
            _validate_repository_manifest_entry(
                path=path,
                entry=manifest_entry,
                observation=observation,
            )
            execution_class = str(manifest_entry["execution_class"])
            resolved_owner = manifest_entry["owner"]
            lane, reason = _manifest_lane_and_reason(
                execution_class=execution_class,
                owner=resolved_owner,
            )
        assignments.append(
            TestAssignment(
                path=path,
                lane=lane,
                reason=reason,
                candidate_owners=candidates,
                execution_class=execution_class,
                resolved_owner=resolved_owner,
            )
        )

    if tier == "full":
        stale_paths = sorted(set(manifest_entries) - observed_unowned_paths)
        if stale_paths:
            raise ValueError(
                "repository ownership manifest has stale paths: "
                + ", ".join(stale_paths)
            )

    assigned_paths = [item.path for item in assignments]
    assignment_counts = Counter(assigned_paths)
    resolved_missing = sorted(set(test_files) - set(assigned_paths))
    resolved_duplicates = sorted(
        path for path, count in assignment_counts.items() if count != 1
    )
    lane_counts = Counter(item.lane for item in assignments)
    stable_payload = {
        "schema_version": INVENTORY_SCHEMA_VERSION,
        "tier": tier,
        "revision": revision,
        "repository_manifest_digest": manifest_digest,
        "assignments": [asdict(item) for item in assignments],
        "repository_risk_inventory": _repository_risk_inventory(
            root=root,
            paths=tuple(sorted(observed_unowned_paths)),
        ),
    }
    repository_risk_inventory = stable_payload["repository_risk_inventory"]
    repository_risk_counts = Counter(
        signal
        for item in repository_risk_inventory
        for signal in item["risk_signals"]
    )
    repository_owner_hint_counts = Counter(
        owner
        for item in repository_risk_inventory
        for owner in item["owner_hints"]
    )
    evidence: dict[str, object] = {
        **stable_payload,
        "generated_at": generated_at or datetime.now(UTC).isoformat(),
        "test_file_count": len(test_files),
        "source_unowned_count": source_unowned,
        "source_multi_owned_count": source_multi_owned,
        "resolved_missing_count": len(resolved_missing),
        "resolved_duplicate_count": len(resolved_duplicates),
        "resolved_missing_paths": resolved_missing,
        "resolved_duplicate_paths": resolved_duplicates,
        "lane_counts": dict(sorted(lane_counts.items())),
        "repository_risk_counts": dict(sorted(repository_risk_counts.items())),
        "repository_owner_hint_counts": dict(
            sorted(repository_owner_hint_counts.items())
        ),
        "inventory_digest": semantic_sha256_hash_ref(stable_payload),
    }
    if resolved_missing or resolved_duplicates:  # pragma: no cover - defensive invariant
        raise ValueError("test ownership inventory is not exact-once")
    return evidence


def _repository_risk_inventory(
    *,
    root: Path,
    paths: Sequence[str],
) -> list[dict[str, object]]:
    return [_repository_risk_observation(root=root, path=path) for path in paths]


def _repository_risk_observation(*, root: Path, path: str) -> dict[str, object]:
    source = (root / path).read_text(encoding="utf-8")
    normalized_source = source.lower()
    owner_hints = tuple(
        owner
        for owner, tokens in REPOSITORY_OWNER_SOURCE_TOKENS.items()
        if any(token.lower() in normalized_source for token in tokens)
    )
    risk_signals = tuple(
        signal
        for signal, patterns in REPOSITORY_RISK_PATTERNS.items()
        if any(pattern.search(source) for pattern in patterns)
    )
    return {
        "path": path,
        "source_digest": semantic_sha256_hash_ref({"path": path, "source": source}),
        "owner_hints": list(owner_hints),
        "risk_signals": list(risk_signals),
        "manual_review_required": True,
    }


def _load_repository_ownership_manifest(
    root: Path,
) -> tuple[dict[str, dict[str, object]], str]:
    path = root / REPOSITORY_MANIFEST_PATH
    if not path.is_file():
        raise ValueError(f"repository ownership manifest is missing: {path}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError("repository ownership manifest is malformed") from exc
    if not isinstance(payload, dict):
        raise ValueError("repository ownership manifest must be an object")
    if payload.get("schema_version") != REPOSITORY_MANIFEST_SCHEMA_VERSION:
        raise ValueError("repository ownership manifest schema is unsupported")
    entries = payload.get("entries")
    if not isinstance(entries, list):
        raise ValueError("repository ownership manifest entries must be a list")
    resolved: dict[str, dict[str, object]] = {}
    for raw_entry in entries:
        if not isinstance(raw_entry, dict):
            raise ValueError("repository ownership manifest entry must be an object")
        entry_path = raw_entry.get("path")
        if not isinstance(entry_path, str) or not entry_path.startswith("tests/"):
            raise ValueError("repository ownership manifest path is invalid")
        if entry_path in resolved:
            raise ValueError(
                f"repository ownership manifest path is duplicated: {entry_path}"
            )
        resolved[entry_path] = raw_entry
    stable_payload = {
        "schema_version": payload["schema_version"],
        "entries": entries,
    }
    return resolved, semantic_sha256_hash_ref(stable_payload)


def _validate_repository_manifest_entry(
    *,
    path: str,
    entry: Mapping[str, object],
    observation: Mapping[str, object],
) -> None:
    execution_class = entry.get("execution_class")
    if execution_class not in EXECUTION_CLASSES:
        raise ValueError(f"repository ownership execution class is invalid: {path}")
    owner = entry.get("owner")
    if execution_class == "OWNER_SERVICE":
        if owner not in SERVICE_PROFILES or owner == "platform":
            raise ValueError(f"repository ownership service owner is invalid: {path}")
    elif owner is not None:
        raise ValueError(f"repository ownership owner must be null: {path}")
    rationale = entry.get("rationale")
    if not isinstance(rationale, str) or not rationale.strip():
        raise ValueError(f"repository ownership rationale is missing: {path}")
    if entry.get("source_digest") != observation["source_digest"]:
        raise ValueError(f"repository ownership source digest is stale: {path}")
    if entry.get("observed_risk_signals") != observation["risk_signals"]:
        raise ValueError(f"repository ownership risk signals are stale: {path}")


def _manifest_lane_and_reason(
    *,
    execution_class: str,
    owner: object,
) -> tuple[str, str]:
    if execution_class == "OWNER_SERVICE":
        return str(owner), "MANIFEST_OWNER_SERVICE"
    if execution_class == "REPOSITORY_CONCURRENT":
        return REPOSITORY_CONCURRENT_LANE, "MANIFEST_REPOSITORY_CONCURRENT"
    if execution_class == "SERIAL_INTEGRATION":
        return SERIAL_INTEGRATION_LANE, "MANIFEST_SERIAL_INTEGRATION"
    return REPOSITORY_PROTECTED_LANE, "MANIFEST_REPOSITORY_PROTECTED"


def write_inventory(path: Path, evidence: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(evidence, ensure_ascii=True, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def build_lane_artifact_paths(
    *, root: Path, run_id: str, lane: str
) -> LaneArtifactPaths:
    _validate_run_id(run_id)
    _validate_lane(lane)
    base = root / "reports" / "quality" / "parallel" / run_id / lane
    return LaneArtifactPaths(
        run_id=run_id,
        lane=lane,
        base_dir=base,
        raw_coverage=base / ".coverage",
        coverage_json=base / "coverage.json",
        junit_xml=base / "junit.xml",
        stdout_log=base / "stdout.log",
        stderr_log=base / "stderr.log",
        evidence_json=base / "evidence.json",
    )


def prepare_lane_artifacts(paths: LaneArtifactPaths) -> None:
    paths.base_dir.parent.mkdir(parents=True, exist_ok=True)
    paths.base_dir.mkdir(exist_ok=False)


def lane_environment(
    paths: LaneArtifactPaths, environ: dict[str, str] | None = None
) -> dict[str, str]:
    result = dict(os.environ if environ is None else environ)
    result.update(
        {
            "COVERAGE_FILE": str(paths.raw_coverage),
            "NEX_QUALITY_GATE_RUN_ID": paths.run_id,
            "NEX_QUALITY_GATE_LANE": paths.lane,
        }
    )
    return result


def validate_artifact_isolation(paths: Sequence[LaneArtifactPaths]) -> None:
    seen_lanes: set[tuple[str, str]] = set()
    seen_paths: set[Path] = set()
    for item in paths:
        lane_key = (item.run_id, item.lane)
        if lane_key in seen_lanes:
            raise ValueError(f"duplicate run/lane artifact assignment: {item.lane}")
        seen_lanes.add(lane_key)
        for path in (
            item.raw_coverage,
            item.coverage_json,
            item.junit_xml,
            item.stdout_log,
            item.stderr_log,
            item.evidence_json,
        ):
            resolved = path.resolve()
            if resolved in seen_paths:
                raise ValueError(f"artifact path collision: {path}")
            seen_paths.add(resolved)


def build_owner_lane_plan(
    *,
    root: Path,
    inventory: Mapping[str, object],
    run_id: str,
    lane: str,
    python_bin: str,
) -> LaneExecutionPlan:
    _validate_lane(lane)
    if lane in {
        SERIAL_INTEGRATION_LANE,
        SERIAL_REPOSITORY_LANE,
        REPOSITORY_CONCURRENT_LANE,
        REPOSITORY_PROTECTED_LANE,
    }:
        raise ValueError("owner lane plan cannot use a serial lane")
    return build_test_lane_plan(
        root=root,
        inventory=inventory,
        run_id=run_id,
        lane=lane,
        python_bin=python_bin,
    )


def build_test_lane_plan(
    *,
    root: Path,
    inventory: Mapping[str, object],
    run_id: str,
    lane: str,
    python_bin: str,
) -> LaneExecutionPlan:
    _validate_lane(lane)
    tests = tuple(
        str(item["path"])
        for item in inventory["assignments"]  # type: ignore[index,union-attr]
        if item["lane"] == lane  # type: ignore[index]
    )
    if not tests:
        raise ValueError(f"owner lane has no assigned tests: {lane}")
    artifacts = build_lane_artifact_paths(root=root, run_id=run_id, lane=lane)
    coverage_sources = (
        ("services", "providers")
        if inventory["tier"] == "checkpoint"
        else ("services", "scripts", "providers")
    )
    command = [python_bin, "-m", "pytest", "-q", *tests]
    command.extend(f"--cov={source}" for source in coverage_sources)
    command.extend(
        (
            "--cov-branch",
            "--cov-report=term-missing",
            f"--cov-report=json:{artifacts.coverage_json}",
            f"--junitxml={artifacts.junit_xml}",
        )
    )
    return LaneExecutionPlan(
        lane=lane,
        tests=tests,
        command=tuple(command),
        artifacts=artifacts,
    )


def execute_owner_service_lanes(
    *,
    root: Path,
    tier: str,
    run_id: str,
    lanes: Sequence[str] = INITIAL_OWNER_LANES,
    max_parallel: int = 4,
    python_bin: str = "./.venv/bin/python",
    revision: str | None = None,
    environ: Mapping[str, str] | None = None,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    clock: Callable[[], float] = time.monotonic,
) -> dict[str, object]:
    if not 1 <= max_parallel <= 8:
        raise ValueError("max_parallel must be between 1 and 8")
    ordered_lanes = _ordered_owner_lanes(lanes)
    inventory = build_test_ownership_inventory(
        root=root,
        tier=tier,
        revision=revision or _git_revision(root),
    )
    run_root = root / "reports" / "quality" / "parallel" / run_id
    write_inventory(run_root / "inventory.json", inventory)
    plans = [
        build_owner_lane_plan(
            root=root,
            inventory=inventory,
            run_id=run_id,
            lane=lane,
            python_bin=python_bin,
        )
        for lane in ordered_lanes
    ]
    validate_artifact_isolation([plan.artifacts for plan in plans])
    for plan in plans:
        prepare_lane_artifacts(plan.artifacts)

    started = clock()
    base_env = dict(os.environ if environ is None else environ)
    ae_started = threading.Event()
    results: dict[str, dict[str, object]] = {}
    with ThreadPoolExecutor(max_workers=min(max_parallel, len(plans))) as executor:
        futures: dict[Future[dict[str, object]], str] = {}
        first = plans[0]
        first_signal = ae_started if first.lane == "nex-ae-api" else None
        futures[
            executor.submit(
                _execute_lane_plan,
                first,
                root=root,
                environ=base_env,
                runner=runner,
                clock=clock,
                started_signal=first_signal,
            )
        ] = first.lane
        if first_signal is not None and not first_signal.wait(timeout=10):  # pragma: no cover - thread startup failure
            raise RuntimeError("AE owner lane did not start within 10 seconds")
        for plan in plans[1:]:
            futures[
                executor.submit(
                    _execute_lane_plan,
                    plan,
                    root=root,
                    environ=base_env,
                    runner=runner,
                    clock=clock,
                    started_signal=None,
                )
            ] = plan.lane
        for future in as_completed(futures):
            lane = futures[future]
            results[lane] = future.result()

    duration = max(0.0, clock() - started)
    ordered_results = [results[lane] for lane in ordered_lanes]
    evidence: dict[str, object] = {
        "schema_version": ORCHESTRATOR_SCHEMA_VERSION,
        "status": (
            "PASS" if all(item["status"] == "PASS" for item in ordered_results) else "FAIL"
        ),
        "tier": tier,
        "run_id": run_id,
        "revision": inventory["revision"],
        "inventory_digest": inventory["inventory_digest"],
        "lane_start_order": list(ordered_lanes),
        "max_parallel": max_parallel,
        "duration_seconds": round(duration, 3),
        "lanes": ordered_results,
    }
    write_inventory(run_root / "owner-lanes.json", evidence)
    return evidence


def execute_mixed_full_lanes(
    *,
    root: Path,
    inventory: Mapping[str, object],
    run_id: str,
    owner_lanes: Sequence[str],
    max_parallel: int,
    python_bin: str = "./.venv/bin/python",
    environ: Mapping[str, str] | None = None,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    clock: Callable[[], float] = time.monotonic,
) -> dict[str, object]:
    if max_parallel != 2:
        raise ValueError("mixed Full Gate requires exactly 2 pytest processes")
    ordered_owners = _ordered_full_owner_lanes(owner_lanes)
    lanes = [ordered_owners[0]]
    lane_counts = inventory["lane_counts"]
    if lane_counts.get(REPOSITORY_CONCURRENT_LANE, 0):  # type: ignore[union-attr]
        lanes.append(REPOSITORY_CONCURRENT_LANE)
    lanes.extend(ordered_owners[1:])
    plans = [
        build_test_lane_plan(
            root=root,
            inventory=inventory,
            run_id=run_id,
            lane=lane,
            python_bin=python_bin,
        )
        for lane in lanes
    ]
    validate_artifact_isolation([plan.artifacts for plan in plans])
    for plan in plans:
        prepare_lane_artifacts(plan.artifacts)

    run_root = root / "reports" / "quality" / "parallel" / run_id
    write_inventory(run_root / "inventory.json", dict(inventory))
    started = clock()
    base_env = dict(os.environ if environ is None else environ)
    start_events = {plans[0].lane: threading.Event()}
    if len(plans) > 1 and plans[1].lane == REPOSITORY_CONCURRENT_LANE:
        start_events[plans[1].lane] = threading.Event()
    results: dict[str, dict[str, object]] = {}
    actual_start_order: list[str] = []
    active_workers = 0
    maximum_active_workers = 0
    lock = threading.Lock()

    def execute(plan: LaneExecutionPlan) -> dict[str, object]:
        nonlocal active_workers, maximum_active_workers
        with lock:
            actual_start_order.append(plan.lane)
            active_workers += 1
            maximum_active_workers = max(maximum_active_workers, active_workers)
        try:
            return _execute_lane_plan(
                plan,
                root=root,
                environ=base_env,
                runner=runner,
                clock=clock,
                started_signal=start_events.get(plan.lane),
            )
        finally:
            with lock:
                active_workers -= 1

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures: dict[Future[dict[str, object]], str] = {}
        first = plans[0]
        futures[executor.submit(execute, first)] = first.lane
        if not start_events[first.lane].wait(timeout=10):  # pragma: no cover - thread startup failure
            raise RuntimeError("AE mixed lane did not start within 10 seconds")
        next_index = 1
        if len(plans) > 1 and plans[1].lane == REPOSITORY_CONCURRENT_LANE:
            repository = plans[1]
            futures[executor.submit(execute, repository)] = repository.lane
            if not start_events[repository.lane].wait(timeout=10):  # pragma: no cover - thread startup failure
                raise RuntimeError(
                    "repository-concurrent lane did not start within 10 seconds"
                )
            next_index = 2
        for plan in plans[next_index:]:
            futures[executor.submit(execute, plan)] = plan.lane
        for future in as_completed(futures):
            lane = futures[future]
            results[lane] = future.result()

    ordered_results = [results[lane] for lane in lanes]
    evidence: dict[str, object] = {
        "schema_version": "nex.parallel_quality_mixed_full_lanes.v1",
        "status": (
            "PASS" if all(item["status"] == "PASS" for item in ordered_results) else "FAIL"
        ),
        "tier": "full",
        "run_id": run_id,
        "revision": inventory["revision"],
        "inventory_digest": inventory["inventory_digest"],
        "planned_lane_order": lanes,
        "lane_start_order": actual_start_order,
        "max_parallel": 2,
        "maximum_active_workers": maximum_active_workers,
        "duration_seconds": round(max(0.0, clock() - started), 3),
        "lanes": ordered_results,
    }
    write_inventory(run_root / "mixed-lanes.json", evidence)
    return evidence


def execute_post_owner_parallel_lanes(
    *,
    root: Path,
    inventory: Mapping[str, object],
    run_id: str,
    lanes: Sequence[str] = FULL_POST_OWNER_PARALLEL_LANES,
    max_parallel: int,
    python_bin: str = "./.venv/bin/python",
    environ: Mapping[str, str] | None = None,
    warmup_seconds: float | None = None,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    clock: Callable[[], float] = time.monotonic,
) -> dict[str, object]:
    if max_parallel != 2:
        raise ValueError("post-owner parallel phase requires exactly 2 pytest processes")
    ordered_lanes = tuple(lanes)
    if ordered_lanes != FULL_POST_OWNER_PARALLEL_LANES:
        raise ValueError(
            "post-owner parallel lanes must be serial-integration and "
            "repository-concurrent"
        )
    base_env = dict(os.environ if environ is None else environ)
    admitted_warmup_seconds = _resolve_post_owner_warmup_seconds(
        environ=base_env,
        explicit=warmup_seconds,
    )
    plans = [
        build_test_lane_plan(
            root=root,
            inventory=inventory,
            run_id=run_id,
            lane=lane,
            python_bin=python_bin,
        )
        for lane in ordered_lanes
        if inventory["lane_counts"].get(lane, 0)  # type: ignore[union-attr]
    ]
    validate_artifact_isolation([plan.artifacts for plan in plans])
    for plan in plans:
        prepare_lane_artifacts(plan.artifacts)

    run_root = root / "reports" / "quality" / "parallel" / run_id
    started = clock()
    start_events = {plan.lane: threading.Event() for plan in plans}
    results: dict[str, dict[str, object]] = {}
    actual_start_order: list[str] = []
    active_workers = 0
    maximum_active_workers = 0
    lock = threading.Lock()

    def execute(plan: LaneExecutionPlan) -> dict[str, object]:
        nonlocal active_workers, maximum_active_workers
        with lock:
            actual_start_order.append(plan.lane)
            active_workers += 1
            maximum_active_workers = max(maximum_active_workers, active_workers)
        try:
            return _execute_lane_plan(
                plan,
                root=root,
                environ=base_env,
                runner=runner,
                clock=clock,
                started_signal=start_events[plan.lane],
            )
        finally:
            with lock:
                active_workers -= 1

    repository_start_reason = "NOT_PRESENT"
    warmup_elapsed_seconds = 0.0
    overlap_admitted = False
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures: dict[Future[dict[str, object]], str] = {}
        if plans:
            integration_plan = plans[0]
            integration_future = executor.submit(execute, integration_plan)
            futures[integration_future] = integration_plan.lane
            if not start_events[integration_plan.lane].wait(timeout=10):  # pragma: no cover
                raise RuntimeError(
                    f"{integration_plan.lane} did not start within 10 seconds"
                )
            warmup_started = clock()
            try:
                integration_result = integration_future.result(
                    timeout=admitted_warmup_seconds
                )
            except FutureTimeoutError:
                warmup_elapsed_seconds = max(0.0, clock() - warmup_started)
                if len(plans) > 1:
                    repository_start_reason = "WARMUP_ELAPSED"
                    overlap_admitted = True
                else:
                    repository_start_reason = "NOT_PRESENT"
            else:
                results[integration_plan.lane] = integration_result
                futures.pop(integration_future)
                warmup_elapsed_seconds = max(0.0, clock() - warmup_started)
                repository_start_reason = (
                    "INTEGRATION_COMPLETED"
                    if integration_result["status"] == "PASS"
                    else "INTEGRATION_FAILED"
                )

            if len(plans) > 1 and repository_start_reason != "INTEGRATION_FAILED":
                repository_plan = plans[1]
                repository_future = executor.submit(execute, repository_plan)
                futures[repository_future] = repository_plan.lane
                if not start_events[repository_plan.lane].wait(timeout=10):  # pragma: no cover
                    raise RuntimeError(
                        f"{repository_plan.lane} did not start within 10 seconds"
                    )
        for future in as_completed(futures):
            lane = futures[future]
            results[lane] = future.result()

    ordered_results = [results[plan.lane] for plan in plans if plan.lane in results]
    evidence: dict[str, object] = {
        "schema_version": "nex.parallel_quality_post_owner_dual_lane.v2",
        "status": (
            "PASS" if all(item["status"] == "PASS" for item in ordered_results) else "FAIL"
        ),
        "tier": "full",
        "run_id": run_id,
        "revision": inventory["revision"],
        "inventory_digest": inventory["inventory_digest"],
        "planned_lane_order": [plan.lane for plan in plans],
        "lane_start_order": actual_start_order,
        "max_parallel": 2,
        "maximum_active_workers": maximum_active_workers,
        "warmup_seconds": admitted_warmup_seconds,
        "warmup_elapsed_seconds": round(warmup_elapsed_seconds, 3),
        "repository_start_reason": repository_start_reason,
        "overlap_admitted": overlap_admitted,
        "duration_seconds": round(max(0.0, clock() - started), 3),
        "lanes": ordered_results,
    }
    write_inventory(run_root / "post-owner-parallel.json", evidence)
    return evidence


def _resolve_post_owner_warmup_seconds(
    *,
    environ: Mapping[str, str],
    explicit: float | None,
) -> float:
    raw: object = (
        explicit
        if explicit is not None
        else environ.get(
            POST_OWNER_WARMUP_ENV,
            str(DEFAULT_POST_OWNER_WARMUP_SECONDS),
        )
    )
    try:
        value = float(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError("post-owner warm-up must be a number") from exc
    if not math.isfinite(value) or not 0.0 <= value <= MAX_POST_OWNER_WARMUP_SECONDS:
        raise ValueError(
            "post-owner warm-up must be between 0 and "
            f"{MAX_POST_OWNER_WARMUP_SECONDS:g} seconds"
        )
    return value


def execute_parallel_checkpoint_gate(
    *,
    root: Path,
    run_id: str,
    max_parallel: int = 2,
    python_bin: str = "./.venv/bin/python",
    revision: str | None = None,
    environ: Mapping[str, str] | None = None,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    clock: Callable[[], float] = time.monotonic,
) -> dict[str, object]:
    gate_started = clock()
    revision_value = revision or _git_revision(root)
    inventory = build_test_ownership_inventory(
        root=root,
        tier="checkpoint",
        revision=revision_value,
    )
    lane_counts = inventory["lane_counts"]
    owner_lanes = tuple(
        lane
        for lane in SERVICE_PROFILES
        if lane != "platform" and lane_counts.get(lane, 0)  # type: ignore[union-attr]
    )
    owner_evidence = execute_owner_service_lanes(
        root=root,
        tier="checkpoint",
        run_id=run_id,
        lanes=owner_lanes,
        max_parallel=max_parallel,
        python_bin=python_bin,
        revision=revision_value,
        environ=environ,
        runner=runner,
        clock=clock,
    )
    run_root = root / "reports" / "quality" / "parallel" / run_id
    if owner_evidence["status"] != "PASS":
        return _write_checkpoint_result(
            root=root,
            run_root=run_root,
            run_id=run_id,
            revision=revision_value,
            inventory=inventory,
            owner_evidence=owner_evidence,
            serial_results=[],
            closure_results=[],
            combined_coverage=None,
            started=gate_started,
            clock=clock,
        )

    serial_results: list[dict[str, object]] = []
    serial_plans: list[LaneExecutionPlan] = []
    for lane in CHECKPOINT_POST_OWNER_LANES:
        if lane_counts.get(lane, 0):  # type: ignore[union-attr]
            plan = build_test_lane_plan(
                root=root,
                inventory=inventory,
                run_id=run_id,
                lane=lane,
                python_bin=python_bin,
            )
            prepare_lane_artifacts(plan.artifacts)
            serial_plans.append(plan)
            result = _execute_lane_plan(
                plan,
                root=root,
                environ=dict(os.environ if environ is None else environ),
                runner=runner,
                clock=clock,
                started_signal=None,
            )
            serial_results.append(result)
            if result["status"] != "PASS":
                return _write_checkpoint_result(
                    root=root,
                    run_root=run_root,
                    run_id=run_id,
                    revision=revision_value,
                    inventory=inventory,
                    owner_evidence=owner_evidence,
                    serial_results=serial_results,
                    closure_results=[],
                    combined_coverage=None,
                    started=gate_started,
                    clock=clock,
                )

    raw_coverage_paths = [
        root / str(item["artifacts"]["raw_coverage"])  # type: ignore[index]
        for item in owner_evidence["lanes"]  # type: ignore[union-attr]
    ] + [plan.artifacts.raw_coverage for plan in serial_plans]
    closure_dir = run_root / "closure"
    closure_dir.mkdir(exist_ok=False)
    combined_raw = closure_dir / ".coverage"
    combined_json = closure_dir / "coverage.json"
    closure_results = _execute_logged_commands(
        commands=_checkpoint_closure_commands(
            python_bin=python_bin,
            combined_raw=combined_raw,
            combined_json=combined_json,
            raw_coverage_paths=raw_coverage_paths,
        ),
        root=root,
        environ=dict(os.environ if environ is None else environ),
        stdout_path=closure_dir / "stdout.log",
        stderr_path=closure_dir / "stderr.log",
        runner=runner,
        clock=clock,
    )
    closure_passed = all(item["exit_code"] == 0 for item in closure_results)
    return _write_checkpoint_result(
        root=root,
        run_root=run_root,
        run_id=run_id,
        revision=revision_value,
        inventory=inventory,
        owner_evidence=owner_evidence,
        serial_results=serial_results,
        closure_results=closure_results,
        combined_coverage=(
            combined_json.relative_to(root).as_posix() if closure_passed else None
        ),
        started=gate_started,
        clock=clock,
    )


def _checkpoint_closure_commands(
    *,
    python_bin: str,
    combined_raw: Path,
    combined_json: Path,
    raw_coverage_paths: Sequence[Path],
) -> tuple[tuple[str, ...], ...]:
    return (
        (
            python_bin,
            "-m",
            "coverage",
            "combine",
            "--keep",
            f"--data-file={combined_raw}",
            *(str(path) for path in raw_coverage_paths),
        ),
        (
            python_bin,
            "-m",
            "coverage",
            "json",
            f"--data-file={combined_raw}",
            "-o",
            str(combined_json),
        ),
        (
            python_bin,
            "scripts/quality/check_coverage_thresholds.py",
            str(combined_json),
            CHECKPOINT_STATEMENT_MIN,
            CHECKPOINT_BRANCH_MIN,
        ),
        (python_bin, "scripts/quality/validate_contracts.py"),
        (
            python_bin,
            "scripts/quality/run_golden_journey_transition_audit.py",
            "--summary",
        ),
        (
            python_bin,
            "scripts/quality/run_demo_product_dependency_audit.py",
            "--summary",
        ),
    )


def _execute_logged_commands(
    *,
    commands: Sequence[Sequence[str]],
    root: Path,
    environ: Mapping[str, str],
    stdout_path: Path,
    stderr_path: Path,
    runner: Callable[..., subprocess.CompletedProcess[str]],
    clock: Callable[[], float],
) -> list[dict[str, object]]:
    results: list[dict[str, object]] = []
    with stdout_path.open("w", encoding="utf-8") as stdout_file:
        with stderr_path.open("w", encoding="utf-8") as stderr_file:
            for index, command in enumerate(commands, start=1):
                started = clock()
                completed = runner(
                    tuple(command),
                    cwd=root,
                    env=dict(environ),
                    stdout=stdout_file,
                    stderr=stderr_file,
                    text=True,
                    check=False,
                )
                results.append(
                    {
                        "index": index,
                        "label": _command_label(command),
                        "duration_seconds": round(max(0.0, clock() - started), 3),
                        "exit_code": int(completed.returncode),
                    }
                )
                if completed.returncode != 0:
                    break
    return results


def _write_checkpoint_result(
    *,
    root: Path,
    run_root: Path,
    run_id: str,
    revision: str,
    inventory: Mapping[str, object],
    owner_evidence: Mapping[str, object],
    serial_results: Sequence[Mapping[str, object]],
    closure_results: Sequence[Mapping[str, object]],
    combined_coverage: str | None,
    started: float,
    clock: Callable[[], float],
) -> dict[str, object]:
    passed = (
        owner_evidence["status"] == "PASS"
        and all(item["status"] == "PASS" for item in serial_results)
        and len(serial_results)
        == sum(
            1
            for lane in CHECKPOINT_POST_OWNER_LANES
            if inventory["lane_counts"].get(lane, 0)  # type: ignore[union-attr]
        )
        and len(closure_results) == 6
        and all(item["exit_code"] == 0 for item in closure_results)
        and combined_coverage is not None
    )
    evidence: dict[str, object] = {
        "schema_version": "nex.parallel_checkpoint_gate.v1",
        "status": "PASS" if passed else "FAIL",
        "tier": "checkpoint",
        "run_id": run_id,
        "revision": revision,
        "inventory_digest": inventory["inventory_digest"],
        "test_file_count": inventory["test_file_count"],
        "owner_lanes": owner_evidence,
        "serial_lanes": list(serial_results),
        "closure_commands": list(closure_results),
        "combined_coverage": combined_coverage,
        "duration_seconds": round(max(0.0, clock() - started), 3),
        "serial_fallback": "scripts/quality/run_checkpoint_gate.sh",
    }
    write_inventory(run_root / "checkpoint.json", evidence)
    write_inventory(
        root / "reports" / "quality" / "checkpoint-parallel-latest.json", evidence
    )
    return evidence


def execute_parallel_full_test_phase(
    *,
    root: Path,
    run_id: str,
    report_dir: Path,
    max_parallel: int = 4,
    full_profile: str = "ca00i7",
    python_bin: str = "./.venv/bin/python",
    revision: str | None = None,
    environ: Mapping[str, str] | None = None,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    clock: Callable[[], float] = time.monotonic,
) -> dict[str, object]:
    if full_profile not in FULL_PROFILES:
        raise ValueError("full_profile must be ca00i6 or ca00i7")
    phase_started = clock()
    revision_value = revision or _git_revision(root)
    inventory = build_test_ownership_inventory(
        root=root,
        tier="full",
        revision=revision_value,
    )
    lane_counts = inventory["lane_counts"]
    owner_lanes = tuple(
        lane
        for lane in SERVICE_PROFILES
        if lane != "platform" and lane_counts.get(lane, 0)  # type: ignore[union-attr]
    )
    owner_evidence = execute_owner_service_lanes(
        root=root,
        tier="full",
        run_id=run_id,
        lanes=owner_lanes,
        max_parallel=max_parallel,
        python_bin=python_bin,
        revision=revision_value,
        environ=environ,
        runner=runner,
        clock=clock,
    )
    post_owner_parallel_evidence: Mapping[str, object] | None = None
    post_owner_lanes = (
        FULL_POST_OWNER_SERIAL_LANES
        if full_profile == "ca00i7"
        else CHECKPOINT_POST_OWNER_LANES
    )
    run_root = root / "reports" / "quality" / "parallel" / run_id
    if owner_evidence["status"] != "PASS":
        return _write_full_test_phase_result(
            root=root,
            run_root=run_root,
            run_id=run_id,
            revision=revision_value,
            inventory=inventory,
            owner_evidence=owner_evidence,
            serial_results=[],
            closure_results=[],
            combined_coverage=None,
            combined_junit=None,
            full_profile=full_profile,
            expected_result_lanes=CHECKPOINT_POST_OWNER_LANES,
            post_owner_parallel_evidence=post_owner_parallel_evidence,
            started=phase_started,
            clock=clock,
        )

    serial_results: list[dict[str, object]] = []
    if full_profile == "ca00i7":
        post_owner_parallel_evidence = execute_post_owner_parallel_lanes(
            root=root,
            inventory=inventory,
            run_id=run_id,
            max_parallel=max_parallel,
            python_bin=python_bin,
            environ=environ,
            runner=runner,
            clock=clock,
        )
        serial_results.extend(post_owner_parallel_evidence["lanes"])  # type: ignore[arg-type]
        if post_owner_parallel_evidence["status"] != "PASS":
            return _write_full_test_phase_result(
                root=root,
                run_root=run_root,
                run_id=run_id,
                revision=revision_value,
                inventory=inventory,
                owner_evidence=owner_evidence,
                serial_results=serial_results,
                closure_results=[],
                combined_coverage=None,
                combined_junit=None,
                full_profile=full_profile,
                expected_result_lanes=CHECKPOINT_POST_OWNER_LANES,
                post_owner_parallel_evidence=post_owner_parallel_evidence,
                started=phase_started,
                clock=clock,
            )
    for lane in post_owner_lanes:
        if not lane_counts.get(lane, 0):  # type: ignore[union-attr]
            continue
        plan = build_test_lane_plan(
            root=root,
            inventory=inventory,
            run_id=run_id,
            lane=lane,
            python_bin=python_bin,
        )
        prepare_lane_artifacts(plan.artifacts)
        result = _execute_lane_plan(
            plan,
            root=root,
            environ=dict(os.environ if environ is None else environ),
            runner=runner,
            clock=clock,
            started_signal=None,
        )
        serial_results.append(result)
        if result["status"] != "PASS":
            return _write_full_test_phase_result(
                root=root,
                run_root=run_root,
                run_id=run_id,
                revision=revision_value,
                inventory=inventory,
                owner_evidence=owner_evidence,
                serial_results=serial_results,
                closure_results=[],
                combined_coverage=None,
                combined_junit=None,
                full_profile=full_profile,
                expected_result_lanes=CHECKPOINT_POST_OWNER_LANES,
                post_owner_parallel_evidence=post_owner_parallel_evidence,
                started=phase_started,
                clock=clock,
            )

    report_dir.mkdir(parents=True, exist_ok=True)
    coverage_json = report_dir / "coverage.json"
    junit_xml = report_dir / "junit.xml"
    for stale in (coverage_json, junit_xml):
        stale.unlink(missing_ok=True)

    raw_coverage_paths = [
        root / str(item["artifacts"]["raw_coverage"])  # type: ignore[index]
        for item in owner_evidence["lanes"]  # type: ignore[union-attr]
    ] + [
        root / str(item["artifacts"]["raw_coverage"])  # type: ignore[index]
        for item in serial_results
    ]
    junit_paths = [
        root / str(item["artifacts"]["junit_xml"])  # type: ignore[index]
        for item in owner_evidence["lanes"]  # type: ignore[union-attr]
    ] + [
        root / str(item["artifacts"]["junit_xml"])  # type: ignore[index]
        for item in serial_results
    ]
    closure_dir = run_root / "full-test-closure"
    closure_dir.mkdir(exist_ok=False)
    combined_raw = closure_dir / ".coverage"
    closure_results = _execute_logged_commands(
        commands=_full_test_phase_closure_commands(
            python_bin=python_bin,
            combined_raw=combined_raw,
            combined_json=coverage_json,
            raw_coverage_paths=raw_coverage_paths,
        ),
        root=root,
        environ=dict(os.environ if environ is None else environ),
        stdout_path=closure_dir / "stdout.log",
        stderr_path=closure_dir / "stderr.log",
        runner=runner,
        clock=clock,
    )
    closure_passed = (
        len(closure_results) == 2
        and all(item["exit_code"] == 0 for item in closure_results)
    )
    if closure_passed:
        merge_junit_reports(junit_paths, junit_xml)
    return _write_full_test_phase_result(
        root=root,
        run_root=run_root,
        run_id=run_id,
        revision=revision_value,
        inventory=inventory,
        owner_evidence=owner_evidence,
        serial_results=serial_results,
        closure_results=closure_results,
        combined_coverage=(
            coverage_json.relative_to(root).as_posix() if closure_passed else None
        ),
        combined_junit=(
            junit_xml.relative_to(root).as_posix() if closure_passed else None
        ),
        full_profile=full_profile,
        expected_result_lanes=CHECKPOINT_POST_OWNER_LANES,
        post_owner_parallel_evidence=post_owner_parallel_evidence,
        started=phase_started,
        clock=clock,
    )


def _full_test_phase_closure_commands(
    *,
    python_bin: str,
    combined_raw: Path,
    combined_json: Path,
    raw_coverage_paths: Sequence[Path],
) -> tuple[tuple[str, ...], ...]:
    return (
        (
            python_bin,
            "-m",
            "coverage",
            "combine",
            "--keep",
            f"--data-file={combined_raw}",
            *(str(path) for path in raw_coverage_paths),
        ),
        (
            python_bin,
            "-m",
            "coverage",
            "json",
            f"--data-file={combined_raw}",
            "-o",
            str(combined_json),
        ),
    )


def merge_junit_reports(sources: Sequence[Path], destination: Path) -> int:
    if not sources:
        raise ValueError("at least one JUnit source is required")
    output = ET.Element("testsuites")
    totals: dict[str, float] = {
        "tests": 0,
        "errors": 0,
        "failures": 0,
        "skipped": 0,
        "time": 0.0,
    }
    for source in sources:
        if not source.is_file():
            raise ValueError(f"JUnit source is missing: {source}")
        try:
            source_root = ET.parse(source).getroot()
        except ET.ParseError as exc:
            raise ValueError(f"JUnit source is malformed: {source}") from exc
        suites = (
            [source_root]
            if source_root.tag == "testsuite"
            else list(source_root.findall("testsuite"))
        )
        if not suites:
            raise ValueError(f"JUnit source has no test suites: {source}")
        for suite in suites:
            output.append(suite)
            for key in ("tests", "errors", "failures", "skipped"):
                totals[key] += int(suite.attrib.get(key, "0"))
            totals["time"] += float(suite.attrib.get("time", "0"))
    for key in ("tests", "errors", "failures", "skipped"):
        output.set(key, str(int(totals[key])))
    output.set("time", f"{totals['time']:.6f}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(output).write(
        destination,
        encoding="utf-8",
        xml_declaration=True,
    )
    return int(totals["tests"])


def _write_full_test_phase_result(
    *,
    root: Path,
    run_root: Path,
    run_id: str,
    revision: str,
    inventory: Mapping[str, object],
    owner_evidence: Mapping[str, object],
    serial_results: Sequence[Mapping[str, object]],
    closure_results: Sequence[Mapping[str, object]],
    combined_coverage: str | None,
    combined_junit: str | None,
    full_profile: str,
    expected_result_lanes: Sequence[str],
    post_owner_parallel_evidence: Mapping[str, object] | None,
    started: float,
    clock: Callable[[], float],
) -> dict[str, object]:
    passed = (
        owner_evidence["status"] == "PASS"
        and all(item["status"] == "PASS" for item in serial_results)
        and len(serial_results)
        == sum(
            1
            for lane in expected_result_lanes
            if inventory["lane_counts"].get(lane, 0)  # type: ignore[union-attr]
        )
        and len(closure_results) == 2
        and all(item["exit_code"] == 0 for item in closure_results)
        and combined_coverage is not None
        and combined_junit is not None
    )
    evidence: dict[str, object] = {
        "schema_version": "nex.parallel_full_test_phase.v2",
        "status": "PASS" if passed else "FAIL",
        "tier": "full",
        "run_id": run_id,
        "revision": revision,
        "inventory_digest": inventory["inventory_digest"],
        "test_file_count": inventory["test_file_count"],
        "full_profile": full_profile,
        "owner_lanes": owner_evidence,
        "mixed_lanes": owner_evidence,
        "post_owner_parallel_lanes": post_owner_parallel_evidence,
        "serial_lanes": list(serial_results),
        "closure_commands": list(closure_results),
        "combined_coverage": combined_coverage,
        "combined_junit": combined_junit,
        "duration_seconds": round(max(0.0, clock() - started), 3),
        "serial_fallback": (
            "NEX_QUALITY_GATE_EXECUTION=serial "
            "scripts/quality/run_quality_gate.sh"
        ),
    }
    write_inventory(run_root / "full-test-phase.json", evidence)
    write_inventory(
        root / "reports" / "quality" / "full-test-phase-parallel-latest.json",
        evidence,
    )
    return evidence


def _command_label(command: Sequence[str]) -> str:
    for item in command[1:]:
        if item in {"combine", "json"} or item.endswith((".py", ".sh")):
            return Path(item).name
    return Path(command[0]).name


def _execute_lane_plan(
    plan: LaneExecutionPlan,
    *,
    root: Path,
    environ: Mapping[str, str],
    runner: Callable[..., subprocess.CompletedProcess[str]],
    clock: Callable[[], float],
    started_signal: threading.Event | None,
) -> dict[str, object]:
    env = lane_environment(plan.artifacts, dict(environ))
    database_admission = _validate_lane_database_environment(
        root=root,
        plan=plan,
        environ=env,
    )
    started = clock()
    with plan.artifacts.stdout_log.open("w", encoding="utf-8") as stdout_file:
        with plan.artifacts.stderr_log.open("w", encoding="utf-8") as stderr_file:
            if started_signal is not None:
                started_signal.set()
            completed = runner(
                plan.command,
                cwd=root,
                env=env,
                stdout=stdout_file,
                stderr=stderr_file,
                text=True,
                check=False,
            )
    duration = max(0.0, clock() - started)
    evidence: dict[str, object] = {
        "status": "PASS" if completed.returncode == 0 else "FAIL",
        "lane": plan.lane,
        "test_file_count": len(plan.tests),
        "exit_code": int(completed.returncode),
        "duration_seconds": round(duration, 3),
        "database_admission": database_admission,
        "artifacts": plan.artifacts.relative_payload(root),
        "command_digest": semantic_sha256_hash_ref(list(plan.command)),
    }
    write_inventory(plan.artifacts.evidence_json, evidence)
    return evidence


def _validate_lane_database_environment(
    *,
    root: Path,
    plan: LaneExecutionPlan,
    environ: Mapping[str, str],
) -> dict[str, object]:
    if plan.lane != REPOSITORY_PROTECTED_LANE:
        return {"status": "NOT_REQUIRED", "checked_database_envs": []}
    referenced_keys = sorted(
        {
            key
            for path in plan.tests
            for key in DATABASE_ENV_PATTERN.findall(
                (root / path).read_text(encoding="utf-8")
            )
        }
    )
    checked: list[dict[str, str]] = []
    for key in referenced_keys:
        value = environ.get(key)
        if not value:
            continue
        database_name = _postgres_database_name(value)
        if database_name.endswith("_dev"):
            raise ValueError(
                f"protected repository lane rejects development database: {key}"
            )
        if key.endswith("_TEST_DATABASE_URL") and not database_name.endswith("_test"):
            raise ValueError(
                f"protected repository test database must end with _test: {key}"
            )
        checked.append({"env": key, "database": database_name})
    return {
        "status": "PASS",
        "checked_database_envs": checked,
        "referenced_database_env_count": len(referenced_keys),
    }


def _postgres_database_name(value: str) -> str:
    parsed = urlparse(value)
    if parsed.scheme not in {"postgresql", "postgresql+psycopg"}:
        raise ValueError("protected repository database URL must be PostgreSQL")
    database_name = parsed.path.lstrip("/").split("?", 1)[0]
    if not database_name:
        raise ValueError("protected repository database URL has no database name")
    return database_name


def _ordered_owner_lanes(lanes: Sequence[str]) -> tuple[str, ...]:
    unique = tuple(dict.fromkeys(lanes))
    if not unique:
        raise ValueError("at least one owner lane is required")
    for lane in unique:
        _validate_lane(lane)
        if lane in {
            SERIAL_INTEGRATION_LANE,
            SERIAL_REPOSITORY_LANE,
            REPOSITORY_CONCURRENT_LANE,
            REPOSITORY_PROTECTED_LANE,
        }:
            raise ValueError("serial lanes are not owner-service lanes")
    if "nex-ae-api" in unique:
        return ("nex-ae-api", *(lane for lane in unique if lane != "nex-ae-api"))
    return unique


def _ordered_full_owner_lanes(lanes: Sequence[str]) -> tuple[str, ...]:
    ordered = _ordered_owner_lanes(lanes)
    first = ordered[0]
    remaining = sorted(
        ordered[1:],
        key=lambda lane: (-FULL_OWNER_DURATION_HINT_SECONDS.get(lane, 0.0), lane),
    )
    return (first, *remaining)


def _validate_run_id(value: str) -> str:
    if RUN_ID_PATTERN.fullmatch(value) is None:
        raise ValueError("run_id must be a safe lowercase identifier")
    return value


def _validate_lane(value: str) -> str:
    admitted = {
        *SERVICE_PROFILES,
        SERIAL_INTEGRATION_LANE,
        SERIAL_REPOSITORY_LANE,
        REPOSITORY_CONCURRENT_LANE,
        REPOSITORY_PROTECTED_LANE,
    }
    if LANE_PATTERN.fullmatch(value) is None or value not in admitted:
        raise ValueError(f"unsupported quality gate lane: {value}")
    return value


def _profile_test_files(root: Path) -> dict[str, frozenset[str]]:
    result: dict[str, frozenset[str]] = {}
    for service, profile in SERVICE_PROFILES.items():
        files: set[str] = set()
        for pattern in profile.test_patterns:
            files.update(
                path.relative_to(root).as_posix()
                for path in (root / "tests").glob(pattern)
                if path.is_file()
            )
        files.update(path for path in profile.owned_tests if (root / path).is_file())
        result[service] = frozenset(files)
    return result


def _is_checkpoint_closure(path: str) -> bool:
    parsed = Path(path)
    return (
        parsed.parent == Path("tests")
        and parsed.name.startswith("test_s")
        and parsed.name.endswith("_closure.py")
    )


def _git_revision(
    root: Path,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> str:
    completed = runner(
        ("git", "rev-parse", "HEAD"),
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    )
    revision = completed.stdout.strip()
    if not revision:
        raise ValueError("repository revision is empty")
    return revision


def _validated_output(root: Path, raw: str) -> Path:
    relative = Path(raw)
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("output must be repository-relative")
    if relative.suffix != ".json" or relative.parts[:3] != (
        "reports",
        "quality",
        "parallel",
    ):
        raise ValueError("output must be a reports/quality/parallel/*.json path")
    return root / relative


def _validated_report_dir(root: Path, raw: str) -> Path:
    candidate = Path(raw)
    resolved = (
        candidate.resolve()
        if candidate.is_absolute()
        else (root / candidate).resolve()
    )
    try:
        relative = resolved.relative_to(root.resolve())
    except ValueError as exc:
        raise ValueError("report directory must be inside the repository") from exc
    if not relative.parts or relative.parts[0] != "reports":
        raise ValueError("report directory must be below reports/")
    return resolved


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="command", required=True)
    inventory = subparsers.add_parser("inventory")
    inventory.add_argument(
        "--tier", choices=("checkpoint", "full"), required=True
    )
    inventory.add_argument("--output", required=True)
    inventory.add_argument("--summary", action="store_true")
    run = subparsers.add_parser("run-owner-lanes")
    run.add_argument("--tier", choices=("checkpoint", "full"), required=True)
    run.add_argument("--run-id", required=True)
    run.add_argument("--lane", action="append", default=[])
    run.add_argument("--max-parallel", type=int, default=4)
    run.add_argument("--summary", action="store_true")
    checkpoint = subparsers.add_parser("checkpoint")
    checkpoint.add_argument("--run-id")
    checkpoint.add_argument("--max-parallel", type=int, default=2)
    checkpoint.add_argument("--summary", action="store_true")
    full_test = subparsers.add_parser("full-test-phase")
    full_test.add_argument("--run-id")
    full_test.add_argument("--max-parallel", type=int, default=4)
    full_test.add_argument(
        "--full-profile", choices=tuple(sorted(FULL_PROFILES)), default="ca00i7"
    )
    full_test.add_argument("--report-dir", default="reports/coverage")
    full_test.add_argument("--summary", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "inventory":
            output = _validated_output(ROOT, args.output)
            evidence = build_test_ownership_inventory(
                root=ROOT,
                tier=args.tier,
                revision=_git_revision(ROOT),
            )
            write_inventory(output, evidence)
        elif args.command == "run-owner-lanes":
            evidence = execute_owner_service_lanes(
                root=ROOT,
                tier=args.tier,
                run_id=_validate_run_id(args.run_id),
                lanes=tuple(args.lane) or INITIAL_OWNER_LANES,
                max_parallel=args.max_parallel,
                python_bin=os.environ.get("PYTHON_BIN", "./.venv/bin/python"),
            )
        elif args.command == "checkpoint":
            revision = _git_revision(ROOT)
            evidence = execute_parallel_checkpoint_gate(
                root=ROOT,
                run_id=(
                    _validate_run_id(args.run_id)
                    if args.run_id
                    else _default_run_id("checkpoint", revision)
                ),
                max_parallel=args.max_parallel,
                python_bin=os.environ.get("PYTHON_BIN", "./.venv/bin/python"),
                revision=revision,
            )
        else:
            revision = _git_revision(ROOT)
            evidence = execute_parallel_full_test_phase(
                root=ROOT,
                run_id=(
                    _validate_run_id(args.run_id)
                    if args.run_id
                    else _default_run_id("full", revision)
                ),
                report_dir=_validated_report_dir(ROOT, args.report_dir),
                max_parallel=args.max_parallel,
                full_profile=args.full_profile,
                python_bin=os.environ.get("PYTHON_BIN", "./.venv/bin/python"),
                revision=revision,
            )
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"parallel_quality_gate=fail error={type(exc).__name__}")
        return 1
    if args.summary:
        if args.command == "inventory":
            print(
                "parallel_quality_inventory=pass "
                f"tier={args.tier} tests={evidence['test_file_count']} "
                f"source_unowned={evidence['source_unowned_count']} "
                f"source_multi_owned={evidence['source_multi_owned_count']} "
                f"resolved_missing={evidence['resolved_missing_count']} "
                f"resolved_duplicate={evidence['resolved_duplicate_count']}"
            )
        elif args.command == "run-owner-lanes":
            print(
                "parallel_owner_lanes="
                f"{str(evidence['status']).lower()} tier={args.tier} "
                f"lanes={len(evidence['lanes'])} "
                f"duration={evidence['duration_seconds']}s"
            )
        elif args.command == "checkpoint":
            print(
                "parallel_checkpoint_gate="
                f"{str(evidence['status']).lower()} "
                f"tests={evidence['test_file_count']} "
                f"duration={evidence['duration_seconds']}s"
            )
        else:
            print(
                "parallel_full_test_phase="
                f"{str(evidence['status']).lower()} "
                f"tests={evidence['test_file_count']} "
                f"duration={evidence['duration_seconds']}s"
            )
    else:
        print(json.dumps(evidence, indent=2, sort_keys=True))
    return 0 if evidence.get("status", "PASS") == "PASS" else 1


def _default_run_id(prefix: str, revision: str) -> str:
    timestamp = datetime.now(UTC).strftime("%Y%m%dt%H%M%Sz").lower()
    return _validate_run_id(f"{prefix}-{timestamp}-{revision[:8].lower()}")


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
