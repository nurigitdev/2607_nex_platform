from __future__ import annotations

import importlib.util
import inspect
import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/deployment/run_mybee_w80_ca00m10_tenant_to_journal.py"
SPEC = importlib.util.spec_from_file_location("w80_ca00m10_tenant_to_journal", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
acceptance = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(acceptance)


def test_source_admission_requires_installed_live_dependencies() -> None:
    result = acceptance.run_tenant_to_journal_journey({}, execute=False)

    assert result["status"] == "SOURCE_ADMITTED"
    assert result["slice"] == "W80-CA00M.10"
    assert result["journey_count"] == 1
    assert result["installed_project_seed_profile"] == "MASTER_DATA_ONLY"
    assert result["installed_project_seed_shortcuts"] == []
    assert result["actual_test_postgres_required"] is True
    assert result["actual_remote_generation_required"] is True
    assert result["actual_playwright_required"] is True
    assert result["restart_replay_required"] is True
    assert result["cross_tenant_denial_required"] is True
    assert result["zero_residue_required"] is True
    assert result["scenario_product_residue"] == []


def test_dynamic_baseline_has_distinct_principals_and_canonical_project_codes() -> None:
    baseline, second_business = acceptance._dynamic_baseline("T901")
    principals = {value["subject_id"] for value in baseline["principals"].values()} | {
        second_business["subject_id"]
    }

    assert len(principals) == 4
    assert all(len(project["project_code"]) == 11 for project in baseline["projects"])
    assert all(
        project["project_code"].startswith("T901D26")
        for project in baseline["projects"]
    )
    assert baseline["transactions"][0]["amount"] == "15000000.00"


def test_approved_project_rebinding_is_read_only_and_uses_authoritative_identity(
    monkeypatch,
) -> None:
    baseline, _ = acceptance._dynamic_baseline("T901")
    row = {
        "project_id": "44444444-4444-4444-8444-444444444444",
        "project_code": "T901D260001",
        "project_request_code": "T901R260001",
        "name": "Installed Project",
        "status": "ACTIVE",
        "project_owner_subject_id": "M10-REQUESTER",
        "project_manager_subject_id": "M10-BUSINESS-1",
        "start_date": date(2026, 11, 1),
        "approval_evidence_hash": "sha256:" + "a" * 64,
    }

    class Result:
        def mappings(self):
            return self

        def one_or_none(self):
            return row

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def execute(self, *_args, **_kwargs):
            return Result()

    class Engine:
        def connect(self):
            return Connection()

        def dispose(self):
            return None

    monkeypatch.setattr(acceptance, "create_engine", lambda *_args, **_kwargs: Engine())
    rebound = acceptance._rebind_approved_project_identity(
        baseline,
        "postgresql://unused",
        tenant_id="T901",
        project_request_code="T901R260001",
        project_code="T901D260001",
    )
    assert rebound == row
    assert baseline["projects"] == [row]

    receipt = acceptance._approved_project_receipt(rebound)
    assert receipt["start_date"] == "2026-11-01"
    assert json.loads(json.dumps(receipt))["project_code"] == "T901D260001"


def test_business_and_accounting_approvers_bind_to_distinct_positions() -> None:
    baseline, second_business = acceptance._dynamic_baseline("T903")
    users = (
        {
            **baseline["principals"]["business_approver"],
            "authority_profile": "BUSINESS_APPROVER",
        },
        {
            **second_business,
            "authority_profile": "BUSINESS_APPROVER",
        },
        {
            **baseline["principals"]["accounting_approver"],
            "authority_profile": "ACCOUNTING_APPROVER",
        },
    )

    bindings = acceptance._approval_position_bindings(tenant_id="T903", users=users)

    assert [value["position_type"] for value in bindings] == [
        "TEAM_LEAD",
        "CEO",
        "GROUP_LEAD",
    ]
    assert len({value["subject_id"] for value in bindings}) == 3


def test_approval_position_binding_rejects_incomplete_approver_set() -> None:
    try:
        acceptance._approval_position_bindings(tenant_id="T903", users=())
    except acceptance.TenantToJournalJourneyError as exc:
        assert str(exc) == "M10 requires exactly two business approvers"
    else:
        raise AssertionError("incomplete approver set must fail closed")


def test_approval_position_binding_requires_accounting_approver() -> None:
    baseline, second_business = acceptance._dynamic_baseline("T903")
    users = (
        {
            **baseline["principals"]["business_approver"],
            "authority_profile": "BUSINESS_APPROVER",
        },
        {
            **second_business,
            "authority_profile": "BUSINESS_APPROVER",
        },
    )

    try:
        acceptance._approval_position_bindings(tenant_id="T903", users=users)
    except acceptance.TenantToJournalJourneyError as exc:
        assert str(exc) == "M10 requires exactly one accounting approver"
    else:
        raise AssertionError("missing accounting approver must fail closed")


def test_journal_scenario_requires_two_stages_and_excludes_allocation() -> None:
    baseline, _ = acceptance._dynamic_baseline("T902")
    scenario = acceptance._journal_scenario(baseline)

    assert scenario["expected_business_stages"] == 2
    assert scenario["outcome"] == "JOURNAL_SUCCESS"
    assert baseline["projects"][0]["project_code"] in scenario["prompt"]
    assert "원가 배부는 수행하지 마" in scenario["prompt"]


def test_business_number_profile_uses_installed_company_identity() -> None:
    source = inspect.getsource(acceptance._seed_business_master)

    assert "include_project_outcomes=False" in source
    assert 'business_approval_position_types=("TEAM_LEAD", "CEO")' in source
    assert 'transaction_type="ACCOUNTING_POSTING"' in source
    assert "support.M1_ACCOUNTING_APPROVAL_POSITION_TYPE" in source
    assert "project_id=" not in source
    assert 'tenant_code=str(baseline["tenant"]["tenant_id"])' in source
    assert 'entity_code=str(company["company_code"])' in source
    assert 'company.get("business_timezone") or "Asia/Seoul"' in source
    assert "_bind_single_company_organization_authority" in source


class _OrganizationRepository:
    def __init__(self, units):
        self.units = {value["org_unit_id"]: dict(value) for value in units}
        self.create_count = 0
        self.revise_count = 0

    def organization_snapshot(self, *, tenant_id):
        return {
            "tenant_id": tenant_id,
            "org_units": list(self.units.values()),
        }

    def create_org_unit(self, value):
        self.create_count += 1
        record = {
            "tenant_id": value.tenant_id,
            "org_unit_id": value.org_unit_id,
            "org_unit_code": value.org_unit_code,
            "name": value.name,
            "org_unit_type": value.org_unit_type,
            "parent_org_unit_id": value.parent_org_unit_id,
            "status": value.status,
            "version": value.version,
        }
        self.units[value.org_unit_id] = record
        return dict(record)

    def revise_org_unit(
        self,
        *,
        tenant_id,
        org_unit_id,
        expected_version,
        parent_org_unit_id,
    ):
        self.revise_count += 1
        record = self.units[org_unit_id]
        assert record["tenant_id"] == tenant_id
        assert record["version"] == expected_version
        record["parent_org_unit_id"] = parent_org_unit_id
        record["version"] += 1
        return dict(record)


def test_single_company_organization_authority_binds_root_units_and_replays() -> None:
    repository = _OrganizationRepository(
        (
            {
                "tenant_id": "T903",
                "org_unit_id": "11111111-1111-4111-8111-111111111111",
                "org_unit_code": "BUSINESS",
                "name": "Business",
                "org_unit_type": "TEAM",
                "parent_org_unit_id": None,
                "status": "ACTIVE",
                "version": 1,
            },
            {
                "tenant_id": "T903",
                "org_unit_id": "22222222-2222-4222-8222-222222222222",
                "org_unit_code": "FINANCE",
                "name": "Finance",
                "org_unit_type": "TEAM",
                "parent_org_unit_id": None,
                "status": "ACTIVE",
                "version": 1,
            },
        )
    )
    args = {
        "tenant_id": "T903",
        "company": {"company_code": "C001", "name": "Company"},
        "effective_from": acceptance.datetime(2026, 1, 1, tzinfo=acceptance.UTC),
    }

    first = acceptance._bind_single_company_organization_authority(
        repository, **args
    )
    replay = acceptance._bind_single_company_organization_authority(
        repository, **args
    )

    assert first["created"] is True
    assert first["linked_root_unit_count"] == 2
    assert replay["created"] is False
    assert replay["linked_root_unit_count"] == 0
    assert repository.create_count == 1
    assert repository.revise_count == 2
    assert all(
        value["parent_org_unit_id"] == first["company_org_unit_id"]
        for value in repository.units.values()
        if value["org_unit_type"] == "TEAM"
    )


def test_single_company_organization_authority_rejects_conflicting_company() -> None:
    repository = _OrganizationRepository(
        (
            {
                "tenant_id": "T903",
                "org_unit_id": "33333333-3333-4333-8333-333333333333",
                "org_unit_code": "OTHER",
                "name": "Other Company",
                "org_unit_type": "COMPANY",
                "parent_org_unit_id": None,
                "status": "ACTIVE",
                "version": 1,
            },
        )
    )

    with pytest.raises(
        acceptance.TenantToJournalJourneyError,
        match="organization company authority is ambiguous",
    ):
        acceptance._bind_single_company_organization_authority(
            repository,
            tenant_id="T903",
            company={"company_code": "C001", "name": "Company"},
            effective_from=acceptance.datetime(
                2026, 1, 1, tzinfo=acceptance.UTC
            ),
        )


def test_approved_project_business_readiness_uses_signed_product_api_and_replay(
    monkeypatch,
) -> None:
    calls = []
    work_set = {"work_set_hash": "sha256:" + "b" * 64}

    class Template:
        def approval_request(self, **bindings):
            calls.append(("bindings", bindings))
            return SimpleNamespace(
                method="POST",
                path=f"/internal/v2/projects/{bindings['project_id']}/work-code-sets:approve",
                operation_id="PROJECT.WORK_CODE_SET.APPROVE",
                payload={"tenant_id": bindings["tenant_id"]},
            )

        def admit_work_set(self, value, **_scope):
            assert value == work_set
            return value

        def require_business_ready(self, value, **_scope):
            assert value == {"business_ready": True}
            return SimpleNamespace(
                work_set_hash=work_set["work_set_hash"],
                source_hash="sha256:" + "c" * 64,
            )

    post_count = 0

    def https_json(_host, path, **kwargs):
        nonlocal post_count
        calls.append((path, kwargs))
        if path.endswith("work-code-sets:approve"):
            post_count += 1
            return (201 if post_count == 1 else 200), {"result": {"work_set": work_set}}
        assert path.endswith("business-readiness?effective_on=2026-11-01")
        return 200, {"business_ready": True}

    monkeypatch.setattr(acceptance, "load_d12_project_template", Template)
    monkeypatch.setattr(
        acceptance,
        "_project_agent_binding",
        lambda *_args, **_kwargs: {
            "agent_id": "PA-001",
            "profile_policy_hash": "sha256:" + "d" * 64,
            "last_event_payload_hash": "sha256:" + "e" * 64,
        },
    )
    monkeypatch.setattr(
        acceptance, "_issue_eos_service_token", lambda **_kwargs: "signed-token"
    )
    monkeypatch.setattr(acceptance.installed, "_https_json", https_json)

    result = acceptance._activate_project_business_readiness(
        runtime_dir=Path("/tmp/runtime"),
        materials={},
        ae_database_url="postgresql://unused",
        tenant_id="T901",
        approved_project={
            "project_id": "44444444-4444-4444-8444-444444444444",
            "project_manager_subject_id": "M10-REQUESTER",
            "start_date": date(2026, 11, 1),
            "approval_evidence_hash": "sha256:" + "a" * 64,
        },
    )

    assert result["status"] == "PASS"
    assert result["operation_id"] == "PROJECT.WORK_CODE_SET.APPROVE"
    assert result["replay_status"] == 200
    assert result["secret_included"] is False
    assert post_count == 2
    assert "signed-token" not in str(result)


def test_approved_project_business_readiness_reports_typed_activation_failure(
    monkeypatch,
) -> None:
    class Template:
        def approval_request(self, **bindings):
            return SimpleNamespace(
                method="POST",
                path=f"/internal/v2/projects/{bindings['project_id']}/work-code-sets:approve",
                operation_id="PROJECT.WORK_CODE_SET.APPROVE",
                payload={"tenant_id": bindings["tenant_id"]},
            )

    monkeypatch.setattr(acceptance, "load_d12_project_template", Template)
    monkeypatch.setattr(
        acceptance,
        "_project_agent_binding",
        lambda *_args, **_kwargs: {
            "agent_id": "PA-001",
            "profile_policy_hash": "sha256:" + "d" * 64,
            "last_event_payload_hash": "sha256:" + "e" * 64,
        },
    )
    monkeypatch.setattr(
        acceptance, "_issue_eos_service_token", lambda **_kwargs: "signed-token"
    )
    monkeypatch.setattr(
        acceptance.installed,
        "_https_json",
        lambda *_args, **_kwargs: (
            403,
            {"error_code": "EOS_PROJECT_WORK_CODE_AUTHORIZATION_DENIED"},
        ),
    )

    with pytest.raises(acceptance.TenantToJournalJourneyError) as denied:
        acceptance._activate_project_business_readiness(
            runtime_dir=Path("/tmp/runtime"),
            materials={},
            ae_database_url="postgresql://unused",
            tenant_id="T901",
            approved_project={
                "project_id": "44444444-4444-4444-8444-444444444444",
                "project_manager_subject_id": "M10-REQUESTER",
                "start_date": date(2026, 11, 1),
                "approval_evidence_hash": "sha256:" + "a" * 64,
            },
        )

    assert "status=403" in str(denied.value)
    assert "EOS_PROJECT_WORK_CODE_AUTHORIZATION_DENIED" in str(denied.value)
    assert "signed-token" not in str(denied.value)


def test_runtime_composition_uses_public_journey_and_no_transition_injection() -> None:
    execute_source = inspect.getsource(acceptance._execute)
    playwright_source = acceptance.PLAYWRIGHT_RUNNER.read_text(encoding="utf-8")

    assert "execute_canonical_platform_acceptance" in execute_source
    assert 'phase="journal"' in execute_source
    assert 'phase="project"' in execute_source
    assert "expectedScenarioCount: 1" in playwright_source
    assert "NEX_MYBEE_W80_CA00G7_BUSINESS_APPROVERS_JSON" in playwright_source
    assert "READY_FOR_D04" not in execute_source
    assert "UPDATE ae_runtime_job" not in execute_source
    assert "UPDATE ae_agent_execution" not in execute_source
    assert acceptance._installed_project_seed_shortcuts() == []
    assert not hasattr(acceptance, "_extend_project_and_approval_authority")
    assert "EosBusinessNumberService" in inspect.getsource(
        acceptance._seed_business_master
    )
    assert "SqlAlchemyOaTenantMembershipRegistry" in inspect.getsource(
        acceptance._bind_approver_position_authority
    )
    assert "_runtime_database_failure_summary" in execute_source
    assert "_wc_database_progress_summary" in execute_source
    assert "_eos_approval_authority_summary" in execute_source
    assert 'data-ux-region="primary-result"' in playwright_source
    assert 'name: "전표 등록 결과"' in playwright_source
    assert "result_surface_visible: true" in playwright_source
    assert '"installed-project-manager-capability"' in playwright_source
    assert 'scopes: ["project:work-code:approve"]' in playwright_source
    assert "project_manager_capability_bound" in playwright_source
    assert "project_manager_capability_isolated" in playwright_source


def test_shared_acceptance_seed_keeps_legacy_default_but_admits_master_only() -> None:
    source = inspect.getsource(acceptance.support._seed_eos)

    assert "include_project_outcomes: bool = True" in source
    assert "if include_project_outcomes:" in source
    assert '"projects": len(projects) if include_project_outcomes else 0' in source
    assert '"allocation_plans": 1 if include_project_outcomes else 0' in source


def test_database_evidence_combines_business_and_accounting_decision_sors() -> None:
    source = inspect.getsource(acceptance._database_evidence)

    assert "FROM eos_approval_decision" in source
    assert "FROM eos_scoped_approval_decision" in source
    assert "UNION ALL" in source


def test_summary_reports_protected_facts_without_credentials() -> None:
    summary = acceptance.summary_line(
        {
            "status": "PASS",
            "actual_test_postgres": True,
            "provider_contacted": True,
            "actual_playwright": True,
            "screenshot_count": 11,
            "zero_residue": True,
        }
    )

    assert summary == (
        "mybee_w80_ca00m10_tenant_to_journal=pass "
        "postgres=true provider=true playwright=true screens=11 zero_residue=true"
    )


def test_failed_execution_receipt_preserves_cleanup_fact(monkeypatch) -> None:
    monkeypatch.setattr(
        acceptance,
        "_execute",
        lambda _env, *, root: (_ for _ in ()).throw(
            acceptance.TenantToJournalJourneyError("phase failed; zero_residue=True")
        ),
    )

    result = acceptance.run_tenant_to_journal_journey(
        {acceptance.EXECUTION_ENV: "1"},
        execute=True,
    )

    assert result["status"] == "FAIL"
    assert result["zero_residue"] is True


def test_execute_requires_protected_generation_credential_before_compose() -> None:
    result = acceptance.run_tenant_to_journal_journey(
        {acceptance.EXECUTION_ENV: "1"},
        execute=True,
    )

    assert result["status"] == "FAIL"
    assert result["issues"] == [
        "M10 protected generation configuration is missing: NEX_MO_VLLM_API_KEY"
    ]


def test_generation_provider_environment_admits_protected_credential() -> None:
    acceptance._require_generation_provider_environment(
        {"NEX_MO_VLLM_API_KEY": "protected-value"}
    )


def test_failure_diagnostics_preserve_typed_runtime_and_posting_state(
    monkeypatch,
) -> None:
    class Result:
        def __init__(self, rows=(), *, scalar=None) -> None:
            self._rows = tuple(rows)
            self._scalar = scalar

        def all(self):
            return list(self._rows)

        def first(self):
            return self._rows[0] if self._rows else None

        def scalar_one(self):
            return self._scalar

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def execute(self, statement, _params):
            source = str(statement)
            if "FROM ae_executable_step" in source:
                return Result((("PA", "E01", "SUCCEEDED", None),))
            if "FROM ae_step_result" in source:
                return Result(
                    (("PA", "E01", "FAILED", "EOS_POSTING_REJECTED", None, None, None),)
                )
            if "FROM ae_agent_result" in source:
                return Result((("PA", "FAILED"),))
            if "FROM eos_business_operation" in source:
                return Result((("FINANCE.VOUCHER.POST", "NOT_COMMITTED"),))
            if "FROM eos_voucher_candidate" in source:
                return Result((("READY_FOR_REVIEW",),))
            if "FROM eos_journal_header" in source:
                return Result(scalar=0)
            raise AssertionError(source)

    class Engine:
        def connect(self):
            return Connection()

        def dispose(self):
            return None

    monkeypatch.setattr(acceptance, "create_engine", lambda *_args, **_kwargs: Engine())

    assert acceptance._runtime_step_result_failure_summary(
        "postgresql://unused", tenant_id="T903"
    ) == (
        "steps=PA:E01:SUCCEEDED:none,"
        "results=PA:E01:FAILED:EOS_POSTING_REJECTED:none:none:none,"
        "agent_results=PA:FAILED"
    )
    assert acceptance._eos_posting_failure_summary(
        "postgresql://unused", tenant_id="T903"
    ) == (
        "operations=FINANCE.VOUCHER.POST:NOT_COMMITTED,"
        "candidate=READY_FOR_REVIEW,journals=0"
    )


def test_bounded_failure_diagnostics_reject_unstructured_values() -> None:
    rows = (("PA", "secret value"),) * 30

    summary = acceptance._bounded_diagnostic_rows(rows)

    assert summary.count("PA:invalid") == 24
