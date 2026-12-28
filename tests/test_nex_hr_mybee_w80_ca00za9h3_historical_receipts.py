"""Actual component approvals supply positive receipts; mutations are negative only."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from nex_hr.attendance_authority import workforce_basis
from nex_hr.owner_authority_client import (
    HrOwnerAuthorityError,
    HttpEosHrAuthorityClient,
)
from nex_runtime import issue_mock_service_token
from nex_runtime.hr_authority_contracts import (
    HR_WORKFORCE_SERVICE_SCOPE,
    HrWorkforceQuery,
    WorkforceInterval,
)
from nex_runtime.hr_historical_authority_contracts import (
    HistoricalWorkforceInterval,
    HrHistoricalRosterAuthority,
    workforce_source_revision,
)
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from test_nex_eos_mybee_w80_ca00za9h3_history_resolution import (
    approve_source,
    historical_input,
    history_runtime,
)


@pytest.fixture
def history_owner():
    runtime = history_runtime()
    try:
        yield runtime
    finally:
        runtime.engine.dispose()


class OwnerTransport(httpx.BaseTransport):
    def __init__(self, runtime, mutation=None):
        self.runtime, self.mutation = runtime, mutation

    def handle_request(self, request):
        response = self.runtime.eos.request(
            request.method,
            str(request.url),
            headers=dict(request.headers),
            content=request.content,
        )
        body = response.json()
        if response.status_code == 200 and self.mutation:
            self.mutation(body)
        return httpx.Response(response.status_code, json=body, request=request)


def client(runtime, mutation=None, clock=None):
    token = issue_mock_service_token(
        service_id="nex-hr",
        audience="nex-eos",
        scopes=("service:call", HR_WORKFORCE_SERVICE_SCOPE),
    )
    options = {"clock": clock} if clock else {}
    return HttpEosHrAuthorityClient(
        "http://testserver",
        token.access_token,
        transport=OwnerTransport(runtime, mutation),
        **options,
    )


def collect(runtime, query, owner_client=None, **kwargs):
    return (owner_client or client(runtime)).resolve_roster(
        tenant_id=runtime.tenant, actor_subject_id="custodian", query=query, **kwargs
    )


def test_real_approved_source_roundtrips_both_hr_receipt_families(history_owner):
    runtime = history_owner
    source, query = historical_input(runtime)
    approve_source(runtime, source)
    pages = collect(runtime, query)
    value = pages[0]
    assert isinstance(value, HrHistoricalRosterAuthority)
    assert value.schema_version == "eos.hr-roster-authority.v2"
    basis = workforce_basis(pages)
    interval = value.items[0].intervals[0]
    assert workforce_source_revision(interval) == 1
    assert "display_name" not in basis["employees"][0]
    assert basis["employees"][0]["intervals"][0]["sources"][0]["admission_hash"]
    single = client(runtime).resolve_workforce(
        tenant_id=runtime.tenant,
        actor_subject_id="custodian",
        query=HrWorkforceQuery(
            company_id=query.company_id,
            scope_kind=query.scope_kind,
            action=query.action,
            employee_ref="worker",
            business_date=query.period_start,
        ),
    )
    assert single.schema_version == "eos.hr-workforce-authority.v2"
    assert single.items[0].employee_ref == "worker"
    assert (
        single.items[0].intervals[0].sources[0].admission_hash
        == interval.sources[0].admission_hash
    )


def test_v1_source_is_not_an_exhaustive_company_roster(history_owner):
    runtime = history_owner
    source, query = historical_input(runtime, version=1)
    approve_source(runtime, source)
    with pytest.raises(HrOwnerAuthorityError, match="Complete historical authority"):
        collect(runtime, query)
    assert not collect(runtime, query, require_complete=False)[0].history_complete
    assert collect(runtime, query.model_copy(update={"employee_ref": "worker"}))[
        0
    ].history_complete


def set_path(body, path, value):
    node = body
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value


@pytest.mark.parametrize(
    "path,value",
    [
        (("schema_version",), "eos.hr-roster-authority.v3"),
        (("schema_version",), "eos.hr-workforce-authority.v2"),
        (("source_admissions", 0, "bearer_grant"), True),
        (("source_admissions", 0, "write_allowed"), 0),
        (("source_admissions", 0, "source_hash"), "sha256:" + "0" * 64),
        (("coverage", "complete"), False),
        (("coverage", "complete"), 1),
        (("coverage", "evidence_digest"), "sha256:" + "0" * 64),
        (("coverage", "interval_start"), "2000-01-01T00:00:00Z"),
        (("coverage", "interval_end"), "2000-01-01T00:00:00Z"),
        (
            ("items", 0, "intervals", 0, "sources", 0, "admission_hash"),
            "sha256:" + "0" * 64,
        ),
        (("items", 0, "intervals", 0, "interval_end"), "2000-01-01T00:00:00Z"),
    ],
)
def test_hr_refuses_tampered_real_receipts(history_owner, path, value):
    runtime = history_owner
    source, query = historical_input(runtime)
    approve_source(runtime, source)
    with pytest.raises(HrOwnerAuthorityError) as error:
        collect(
            runtime, query, client(runtime, lambda body: set_path(body, path, value))
        )
    assert error.value.code in {
        "HR_OWNER_RESPONSE_INVALID",
        "HR_OWNER_RESPONSE_MISMATCH",
    }


def test_hr_rejects_expired_authority_and_future_source_approval(history_owner):
    runtime = history_owner
    source, query = historical_input(runtime)
    approve_source(runtime, source)
    query = query.model_copy(update={"observation_time": datetime.now(UTC)})
    with pytest.raises(HrOwnerAuthorityError) as error:
        collect(
            runtime,
            query,
            client(runtime, clock=lambda: datetime.now(UTC) + timedelta(minutes=2)),
        )
    assert error.value.code == "HR_OWNER_RESPONSE_MISMATCH"

    def future(body):
        proof = body["source_admissions"][0]
        old = proof["admission_hash"]
        proof["admitted_at"] = (datetime.now(UTC) + timedelta(days=1)).isoformat(
            timespec="microseconds"
        )
        proof["admission_hash"] = semantic_sha256_hash_ref(
            {k: v for k, v in proof.items() if k != "admission_hash"}
        )
        for item in body["items"]:
            for interval in item["intervals"]:
                for origin in interval["sources"]:
                    if origin.get("admission_hash") == old:
                        origin["admission_hash"] = proof["admission_hash"]

    with pytest.raises(HrOwnerAuthorityError) as error:
        collect(runtime, query, client(runtime, future))
    assert error.value.code == "HR_OWNER_RESPONSE_MISMATCH"


def test_hr_rejects_page_family_drift(history_owner):
    runtime = history_owner
    source, query = historical_input(runtime, population=("worker", "reviewer"))
    approve_source(runtime, source)

    def downgrade_second_page(body):
        if body["page"] != 2:
            return
        body["schema_version"] = "eos.hr-roster-authority.v1"
        body.pop("source_admissions")
        body.pop("coverage")
        body.pop("display_name_basis")
        for item in body["items"]:
            for interval in item["intervals"]:
                # Negative transport-only forgery, never persisted or treated as LIVE.
                interval.pop("sources")
                interval.update(
                    membership_id="00000000-0000-0000-0000-000000000001",
                    source_version=1,
                    source_event_hash="sha256:" + "0" * 64,
                )

    with pytest.raises(HrOwnerAuthorityError) as error:
        collect(
            runtime,
            query.model_copy(update={"page_size": 1}),
            client(runtime, downgrade_second_page),
        )
    assert error.value.code == "HR_ROSTER_SOURCE_CHANGED"


def test_typed_proof_identity_duplicates_and_mixed_source_revision(history_owner):
    runtime = history_owner
    source, query = historical_input(runtime)
    approve_source(runtime, source)
    raw = collect(runtime, query)[0].model_dump(mode="json")
    for mutation in (
        "duplicate_proof",
        "duplicate_source",
        "identity",
        "coverage_interval",
    ):
        bad = deepcopy(raw)
        if mutation == "duplicate_proof":
            bad["source_admissions"].append(deepcopy(bad["source_admissions"][0]))
        elif mutation == "duplicate_source":
            origins = bad["items"][0]["intervals"][0]["sources"]
            origins.append(deepcopy(origins[0]))
        elif mutation == "identity":
            bad["tenant_id"] = "OTHER"
        else:
            bad["coverage"]["interval_start"] = bad["coverage"]["interval_end"]
        with pytest.raises(ValueError):
            HrHistoricalRosterAuthority.model_validate(bad)
    interval = raw["items"][0]["intervals"][0]
    live = {
        "source_kind": "LIVE_HISTORY",
        "membership_id": "00000000-0000-0000-0000-000000000001",
        "source_version": 3,
        "source_event_hash": "sha256:" + "0" * 64,
    }
    mixed = HistoricalWorkforceInterval.model_validate(
        {**interval, "sources": [*interval["sources"], live]}
    )
    assert workforce_source_revision(mixed) == 3
    native = WorkforceInterval.model_validate(
        {
            k: v
            for k, v in {**interval, **live}.items()
            if k not in {"sources", "source_kind"}
        }
    )
    assert workforce_source_revision(native) == 3
