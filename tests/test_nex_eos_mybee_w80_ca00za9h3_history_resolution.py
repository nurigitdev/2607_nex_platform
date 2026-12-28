"""Synthetic input through public review; real OA/WC/EOS component authority."""

from datetime import UTC, datetime, time, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from nex_eos import (
    OrganizationMembershipInput,
    OrgUnitInput,
    PositionAssignmentInput,
    PositionInput,
)
from nex_eos.hr_workforce_api import register_hr_workforce_routes
from nex_eos.hr_workforce_authority import (
    EosHrWorkforceAuthorityService,
    HrWorkforceAuthorityError,
)
from nex_eos.organization_history import SqlAlchemyEosOrganizationHistoryRepository
from nex_oa.human_authority_profiles import resolve_human_authority_profile
from nex_runtime.hr_authority_contracts import (
    HR_TEAM_SCOPE,
    HrRosterAuthority,
    HrRosterQuery,
)
from test_nex_eos_mybee_w80_ca00za9h2_history_admission import (
    PREFIX,
    build_runtime,
    call,
    decide,
    prepare_definition,
    submit,
)


def grant_hr(runtime, actor="custodian"):
    current = runtime.memberships.get_membership(
        tenant_id=runtime.tenant, subject_id=actor
    )["membership"]
    scopes = sorted(
        set(current["scopes"])
        | set(resolve_human_authority_profile("ATTENDANCE_ADMINISTRATOR").scopes)
        | {HR_TEAM_SCOPE}
    )
    runtime.memberships.replace_authority(
        tenant_id=runtime.tenant,
        subject_id=actor,
        payload={
            "expected_revision": current["revision"],
            "roles": current["roles"],
            "scopes": scopes,
        },
    )
    runtime.scopes[actor] = tuple(scopes)


def history_runtime(**kwargs):
    runtime = build_runtime(**kwargs)
    grant_hr(runtime)
    grant_hr(runtime, "reviewer")
    runtime.workforce = EosHrWorkforceAuthorityService(runtime.sessions, runtime.oa)
    runtime.eos.app.state.eos_hr_workforce_authority = runtime.workforce
    register_hr_workforce_routes(runtime.eos.app)
    return runtime


@pytest.fixture
def history_owner():
    runtime = history_runtime()
    try:
        yield runtime
    finally:
        runtime.engine.dispose()


def historical_input(
    runtime, *, version=2, scope="COMPANY_ROSTER", population=("worker",)
):
    end = datetime.now(UTC).astimezone(ZoneInfo("Asia/Seoul")).date() - timedelta(
        days=30
    )
    start = end - timedelta(days=2)
    left = datetime.combine(start, time.min, ZoneInfo("Asia/Seoul")).astimezone(UTC)
    right = datetime.combine(
        end + timedelta(days=1), time.min, ZoneInfo("Asia/Seoul")
    ).astimezone(UTC)
    interval = {"valid_from": left.isoformat(), "valid_until": right.isoformat()}
    value = {
        "schema_version": f"eos.organization-history-input.v{version}",
        "source_kind": "CUSTODIAN_LEDGER",
        "source_ref": "isolated-test:unapproved-roster",
        "custodian_attestation": "Synthetic input for actual independent source review, not real company history.",
        "root_org_unit_id": runtime.root,
        "population_subject_ids": list(population),
        "organizations": [
            {"org_unit_id": runtime.root, "org_unit_type": "COMPANY", **interval}
        ],
        "memberships": [
            {
                "source_record_ref": "row:" + person,
                "org_unit_id": runtime.root,
                "subject_id": person,
                **interval,
            }
            for person in population
        ],
        **interval,
    }
    if version == 2:
        value["coverage"] = {"scope": scope, "primary_membership_windows": "EXHAUSTIVE"}
    query = HrRosterQuery(
        company_id=runtime.company,
        scope_kind="COMPANY",
        action="hr:attendance:review",
        period_start=start,
        period_end=end,
    )
    return value, query


def draft_source(runtime, source, definition=None):
    definition = definition or prepare_definition(runtime)
    response = call(
        runtime,
        "POST",
        PREFIX,
        {
            "company_id": runtime.company,
            "definition_id": definition["definition_id"],
            "document_id": str(uuid4()),
            "revision_id": str(uuid4()),
            "title": "Historical workforce source review",
            "source_input": source,
        },
    )
    assert response.status_code == 200, response.text
    return response.json(), definition


def approve_source(runtime, source, definition=None, decision="APPROVE"):
    draft, definition = draft_source(runtime, source, definition)
    submitted = submit(runtime, draft)
    response, _ = decide(
        runtime,
        submitted["approval_receipt"]["wc_publication"]["work_item"],
        decision=decision,
    )
    assert response.status_code == 200, response.text
    return draft, definition


def resolve(runtime, query, actor="custodian", tenant=None):
    return runtime.workforce.resolve_roster(
        tenant_id=tenant or runtime.tenant, actor_subject_id=actor, query=query
    )


def test_pre_foundation_query_stays_denied_until_actual_review(history_owner):
    runtime = history_owner
    source, query = historical_input(runtime)
    draft, _ = draft_source(runtime, source)
    with pytest.raises(HrWorkforceAuthorityError) as error:
        resolve(runtime, query)
    assert error.value.code == "HISTORICAL_ORGANIZATION_NOT_EFFECTIVE"
    submitted = submit(runtime, draft)
    with pytest.raises(HrWorkforceAuthorityError):
        resolve(runtime, query)
    response, _ = decide(
        runtime, submitted["approval_receipt"]["wc_publication"]["work_item"]
    )
    assert response.status_code == 200
    assert resolve(runtime, query)["history_complete"] is True


@pytest.mark.parametrize(
    "version,target,complete", [(1, None, False), (1, "worker", True), (2, None, True)]
)
def test_receipt_keeps_real_historical_identity_not_fake_live_versions(
    history_owner, version, target, complete
):
    runtime = history_owner
    history = SqlAlchemyEosOrganizationHistoryRepository(runtime.sessions)
    before = (
        history.list_unit_history(tenant_id=runtime.tenant),
        history.list_membership_history(tenant_id=runtime.tenant),
    )
    source, query = historical_input(runtime, version=version)
    if target:
        query = query.model_copy(update={"employee_ref": target})
    approve_source(runtime, source)
    result = resolve(runtime, query)
    assert result["schema_version"] == "eos.hr-roster-authority.v2"
    assert result["history_complete"] is complete and result["period_complete"] is True
    assert result["display_name_basis"] == "CURRENT_DIRECTORY"
    interval = result["items"][0]["intervals"][0]
    assert "membership_id" not in interval and "source_version" not in interval
    assert interval["sources"][0]["source_kind"] == "GOVERNED_HISTORY"
    assert "membership_id" not in interval["sources"][0]
    with pytest.raises(ValueError):
        HrRosterAuthority.model_validate(result)
    assert before == (
        history.list_unit_history(tenant_id=runtime.tenant),
        history.list_membership_history(tenant_id=runtime.tenant),
    )


def test_reviewed_exhaustive_windows_prove_join_leave_not_unknown_gaps(history_owner):
    runtime = history_owner
    source, query = historical_input(runtime)
    source["memberships"][0]["valid_from"] = (
        datetime.fromisoformat(source["valid_from"]) + timedelta(days=1)
    ).isoformat()
    source["memberships"][0]["valid_until"] = (
        datetime.fromisoformat(source["valid_until"]) - timedelta(days=1)
    ).isoformat()
    approve_source(runtime, source)
    result = resolve(runtime, query)
    assert result["history_complete"] is True
    assert datetime.fromisoformat(
        result["items"][0]["intervals"][0]["interval_start"].replace("Z", "+00:00")
    ) == datetime.fromisoformat(source["memberships"][0]["valid_from"])


def test_incomplete_interval_does_not_become_complete_from_an_approval(history_owner):
    runtime = history_owner
    source, query = historical_input(runtime)
    later = (
        datetime.fromisoformat(source["valid_from"]) + timedelta(days=1)
    ).isoformat()
    source["valid_from"] = later
    source["organizations"][0]["valid_from"] = later
    source["memberships"][0]["valid_from"] = later
    approve_source(runtime, source)
    assert resolve(runtime, query)["history_complete"] is False


def test_independent_agreeing_sources_merge_provenance_not_capacity(history_owner):
    runtime = history_owner
    source, query = historical_input(runtime)
    _, definition = approve_source(runtime, source)
    approve_source(
        runtime, {**source, "source_ref": "independent-reviewed-record"}, definition
    )
    result = resolve(runtime, query)
    assert len(result["source_admissions"]) == 2
    assert len(result["items"]) == 1
    assert len(result["items"][0]["intervals"][0]["sources"]) == 2


def test_retired_definition_disables_consumption_not_approved_history(history_owner):
    runtime = history_owner
    source, query = historical_input(runtime)
    draft, definition = approve_source(runtime, source)
    before = call(runtime, "GET", PREFIX + "/" + draft["document_id"]).json()[
        "admission"
    ]
    response = call(
        runtime,
        "POST",
        PREFIX + f"/definitions/{definition['definition_id']}:transition",
        {
            "company_id": runtime.company,
            "expected_version": definition["activation"]["version"],
            "target_state": "RETIRED",
            "effective_from": definition["activation"]["effective_from"],
            "effective_until": datetime.now(UTC).isoformat(),
        },
    )
    assert response.status_code == 200, response.text
    with pytest.raises(HrWorkforceAuthorityError) as error:
        resolve(runtime, query)
    assert error.value.code == "HR_HISTORY_SOURCE_INACTIVE"
    assert (
        call(runtime, "GET", PREFIX + "/" + draft["document_id"]).json()["admission"]
        == before
    )


def test_pagination_binds_current_approval_source_set(history_owner):
    runtime = history_owner
    source, query = historical_input(
        runtime, population=("worker", "custodian", "reviewer")
    )
    query = query.model_copy(update={"page_size": 1})
    _, definition = approve_source(runtime, source)
    first = resolve(runtime, query)
    assert first["has_next"] and first["total_count"] == 3
    second_query = query.model_copy(
        update={"page": 2, "source_hash": first["source_hash"]}
    )
    second = resolve(runtime, second_query)
    assert second["source_hash"] == first["source_hash"]
    assert second["items"][0]["employee_ref"] != first["items"][0]["employee_ref"]
    approve_source(
        runtime, {**source, "source_ref": "new-independent-admission"}, definition
    )
    with pytest.raises(HrWorkforceAuthorityError) as error:
        resolve(runtime, second_query)
    assert error.value.code == "HR_ROSTER_SOURCE_CHANGED"


def test_current_oa_revocation_and_company_scope_remain_authoritative(history_owner):
    runtime = history_owner
    source, query = historical_input(runtime)
    approve_source(runtime, source)
    with pytest.raises(HrWorkforceAuthorityError) as error:
        resolve(runtime, query.model_copy(update={"company_id": uuid4()}))
    assert error.value.code == "HR_COMPANY_SCOPE_DENIED"
    current = runtime.memberships.get_membership(
        tenant_id=runtime.tenant, subject_id="custodian"
    )["membership"]
    runtime.memberships.replace_authority(
        tenant_id=runtime.tenant,
        subject_id="custodian",
        payload={
            "expected_revision": current["revision"],
            "roles": ["employee"],
            "scopes": ["workspace:use"],
        },
    )
    with pytest.raises(HrWorkforceAuthorityError) as error:
        resolve(runtime, query)
    assert error.value.status_code == 403


def team(runtime):
    identifier = str(uuid4())
    runtime.org.create_org_unit(
        OrgUnitInput(
            runtime.tenant,
            identifier,
            "ENGINEERING",
            "Engineering",
            "TEAM",
            datetime.now(UTC),
            parent_org_unit_id=runtime.root,
        )
    )
    old = runtime.org.resolve_active_leadership_assignments(
        tenant_id=runtime.tenant, subject_id="reviewer", effective_at=datetime.now(UTC)
    )[0]
    runtime.org.transition_position_assignment(
        tenant_id=runtime.tenant,
        position_assignment_id=old["position_assignment_id"],
        expected_version=old["position_assignment_version"],
        status="INACTIVE",
    )
    position = str(uuid4())
    runtime.org.create_position(
        PositionInput(runtime.tenant, position, "TEAM_LEAD", identifier)
    )
    runtime.org.assign_position(
        PositionAssignmentInput(
            runtime.tenant,
            str(uuid4()),
            position,
            {"type": "oa.user", "id": "reviewer"},
            datetime.now(UTC),
        )
    )
    return identifier


def in_team(source, identifier):
    from copy import deepcopy

    result = deepcopy(source)
    result["organizations"].append(
        {
            "org_unit_id": identifier,
            "parent_org_unit_id": source["root_org_unit_id"],
            "org_unit_type": "TEAM",
            "valid_from": source["valid_from"],
            "valid_until": source["valid_until"],
        }
    )
    for member in result["memberships"]:
        member["org_unit_id"] = identifier
    return result


@pytest.mark.parametrize("correction", [False, True])
def test_conflicts_require_explicit_approved_correction_not_latest_approval(
    history_owner, correction
):
    runtime = history_owner
    identifier = team(runtime)
    source, query = historical_input(runtime)
    first, definition = approve_source(runtime, source)
    before = resolve(runtime, query)["source_hash"]
    updated = in_team(source, identifier)
    updated["source_ref"] = "different-primary-membership"
    if correction:
        updated["supersedes_document_id"] = first["document_id"]
    second, _ = approve_source(runtime, updated, definition)
    if not correction:
        with pytest.raises(HrWorkforceAuthorityError) as error:
            resolve(runtime, query)
        assert error.value.code == "HR_HISTORY_FACT_CONFLICT"
    else:
        result = resolve(runtime, query)
        assert result["source_hash"] != before
        assert all(
            interval["org_unit_id"] == identifier
            for interval in result["items"][0]["intervals"]
        )
        assert (
            result["items"][0]["intervals"][0]["sources"][0]["document_id"]
            == second["document_id"]
        )


def test_team_uses_current_leadership_and_not_historical_leader_facts(history_owner):
    runtime = history_owner
    identifier = team(runtime)
    source, query = historical_input(runtime, population=("worker", "reviewer"))
    source = in_team(source, identifier)
    source["leadership"] = [
        {
            "source_record_ref": "old-leader",
            "subject_id": "reviewer",
            "org_unit_id": identifier,
            "position_type": "TEAM_LEAD",
            "valid_from": source["valid_from"],
            "valid_until": source["valid_until"],
        }
    ]
    approve_source(runtime, source)
    query = query.model_copy(update={"scope_kind": "TEAM", "action": HR_TEAM_SCOPE})
    result = resolve(runtime, query, actor="reviewer")
    assert result["history_complete"] and result["scope_kind"] == "TEAM"
    with pytest.raises(HrWorkforceAuthorityError) as error:
        resolve(runtime, query)
    assert error.value.status_code == 403
    assignment = runtime.org.resolve_active_leadership_assignments(
        tenant_id=runtime.tenant, subject_id="reviewer", effective_at=datetime.now(UTC)
    )[0]
    runtime.org.transition_position_assignment(
        tenant_id=runtime.tenant,
        position_assignment_id=assignment["position_assignment_id"],
        expected_version=assignment["position_assignment_version"],
        status="INACTIVE",
    )
    with pytest.raises(HrWorkforceAuthorityError) as error:
        resolve(runtime, query, actor="reviewer")
    assert error.value.status_code == 403


@pytest.mark.parametrize("bound", ["MAX_SOURCES", "MAX_NATIVE_ROWS", "MAX_INTERVALS"])
def test_historical_resolution_bounds_fail_closed(history_owner, monkeypatch, bound):
    runtime = history_owner
    source, query = historical_input(runtime)
    approve_source(runtime, source)
    if bound == "MAX_NATIVE_ROWS":
        query = query.model_copy(
            update={
                "period_end": datetime.now(UTC)
                .astimezone(ZoneInfo("Asia/Seoul"))
                .date()
            }
        )
    monkeypatch.setattr("nex_eos.hr_governed_history." + bound, 0)
    with pytest.raises(HrWorkforceAuthorityError) as error:
        resolve(runtime, query)
    assert error.value.code in {"HR_HISTORY_SOURCE_LIMIT", "HR_ROSTER_LIMIT_EXCEEDED"}


def test_native_root_gap_is_not_certified_by_labels_from_a_subset(history_owner):
    runtime = history_owner
    today = datetime.now(UTC).astimezone(ZoneInfo("Asia/Seoul")).date()
    query = HrRosterQuery(
        company_id=runtime.company,
        scope_kind="COMPANY",
        action="hr:attendance:review",
        period_start=today,
        period_end=today,
    )
    result = resolve(runtime, query)
    assert result["schema_version"] == "eos.hr-roster-authority.v1"
    assert result["history_complete"] is False and result["period_complete"] is False


def test_retired_unrelated_period_does_not_change_native_query_mode(history_owner):
    runtime = history_owner
    source, _query = historical_input(runtime)
    _draft, definition = approve_source(runtime, source)
    response = call(
        runtime,
        "POST",
        PREFIX + f"/definitions/{definition['definition_id']}:transition",
        {
            "company_id": runtime.company,
            "expected_version": definition["activation"]["version"],
            "target_state": "RETIRED",
            "effective_from": definition["activation"]["effective_from"],
            "effective_until": datetime.now(UTC).isoformat(),
        },
    )
    assert response.status_code == 200
    today = datetime.now(UTC).astimezone(ZoneInfo("Asia/Seoul")).date()
    query = HrRosterQuery(
        company_id=runtime.company,
        scope_kind="COMPANY",
        action="hr:attendance:review",
        period_start=today,
        period_end=today,
    )
    assert resolve(runtime, query)["schema_version"] == "eos.hr-roster-authority.v1"


@pytest.mark.parametrize("window", ["not_started", "expired", "missing_start"])
def test_catalog_activation_window_is_current_not_historical(
    history_owner, monkeypatch, window
):
    from nex_eos.electronic_approval_catalog import (
        SqlAlchemyEosElectronicApprovalCatalogRepository,
    )

    runtime = history_owner
    source, query = historical_input(runtime)
    approve_source(runtime, source)
    original = SqlAlchemyEosElectronicApprovalCatalogRepository.get_definition

    def invalid_window(*args, **kwargs):
        definition = original(*args, **kwargs)
        if window == "not_started":
            definition["activation"]["effective_from"] = datetime.now(UTC) + timedelta(
                days=1
            )
        elif window == "expired":
            definition["activation"]["effective_until"] = datetime.now(UTC) - timedelta(
                seconds=1
            )
        else:
            definition["activation"]["effective_from"] = None
        return definition

    monkeypatch.setattr(
        SqlAlchemyEosElectronicApprovalCatalogRepository,
        "get_definition",
        invalid_window,
    )
    with pytest.raises(HrWorkforceAuthorityError) as error:
        resolve(runtime, query)
    assert error.value.code == "HR_HISTORY_SOURCE_INACTIVE"


def reader(runtime, query):
    from nex_eos.hr_governed_history import GovernedWorkforceHistory
    from nex_runtime.organization_history_contracts import HISTORY_SOURCE_INPUT_ADAPTER

    source, _ = historical_input(runtime)
    parsed = HISTORY_SOURCE_INPUT_ADAPTER.validate_python(source)
    return GovernedWorkforceHistory(
        runtime.sessions,
        SqlAlchemyEosOrganizationHistoryRepository(runtime.sessions),
        runtime.tenant,
        query.company_id,
        runtime.root,
        parsed.valid_from,
        parsed.valid_until,
        query.employee_ref,
    )


def test_current_oa_revision_change_during_resolution_refuses_receipt(
    history_owner, monkeypatch
):
    runtime = history_owner
    source, query = historical_input(runtime)
    approve_source(runtime, source)
    original = runtime.oa.effective_authorization
    calls = 0

    def current(**kwargs):
        nonlocal calls
        calls += 1
        if calls == 2:
            membership = runtime.memberships.get_membership(
                tenant_id=runtime.tenant, subject_id="custodian"
            )["membership"]
            runtime.memberships.replace_authority(
                tenant_id=runtime.tenant,
                subject_id="custodian",
                payload={
                    "expected_revision": membership["revision"],
                    "roles": [*membership["roles"], "authority_changed"],
                    "scopes": membership["scopes"],
                },
            )
        return original(**kwargs)

    monkeypatch.setattr(runtime.oa, "effective_authorization", current)
    with pytest.raises(HrWorkforceAuthorityError) as error:
        resolve(runtime, query)
    assert error.value.code == "HR_AUTHORITY_CHANGED"


@pytest.mark.parametrize("broken", ["missing", "cycle", "approval_order"])
def test_correction_chain_integrity_refuses_unproven_input(history_owner, broken):
    from dataclasses import replace

    from nex_eos.hr_governed_history import (
        HistoricalWorkforceError,
        _validate_corrections,
    )

    runtime = history_owner
    source, query = historical_input(runtime)
    first, definition = approve_source(runtime, source)
    approve_source(
        runtime, {**source, "supersedes_document_id": first["document_id"]}, definition
    )
    sources = reader(runtime, query).sources
    child = next(s for s in sources.values() if s.source.supersedes_document_id)
    parent = sources[first["document_id"]]
    if broken == "missing":
        sources.pop(parent.document_id)
    elif broken == "cycle":
        sources[parent.document_id] = replace(
            parent,
            source=parent.source.model_copy(
                update={"supersedes_document_id": child.source.root_org_unit_id}
            ),
        )
        sources[str(child.source.root_org_unit_id)] = sources[parent.document_id]
    else:
        sources[parent.document_id] = replace(
            parent,
            proof=parent.proof.model_copy(
                update={"admitted_at": child.proof.admitted_at}
            ),
        )
    # Negative pure validator input only; no authority or DB state is overwritten.
    with pytest.raises(HistoricalWorkforceError) as error:
        _validate_corrections(sources)
    assert error.value.code == "HR_HISTORY_CORRECTION_UNPROVEN"


@pytest.mark.parametrize("broken", ["definition", "verifier", "root", "identity"])
def test_corrupt_owner_source_is_not_silently_ignored(
    history_owner, monkeypatch, broken
):
    import nex_eos.hr_governed_history as governed
    from nex_eos.electronic_approval_catalog import (
        SqlAlchemyEosElectronicApprovalCatalogRepository,
    )
    from nex_eos.organization_history_admission import (
        EosOrganizationHistoryAdmissionService,
    )

    runtime = history_owner
    source, query = historical_input(runtime)
    approve_source(runtime, source)
    if broken == "definition":
        monkeypatch.setattr(
            SqlAlchemyEosElectronicApprovalCatalogRepository,
            "get_definition",
            lambda *a, **k: None,
        )
    elif broken == "root":
        parser = governed.parse_history_payload
        monkeypatch.setattr(
            governed,
            "parse_history_payload",
            lambda p: parser(p).model_copy(update={"root_org_unit_id": uuid4()}),
        )
    else:
        verifier = EosOrganizationHistoryAdmissionService.approved_authority

        def malformed(*args):
            proof = verifier(*args)
            if broken == "identity":
                from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

                proof["tenant_id"] = "OTHER"
                proof["admission_hash"] = semantic_sha256_hash_ref(
                    {k: v for k, v in proof.items() if k != "admission_hash"}
                )
            else:
                proof["admission_hash"] = "sha256:" + "0" * 64
            return proof

        monkeypatch.setattr(
            EosOrganizationHistoryAdmissionService,
            "approved_authority",
            staticmethod(malformed),
        )
    with pytest.raises(HrWorkforceAuthorityError) as error:
        resolve(runtime, query)
    assert error.value.code == "HR_HISTORY_ADMISSION_INVALID"


def test_source_coverage_is_population_scoped_and_secondary_is_not_primary(
    history_owner,
):
    runtime = history_owner
    source, query = historical_input(runtime, scope="EXPLICIT_POPULATION")
    draft, definition = approve_source(runtime, source)
    assert not resolve(runtime, query)["history_complete"]
    assert resolve(runtime, query.model_copy(update={"employee_ref": "worker"}))[
        "history_complete"
    ]
    source["memberships"][0]["membership_kind"] = "SECONDARY"
    response = call(
        runtime,
        "POST",
        PREFIX,
        {
            "company_id": runtime.company,
            "definition_id": definition["definition_id"],
            "document_id": str(uuid4()),
            "revision_id": str(uuid4()),
            "title": "Invalid exhaustive primary claim",
            "source_input": source,
        },
    )
    assert response.status_code == 422
    assert (
        call(runtime, "GET", PREFIX + "/" + draft["document_id"]).json()["state"]
        == "APPROVED"
    )


@pytest.mark.parametrize("ended", [False, True, "rejoined"])
def test_governed_live_corroboration_preserves_real_ids_or_refuses_explicit_end(
    history_owner, ended
):
    runtime = history_owner
    history = SqlAlchemyEosOrganizationHistoryRepository(runtime.sessions)
    rows = history.list_membership_history(tenant_id=runtime.tenant)
    member = next(row for row in rows if row["principal_id"] == "worker")
    if ended:
        runtime.org.transition_membership(
            tenant_id=runtime.tenant,
            org_membership_id=member["org_membership_id"],
            expected_version=member["source_version"],
            status="INACTIVE",
        )
    expected_live_id = member["org_membership_id"]
    if ended == "rejoined":
        expected_live_id = str(uuid4())
        runtime.org.assign_membership(
            OrganizationMembershipInput(
                runtime.tenant,
                expected_live_id,
                runtime.root,
                {"type": "oa.user", "id": "worker"},
                datetime.now(UTC),
            )
        )
    start, end = datetime.now(UTC), datetime.now(UTC) + timedelta(microseconds=1)
    source, query = historical_input(runtime, scope="EXPLICIT_POPULATION")
    for item in (source, *source["organizations"], *source["memberships"]):
        item.update(valid_from=start.isoformat(), valid_until=end.isoformat())
    approve_source(runtime, source)
    today = start.astimezone(ZoneInfo("Asia/Seoul")).date()
    query = query.model_copy(update={"period_start": today, "period_end": today})
    if ended is True:
        with pytest.raises(HrWorkforceAuthorityError) as error:
            resolve(runtime, query)
        assert error.value.code == "HR_HISTORY_FACT_CONFLICT"
    else:
        result = resolve(runtime, query)
        sources = [
            s
            for person in result["items"]
            if person["employee_ref"] == "worker"
            for i in person["intervals"]
            for s in i["sources"]
        ]
        assert {s["source_kind"] for s in sources} == {
            "LIVE_HISTORY",
            "GOVERNED_HISTORY",
        }
        native_ids = {
            s["membership_id"] for s in sources if s["source_kind"] == "LIVE_HISTORY"
        }
        assert expected_live_id in native_ids
        assert native_ids <= {member["org_membership_id"], expected_live_id}
