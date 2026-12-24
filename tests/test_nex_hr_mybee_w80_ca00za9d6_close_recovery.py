from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest
import yaml
from nex_hr.attendance_commands import AttendancePeriodCommand
from nex_hr.daily_attendance import DailyAttendanceError
from nex_hr.monthly_attendance import MonthlyAttendanceError
from sqlalchemy.exc import SQLAlchemyError
from test_nex_hr_mybee_w80_ca00za9d1_authority_composition import (
    EMPLOYEE,
    NOW,
    TENANT,
    confirmed_month_payload,
    day_payload,
    invoke,
    month_payload,
    wire_runtime,
)


def month(commands, method, payload, actor="actor"):
    return commands.month(
        method, tenant_id=TENANT, actor_subject_id=actor, payload=payload
    )


@pytest.mark.parametrize(
    "changes",
    [
        {},
        {"policy_hash": "sha256:" + "1" * 64},
        {"period_end": "2026-11-29"},
        {"period_start": "2026-11-02"},
    ],
)
def test_close_requires_typed_explicit_current_preview(changes):
    commands, _ = wire_runtime()
    with pytest.raises(MonthlyAttendanceError):
        month(commands, "close", {**month_payload(), **changes})
    assert not commands.monthly.store.closes


def test_changed_daily_materialization_invalidates_confirmed_preview():
    commands, _ = wire_runtime()
    payload = confirmed_month_payload(commands)
    commands.monthly.source.rows[0]["semantic_hash"] = "sha256:" + "7" * 64
    with pytest.raises(MonthlyAttendanceError) as rejected:
        month(commands, "close", payload)
    assert rejected.value.code == "ATTENDANCE_PREVIEW_STALE"
    assert not commands.monthly.store.closes


def test_policy_identity_drift_requires_new_reconciled_day_not_only_same_minutes():
    commands, _ = wire_runtime()
    commands.monthly.source.schedules[0]["policy"]["policy_id"] = "new-policy"
    result = month(commands, "preview", month_payload())
    assert not result["ready_to_close"]
    with pytest.raises(MonthlyAttendanceError):
        month(
            commands,
            "close",
            {**month_payload(), "expected_preview_hash": result["preview_hash"]},
        )


def test_canonical_period_contract_preserves_typed_properties_and_confirmation():
    path = Path(__file__).resolve().parents[1] / "contracts/openapi/nex-hr.openapi.yaml"
    spec = yaml.safe_load(path.read_text())
    canonical = spec["components"]["schemas"]["AttendancePeriodCommand"]
    runtime = AttendancePeriodCommand.model_json_schema()
    assert canonical["additionalProperties"] is runtime["additionalProperties"] is False
    assert set(canonical["properties"]) == set(runtime["properties"])
    assert canonical["required"] == runtime["required"]
    for route, required in (
        ("close", "expected_preview_hash"),
        ("reopen", "expected_close_id"),
    ):
        body = spec["paths"]["/internal/v1/attendance-periods:" + route]["post"][
            "requestBody"
        ]
        assert (
            required
            in body["content"]["application/json"]["schema"]["allOf"][1]["required"]
        )


def test_exact_committed_replay_returns_frozen_result_even_after_source_changes():
    commands, _ = wire_runtime()
    payload = confirmed_month_payload(commands)
    first = month(commands, "close", payload)
    commands.monthly.source.rows[0]["semantic_hash"] = "sha256:" + "7" * 64
    replay = month(commands, "close", payload)
    assert {k: v for k, v in first.items() if k != "replayed"} == {
        k: v for k, v in replay.items() if k != "replayed"
    }
    assert replay["replayed"]
    with pytest.raises(MonthlyAttendanceError):
        month(commands, "close", payload, actor="another")


def test_concurrent_close_replay_has_one_header_and_one_capacity_set():
    commands, _ = wire_runtime()
    payload = confirmed_month_payload(commands)
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: month(commands, "close", payload), range(8)))
    assert len({item["close_id"] for item in results}) == 1
    assert (
        len(commands.monthly.store.closes) == len(commands.monthly.store.snapshots) == 1
    )
    with pytest.raises(MonthlyAttendanceError):
        month(commands, "close", {**payload, "operation_id": "new-close"})


@pytest.mark.parametrize(
    "changes,code",
    [
        ({}, "PERIOD_REOPEN_CONFIRMATION_REQUIRED"),
        ({"expected_close_id": "wrong"}, "ATTENDANCE_REOPEN_STALE"),
    ],
)
def test_reopen_requires_latest_close_and_reason(changes, code):
    commands, _ = wire_runtime()
    invoke(commands, "month")
    with pytest.raises(MonthlyAttendanceError) as rejected:
        month(
            commands,
            "reopen",
            {
                **month_payload(),
                "operation_id": "reopen",
                "reason": "correction",
                **changes,
            },
        )
    assert rejected.value.code == code
    assert len(commands.monthly.store.closes) == 1


def test_reopen_ack_loss_replay_does_not_republish_old_capacity():
    commands, _ = wire_runtime()
    payload = confirmed_month_payload(commands)
    first = month(commands, "close", payload)
    reopen = {
        **month_payload(),
        "operation_id": "reopen",
        "reason": "approved correction",
        "expected_close_id": first["close_id"],
    }
    reopened = month(commands, "reopen", reopen)
    assert month(commands, "reopen", reopen)["close_id"] == reopened["close_id"]
    assert month(commands, "close", payload)["close_id"] == first["close_id"]
    with pytest.raises(MonthlyAttendanceError):
        month(commands, "get_capacity", {**month_payload(), "employee_ref": EMPLOYEE})
    with pytest.raises(MonthlyAttendanceError):
        month(commands, "reopen", {**reopen, "expected_close_id": "other"})
    new = month(
        commands,
        "close",
        {**confirmed_month_payload(commands), "operation_id": "reclosed"},
    )
    assert new["revision"] == 3
    assert new["supersedes_close_id"] == reopened["close_id"]


@pytest.mark.parametrize("kind", ["day", "month"])
def test_current_authority_is_rechecked_after_waiting_for_month_lock(kind):
    commands, _ = wire_runtime()
    now = [NOW]
    commands.clock = lambda: now[0]
    commands.owner_client = replace(commands.owner_client, clock=commands.clock)
    store = commands.daily.store if kind == "day" else commands.monthly.store
    transaction = store.transaction

    @contextmanager
    def delayed(scope):
        with transaction(scope) as bound:
            now[0] = NOW + timedelta(seconds=61)
            yield bound

    payload = day_payload() if kind == "day" else confirmed_month_payload(commands)
    store.transaction = delayed
    with pytest.raises((DailyAttendanceError, MonthlyAttendanceError)) as rejected:
        if kind == "day":
            invoke(commands, payload=payload)
        else:
            month(commands, "close", payload)
    assert rejected.value.status_code == 403
    assert not commands.daily.store.values and not commands.monthly.store.closes


@pytest.mark.parametrize("kind", ["day", "month"])
def test_persistence_outage_is_typed_unavailable(kind):
    commands, _ = wire_runtime()

    def fail(*args):
        raise SQLAlchemyError("unit storage outage")

    source = commands.daily.source if kind == "day" else commands.monthly.source
    source.collect = fail
    with pytest.raises((DailyAttendanceError, MonthlyAttendanceError)) as rejected:
        invoke(commands, kind)
    assert rejected.value.status_code == 503
