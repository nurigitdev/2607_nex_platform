"""Default-profile persistence/replay tests; PostgreSQL concurrency stays separate."""

from uuid import uuid4

import pytest
from nex_hr.work_authority import (
    HrWorkAuthorityError,
    SqlAlchemyWorkAuthorityStore,
    WorkAuthorityService,
    metadata,
)
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from test_nex_hr_mybee_w80_ca00za3_work_authority import _assignment, _calendar, _policy


def test_default_sql_persistence_reconnect_replay_overlap_and_scope(tmp_path):
    engine = create_engine("sqlite:///" + str(tmp_path / "work-authority.db"))
    metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)
    store = SqlAlchemyWorkAuthorityStore(sessions)
    service = WorkAuthorityService(store)
    calendar = service.release_calendar(_calendar())
    policy = service.release_policy(_policy())
    assigned = service.assign_schedule(_assignment(policy["policy_id"]))
    engine.dispose()
    service = WorkAuthorityService(SqlAlchemyWorkAuthorityStore(sessions))
    assert service.release_calendar(_calendar())["release_id"] == calendar["release_id"]
    assert service.release_policy(_policy())["replayed"]
    assert service.assign_schedule(_assignment(policy["policy_id"]))["replayed"]
    assert (
        service.get_calendar(tenant_id="VO00", company_id="NURI", on_date="2027-01-01")[
            "release_id"
        ]
        == calendar["release_id"]
    )
    assert (
        service.get_schedule(
            tenant_id="VO00",
            company_id="NURI",
            employee_ref="employee:41063541",
            on_date="2027-01-01",
        )["assignment"]["assignment_id"]
        == assigned["assignment_id"]
    )
    for operation in (
        lambda: service.get_calendar(
            tenant_id="OTHER", company_id="NURI", on_date="2027-01-01"
        ),
        lambda: service.get_schedule(
            tenant_id="VO00",
            company_id="NURI",
            employee_ref="other",
            on_date="2027-01-01",
        ),
        lambda: service.assign_schedule(
            _assignment(str(uuid4()), operation_id="unknown")
        ),
        lambda: service.assign_schedule(
            _assignment(policy["policy_id"], operation_id="overlap")
        ),
    ):
        with pytest.raises(HrWorkAuthorityError):
            operation()
    assert service.assign_schedule(
        _assignment(
            policy["policy_id"],
            operation_id="next",
            effective_from="2027-07-01",
            effective_until=None,
        )
    )
    with pytest.raises(HrWorkAuthorityError):
        store.put_calendar(
            {
                key: value
                for key, value in calendar.items()
                if key not in {"days", "replayed"}
            },
            calendar["days"],
        )
    with pytest.raises(HrWorkAuthorityError):
        store.put_policy(
            {key: value for key, value in policy.items() if key != "replayed"}
        )
    with pytest.raises(HrWorkAuthorityError):
        store.put_assignment(
            {key: value for key, value in assigned.items() if key != "replayed"}
        )
    bad = _calendar("duplicate-days")
    bad["days"].append(bad["days"][0])
    with pytest.raises(HrWorkAuthorityError, match="duplicate"):
        service.release_calendar(bad)
    engine.dispose()
