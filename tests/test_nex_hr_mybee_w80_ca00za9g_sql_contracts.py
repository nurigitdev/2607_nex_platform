"""DB-free PostgreSQL adapter contracts, not SQL/concurrency/installed proof."""

import json
import re
from contextlib import contextmanager
from datetime import UTC, date, datetime
from types import SimpleNamespace

import pytest
from nex_hr.approval_effects import ApprovalEffectError, SqlAlchemyApprovalEffectStore
from nex_hr.attendance_events import (
    AttendanceEventError,
    SqlAlchemyAttendanceEventStore,
)
from nex_hr.attendance_projection import (
    AttendanceProjectionError,
    SqlAlchemyAttendanceProjectionSource,
)
from nex_hr.daily_attendance import (
    DailyAttendanceError,
    SqlAlchemyDailyEvidenceSource,
    SqlAlchemyDayRevisionStore,
)
from nex_hr.leave_ledger import lock_scope
from nex_hr.monthly_attendance import (
    MonthlyAttendanceError,
    SqlAlchemyMonthlyAttendanceEvidenceSource,
    SqlAlchemyMonthlyAttendanceStore,
)
from nex_hr.work_authority import InMemoryWorkAuthorityStore, WorkAuthorityService
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from test_nex_hr_mybee_w80_ca00za3_work_authority import _assignment, _calendar, _policy
from test_nex_hr_mybee_w80_ca00za4_attendance_events import _event
from test_nex_hr_mybee_w80_ca00za4_attendance_events import _service as event_inputs
from test_nex_hr_mybee_w80_ca00za5_approval_effects import _leave, _services
from test_nex_hr_mybee_w80_ca00za5_approval_effects import _payload as legacy_payload
from test_nex_hr_mybee_w80_ca00za6_daily_reconciliation import _command
from test_nex_hr_mybee_w80_ca00za6_daily_reconciliation import _service as day_inputs
from test_nex_hr_mybee_w80_ca00za7_monthly_close import _payload
from test_nex_hr_mybee_w80_ca00za7_monthly_close import _service as period_inputs

SCOPE = {
    "tenant_id": "unit-tenant",
    "company_id": "unit-company",
    "employee_ref": "unit-employee",
}
DAY = date(2027, 3, 2)
AT = datetime(2027, 3, 2, tzinfo=UTC)


class Result:
    def __init__(self, value):
        self.value = value

    def mappings(self):
        return self

    def __iter__(self):
        return iter(self.value)

    def all(self):
        return self.value

    def one_or_none(self):
        assert len(self.value) <= 1
        return self.value[0] if self.value else None

    def scalar_one(self):
        return self.value

    def scalar_one_or_none(self):
        return self.value


class Sessions:
    def __init__(self, *answers, insert_error=False, dialect="postgresql"):
        self.answers = list(answers)
        self.calls = []
        self.insert_error = insert_error
        self.dialect = dialect
        self.connections = []

    @contextmanager
    def __call__(self):
        yield self

    begin = __call__

    def get_bind(self):
        return SimpleNamespace(dialect=SimpleNamespace(name=self.dialect))

    def connection(self, **kwargs):
        self.connections.append(kwargs)

    def execute(self, statement, values=None):
        if values is None:
            values = statement.compile().params
        sql = str(statement)
        required = set(re.findall(r"(?<!:):([A-Za-z_][A-Za-z_0-9]*)", sql))
        assert required <= values.keys(), required - values.keys()
        self.calls.append((sql, dict(values)))
        if "pg_advisory_xact_lock" in sql:
            assert values["key"].startswith("sha256:")
            return Result(None)
        if sql.lstrip().startswith("INSERT"):
            if self.insert_error:
                raise IntegrityError(sql, {}, Exception("unit constraint conflict"))
            return Result(None)
        assert self.answers, "Every read needs an explicit SQL response contract"
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return Result(answer)


def test_legacy_effect_storage_preserves_atomic_conflict_mapping_without_activating_it():
    service, _, _ = _services()
    result = service.apply(
        legacy_payload("unit-legacy", "HR.LEAVE.REQUEST", _leave("CREDIT", 480))
    )
    event = result["leave_event"]
    receipt = {
        key: value
        for key, value in result.items()
        if key not in {"leave_event", "replayed"}
    }
    sql = Sessions()
    assert (
        SqlAlchemyApprovalEffectStore(sql).put_leave_effect(receipt, event)[
            "leave_event"
        ]
        == event
    )
    assert len(sql.calls) == 2
    scheduled = SqlAlchemyApprovalEffectStore(Sessions()).put_schedule_effect(
        receipt, {"assignment_id": "unit-assignment"}
    )
    assert not scheduled["replayed"]
    with pytest.raises(ApprovalEffectError) as exc:
        SqlAlchemyApprovalEffectStore(Sessions(insert_error=True)).put_leave_effect(
            receipt, event
        )
    assert exc.value.code == "APPROVAL_EFFECT_CONFLICT"


def test_event_insert_bindings_and_conflict_mapping():
    service, memory, source = event_inputs()
    payload = _event(source, "unit-event", "2027-03-01T09:00:00+09:00")
    event = service.ingest(payload, caller_service_id="nex-hr-attendance-collector")
    service.ingest(
        {**payload, "source_event_id": "unit-bad"}, caller_service_id="wrong-caller"
    )
    for method, row in (
        ("put_source", memory.sources[0]),
        ("put_mapping", memory.mappings[0]),
        ("put_event", event),
        ("put_quarantine", memory.quarantine[0]),
    ):
        sql = Sessions()
        result = getattr(SqlAlchemyAttendanceEventStore(sql), method)(row)
        assert result["tenant_id"] == row["tenant_id"]
        assert sql.calls[0][1]["tenant_id"] == row["tenant_id"]
        with pytest.raises(AttendanceEventError) as exc:
            getattr(
                SqlAlchemyAttendanceEventStore(Sessions(insert_error=True)), method
            )(row)
        assert exc.value.status_code == 409


@pytest.mark.parametrize("present", [False, True])
def test_event_query_scope_and_identity_resolution(present):
    row = {**SCOPE, "occurred_at": AT}
    for method, args, expected in (
        ("get_source_operation", ("operation",), row),
        ("get_mapping_operation", ("operation",), row),
        ("get_source", (SCOPE["tenant_id"], "source"), row),
        (
            "resolve_employee",
            (SCOPE["tenant_id"], "source", "badge", AT),
            SCOPE["employee_ref"],
        ),
        ("get_event", (SCOPE["tenant_id"], "source", "event"), row),
        (
            "latest_occurred_at",
            (SCOPE["tenant_id"], "source", SCOPE["employee_ref"]),
            AT,
        ),
    ):
        sql = Sessions([row] if present else [])
        actual = getattr(SqlAlchemyAttendanceEventStore(sql), method)(*args)
        assert actual == (expected if present else None)
        statement, parameters = sql.calls[0]
        if "tenant_id" in parameters:
            assert "tenant_id = :tenant_id" in statement
            assert parameters["tenant_id"] == SCOPE["tenant_id"]
    sql = Sessions([row])
    assert SqlAlchemyAttendanceEventStore(sql).list_events(
        SCOPE["tenant_id"], SCOPE["employee_ref"], AT, AT
    ) == [row]
    assert "source_digest" not in sql.calls[0][0]


@pytest.mark.parametrize("outcome", ["open", "closed", "conflict"])
def test_day_storage_checks_month_before_insert_and_encodes_evidence(outcome):
    service, _, _ = day_inputs()
    row = service.reconcile(_command())
    sql = Sessions(
        "CLOSED" if outcome == "closed" else None, insert_error=outcome == "conflict"
    )
    store = SqlAlchemyDayRevisionStore(sql)
    if outcome == "open":
        assert store.put(row) == row
        assert (
            json.loads(sql.calls[-1][1]["unresolved_codes"]) == row["unresolved_codes"]
        )
        assert sql.calls[0][1]["period_start"] == DAY.replace(day=1)
    else:
        with pytest.raises(DailyAttendanceError) as exc:
            store.put(row)
        assert exc.value.code == (
            "ATTENDANCE_PERIOD_CLOSED"
            if outcome == "closed"
            else "ATTENDANCE_DAY_CONFLICT"
        )
        assert sum(statement.startswith("INSERT") for statement, _ in sql.calls) == (
            outcome == "conflict"
        )
    for method in ("latest", "get_by_evidence_hash"):
        args = (
            *SCOPE.values(),
            DAY,
            *(("sha256:" + "1" * 64,) if method == "get_by_evidence_hash" else ()),
        )
        for values in ([], [row]):
            source = Sessions(values)
            assert getattr(SqlAlchemyDayRevisionStore(source), method)(*args) == (
                row if values else None
            )


def test_transaction_scope_and_rebound_sources_keep_one_connection():
    scope = {**SCOPE, "period_start": DAY.replace(day=1)}
    for cls in (SqlAlchemyDayRevisionStore, SqlAlchemyMonthlyAttendanceStore):
        for dialect in ("postgresql", "sqlite"):
            sql = Sessions(dialect=dialect)
            with cls(sql).transaction(scope) as bound:
                assert bound._bound_session is sql
                with bound._sessions.begin() as session:
                    assert session is sql
                with bound._sessions() as session:
                    assert session is sql
            assert bool(sql.connections) == (dialect == "postgresql")
    sql = Sessions()
    lock_scope(sql, SCOPE, "ANNUAL_LEAVE")
    assert (
        sql.connections[0]["execution_options"]["isolation_level"] == "READ COMMITTED"
    )


def test_daily_evidence_query_contract_and_missing_authority():
    work = WorkAuthorityService(InMemoryWorkAuthorityStore())
    calendar = work.release_calendar(_calendar())
    calendar = {**calendar, "day_required_minutes": 480}
    policy = work.release_policy(_policy())
    assignment = work.assign_schedule(_assignment(policy["policy_id"]))
    sql = Sessions([calendar], [assignment], [policy], [], [], [], [])
    source = SqlAlchemyDailyEvidenceSource(sql).in_session(sql)
    evidence = source.collect(*SCOPE.values(), DAY)
    assert (
        evidence["events"] == evidence["leave_events"] == evidence["exceptions"] == []
    )
    assert evidence["schedule"]["window"]["required_minutes"] == 480
    assert all(call[1]["tenant_id"] == SCOPE["tenant_id"] for call in sql.calls)
    assert sql.calls[-1][1]["schema"] == "eos.hr-leave-cancellation.v1"
    assert "LIMIT 4097" in sql.calls[-1][0]
    for calendar_value in ([], [calendar]):
        missing = SqlAlchemyDailyEvidenceSource(Sessions(calendar_value, []))
        assert missing.collect(*SCOPE.values(), DAY)["schedule"] is None


def test_month_evidence_binds_roster_and_date_without_raw_event_reads():
    sql = Sessions()
    source = SqlAlchemyMonthlyAttendanceEvidenceSource(sql).in_session(sql)
    assert source.collect(SCOPE["tenant_id"], SCOPE["company_id"], [], DAY, DAY) == {
        "required_days": [],
        "day_revisions": [],
    }
    row = {"required_minutes": 480, "business_date": DAY}
    sql.answers.extend([[row], [], []])
    evidence = source.collect(
        SCOPE["tenant_id"], SCOPE["company_id"], [SCOPE["employee_ref"]], DAY, DAY
    )
    assert evidence["required_days"] == [row]
    assert evidence["calendar_days"] == [row]
    assert sql.calls[-1][1]["employee_refs"] == [SCOPE["employee_ref"]]
    assert all("hr_attendance_event" not in statement for statement, _ in sql.calls)


@pytest.mark.parametrize("conflict", [False, True])
def test_month_storage_freezes_complete_snapshot_and_maps_conflict(conflict):
    service, _, _ = period_inputs()
    closed = service.close(_payload("HR.ATTENDANCE_PERIOD.CLOSE", "unit-close"))
    snapshots = closed["snapshots"]
    sql = Sessions(insert_error=conflict)
    store = SqlAlchemyMonthlyAttendanceStore(sql)
    if conflict:
        with pytest.raises(MonthlyAttendanceError, match="conflicts"):
            store.put_close(closed, snapshots)
    else:
        assert store.put_close(closed, snapshots)["snapshots"] == snapshots
        assert len(sql.calls) == 1 + len(snapshots)
    reads = Sessions([closed], snapshots, [closed], snapshots)
    store = SqlAlchemyMonthlyAttendanceStore(reads)
    assert store.get_operation("unit-close")["snapshots"] == snapshots
    assert (
        store.latest_close(
            closed["tenant_id"],
            closed["company_id"],
            closed["period_start"],
            closed["period_end"],
        )["close_id"]
        == closed["close_id"]
    )
    assert (
        store.get_capacity(
            closed["tenant_id"],
            closed["company_id"],
            snapshots[0]["employee_ref"],
            closed["period_start"],
            closed["period_end"],
        )
        == snapshots[0]
    )
    assert (
        "NOT EXISTS" in reads.calls[-1][0]
        and "close_state='CLOSED'" in reads.calls[-1][0]
    )
    assert (
        SqlAlchemyMonthlyAttendanceStore(Sessions([])).get_operation("missing") is None
    )


@pytest.mark.parametrize("unresolved", [False, True])
@pytest.mark.parametrize("with_interval", [False, True])
def test_projection_query_contract_scopes_roster_before_pagination(
    unresolved, with_interval
):
    values = {
        **SCOPE,
        "period_start": DAY,
        "period_end": DAY,
        "limit": 25,
        "offset": 25,
    }
    if with_interval:
        values["authorized_intervals"] = [
            {
                "employee_ref": SCOPE["employee_ref"],
                "start_date": DAY.isoformat(),
                "end_date": DAY.isoformat(),
            }
        ]
    sql = Sessions(1, [{"business_date": DAY}])
    source = SqlAlchemyAttendanceProjectionSource(sql)
    method = source.unresolved_days if unresolved else source.self_days
    assert method(**values) == ([{"business_date": DAY}], 1)
    for statement, bound in sql.calls:
        assert (
            "tenant_id=:tenant_id" in statement
            and "company_id=:company_id" in statement
        )
        assert SCOPE["tenant_id"] not in statement
        assert ("jsonb_to_recordset" in statement) == with_interval
        assert ("review_state='UNRESOLVED'" in statement) == unresolved
        if with_interval:
            assert (
                json.loads(bound["authorized_intervals"])
                == values["authorized_intervals"]
            )


@pytest.mark.parametrize("with_period", [False, True])
def test_close_history_pagination_and_unproven_leave_projection(with_period):
    values = {
        "tenant_id": SCOPE["tenant_id"],
        "company_id": SCOPE["company_id"],
        "limit": 25,
        "offset": 0,
    }
    if with_period:
        values.update(period_start=DAY, period_end=DAY)
    sql = Sessions(0, [])
    assert SqlAlchemyAttendanceProjectionSource(sql).period_closes(**values) == ([], 0)
    assert ("period_start BETWEEN" in sql.calls[0][0]) == with_period
    assert (
        SqlAlchemyAttendanceProjectionSource(Sessions([])).leave_balances(**SCOPE) == []
    )
    with pytest.raises(AttendanceProjectionError, match="unavailable") as exc:
        SqlAlchemyAttendanceProjectionSource(
            Sessions(SQLAlchemyError("unit private storage"))
        ).leave_balances(**SCOPE)
    assert exc.value.status_code == 503 and "private" not in str(exc.value)
