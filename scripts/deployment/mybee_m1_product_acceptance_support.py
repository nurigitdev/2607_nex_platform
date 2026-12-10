from __future__ import annotations

import json
import time
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from nex_eos import (
    EOS_APPROVAL_DECISION_TABLE,
    EOS_APPROVAL_INSTANCE_TABLE,
    EOS_APPROVAL_PROOF_TABLE,
    EOS_APPROVAL_STAGE_TABLE,
    EOS_BUSINESS_OPERATION_TABLE,
    AccountCatalogReleaseInput,
    AccountingPeriodInput,
    AccountInput,
    ApprovalPolicyInput,
    ApprovalPolicyStageInput,
    CoaAdoptionCommand,
    CoaBindingCommand,
    CoaDefinitionReleaseInput,
    CoaEntryInput,
    CompanyAccountPolicyInput,
    FxRatePolicyInput,
    FxRateSnapshotInput,
    LegalEntityInput,
    NvtProjectInput,
    OrgUnitInput,
    PositionAssignmentInput,
    PositionInput,
    PostingRuleReleaseInput,
    ProjectCompanyBindingInput,
    ProjectInput,
    ProjectMembershipInput,
    ProjectWorkCodeSetApproval,
    SqlAlchemyEosAccountCatalogRepository,
    SqlAlchemyEosAccountingPeriodRepository,
    SqlAlchemyEosAllocationPlanRepository,
    SqlAlchemyEosApprovalPolicyRepository,
    SqlAlchemyEosCoaOperationsRepository,
    SqlAlchemyEosFxRateRepository,
    SqlAlchemyEosLegalEntityRepository,
    SqlAlchemyEosOrganizationRepository,
    SqlAlchemyEosProjectMembershipRepository,
    SqlAlchemyEosProjectRepository,
    SqlAlchemyEosProjectWorkCodeRepository,
    SqlAlchemyEosUnifiedCoaRepository,
    allocation_plans,
    fx_policy_hash,
)
from nex_eos.project_applications import PROJECT_REFERENCE_RESOLVE_SCOPE
from nex_eos.project_entitlement_events import append_project_entitlement_snapshot
from nex_eos.project_lifecycle_events import append_project_lifecycle_event
from nex_oa.credentials import SqlAlchemyOaCredentialRegistry
from nex_oa.memberships import SqlAlchemyOaTenantMembershipRegistry
from nex_oa.subjects import SqlAlchemyOaSubjectRegistry
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_BASELINE_PATH = (
    ROOT / "scripts/deployment/data/mybee_m1_product_acceptance.v1.json"
)
PROFILE_POLICY_REF = "policy://nex-platform/project-agent-lifecycle/v1"
M1_BUSINESS_APPROVAL_POSITION_TYPE = "TEAM_LEAD"
M1_ACCOUNTING_APPROVAL_POSITION_TYPE = "GROUP_LEAD"
M1_NSL_WRITE_APPROVER_ROLE = "finance_approver"
W80_CA00G7_BUSINESS_POSITION_TYPES = (
    "TEAM_LEAD",
    "GROUP_LEAD",
    "CEO",
)
M1_APPROVAL_ORG_UNIT_KEYS = {
    "business": "org-business",
    "accounting": "org-accounting",
}
HASH_A = "sha256:" + "a" * 64
HASH_B = "sha256:" + "b" * 64
HASH_C = "sha256:" + "c" * 64
HASH_D = "sha256:" + "d" * 64
HASH_E = "sha256:" + "e" * 64

_OA_SCOPES = {
    "requester": (
        "workspace:use",
        PROJECT_REFERENCE_RESOLVE_SCOPE,
        "finance:document:read",
        "finance:voucher-candidate:create",
        "finance:journal:request-approval",
        "finance:report:read",
        "project:work-code:read",
        "project:pnl:read",
    ),
    "business_approver": (
        "workspace:use",
        "approval:read",
        "approval:decide",
        "finance:allocation:execute",
        "finance:report:read",
        "project:pnl:read",
    ),
    "accounting_approver": (
        "workspace:use",
        "approval:read",
        "approval:decide",
        "finance:journal:approve",
        "finance:cost-allocation-plan:approve",
        "finance:report:read",
        "project:pnl:read",
    ),
}


class M1ProductAcceptanceSupportError(RuntimeError):
    pass


def load_acceptance_baseline(path: Path = DEFAULT_BASELINE_PATH) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise M1ProductAcceptanceSupportError(
            "M1 product acceptance baseline is unreadable"
        ) from exc
    if not isinstance(value, dict) or value.get("schema_version") != (
        "mybee_m1_product_acceptance.v1"
    ):
        raise M1ProductAcceptanceSupportError(
            "M1 product acceptance baseline schema drifted"
        )
    projects = value.get("projects")
    transactions = value.get("transactions")
    if (
        not isinstance(projects, list)
        or len(projects) != 2
        or not isinstance(transactions, list)
        or len(transactions) < 2
    ):
        raise M1ProductAcceptanceSupportError(
            "M1 product acceptance requires two Projects and two transactions"
        )
    ratios = sum(Decimal(str(item["allocation_ratio"])) for item in projects)
    if ratios != Decimal("1.000000000000"):
        raise M1ProductAcceptanceSupportError(
            "M1 product acceptance allocation ratios must sum to one"
        )
    if projects[0]["project_code"] == projects[1]["project_code"]:
        raise M1ProductAcceptanceSupportError(
            "M1 product acceptance Project codes must be distinct"
        )
    principals = value.get("principals")
    required_principals = (
        "requester",
        "business_approver",
        "accounting_approver",
    )
    if not isinstance(principals, Mapping) or any(
        not isinstance(principals.get(role), Mapping)
        for role in required_principals
    ):
        raise M1ProductAcceptanceSupportError(
            "M1 product acceptance requires three separated principals"
        )
    subject_ids = {
        str(principals[role].get("subject_id") or "")
        for role in required_principals
    }
    employee_ids = {
        str(principals[role].get("employee_id") or "")
        for role in required_principals
    }
    if "" in subject_ids or "" in employee_ids or len(subject_ids) != 3 or len(
        employee_ids
    ) != 3:
        raise M1ProductAcceptanceSupportError(
            "M1 product acceptance SoD principals must be non-empty and distinct"
        )
    return value


def baseline_digest(value: Mapping[str, Any]) -> str:
    return semantic_sha256_hash_ref(
        {"domain": "MYBEE-M1-PRODUCT-ACCEPTANCE-BASELINE-V1", **dict(value)}
    )


def build_transaction_prompt(
    baseline: Mapping[str, Any], *, transaction_index: int
) -> str:
    transaction = baseline["transactions"][transaction_index]
    projects = baseline["projects"]
    return (
        f"회사 코드 {baseline['company']['company_code']} 기준으로 "
        f"{baseline['recognition_date']} 공급사 {transaction['counterparty']}의 "
        f"{transaction['currency']} {transaction['amount']} 용역비를 전표 처리하고 "
        f"승인해줘. 주 Project는 {projects[0]['project_code']}이고 배부는 "
        f"{projects[0]['project_code']} 40%, {projects[1]['project_code']} 60%로 "
        f"해줘. 문서 제목은 {transaction['document_subject']}야."
    )


def build_journal_prompt(
    baseline: Mapping[str, Any], *, transaction_index: int
) -> str:
    transaction = baseline["transactions"][transaction_index]
    project = baseline["projects"][0]
    return (
        f"회사 코드 {baseline['company']['company_code']} 기준으로 "
        f"{baseline['recognition_date']} 공급사 {transaction['counterparty']}의 "
        f"{transaction['currency']} {transaction['amount']} 용역비를 "
        f"Project {project['project_code']}의 전표로 처리하고 승인해줘. "
        f"문서 제목은 {transaction['document_subject']}야. "
        "이 요청에서는 Project 원가 배부를 수행하지 마."
    )


def build_accounting_allocation_prompt(
    baseline: Mapping[str, Any],
    *,
    company_id: str,
    journal_id: str,
    source_record_line_ref: str,
) -> str:
    allocation = baseline["allocation"]
    project_text = ", ".join(
        f"{item['project_code']} {Decimal(str(item['allocation_ratio'])) * 100}%"
        for item in baseline["projects"]
    )
    return (
        "독립적인 회계 배부 업무로 처리해줘. "
        f"company_id는 {company_id}, journal_id는 {journal_id}, "
        f"source_record_line_ref는 {source_record_line_ref}, "
        f"source_kind는 {allocation['source_kind']}이고 "
        f"Project 배부 비율은 {project_text}야. "
        "기존 전표를 수정하거나 새 전표를 생성하지 말고 배부와 Project P&L 갱신만 수행해줘."
    )


def seed_acceptance_authority(
    urls: Mapping[str, str],
    *,
    requester_password: str,
    business_approver_password: str,
    accounting_approver_password: str,
    baseline: Mapping[str, Any] | None = None,
    business_approver_position_types: Sequence[str] = (),
) -> dict[str, Any]:
    data = dict(baseline or load_acceptance_baseline())
    tenant_id = str(data["tenant"]["tenant_id"])
    oa_engine = create_engine(urls["nex-oa"], poolclass=NullPool)
    eos_engine = create_engine(urls["nex-eos"], poolclass=NullPool)
    try:
        _seed_oa(
            oa_engine,
            data,
            requester_password=requester_password,
            business_approver_password=business_approver_password,
            accounting_approver_password=accounting_approver_password,
            business_approver_position_types=business_approver_position_types,
        )
        eos = _seed_eos(eos_engine, data)
        return {
            "schema_version": "mybee_m1_product_acceptance_seed.v1",
            "tenant_id": tenant_id,
            "baseline_digest": baseline_digest(data),
            "requester_subject_id": data["principals"]["requester"]["subject_id"],
            "business_approver_subject_id": data["principals"][
                "business_approver"
            ]["subject_id"],
            "accounting_approver_subject_id": data["principals"][
                "accounting_approver"
            ]["subject_id"],
            "project_codes": [item["project_code"] for item in data["projects"]],
            "authority_records": eos,
            "post_request_business_mutations": 0,
        }
    finally:
        oa_engine.dispose()
        eos_engine.dispose()


def seed_w80_ca00g7_approval_matrix(
    urls: Mapping[str, str],
    *,
    baseline: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Install acceptance-only tier policies before a protected G7 request."""
    data = dict(baseline or load_acceptance_baseline())
    tenant_id = str(data["tenant"]["tenant_id"])
    principal = data["principals"]["business_approver"]
    oa_engine = create_engine(urls["nex-oa"], poolclass=NullPool)
    eos_engine = create_engine(urls["nex-eos"], poolclass=NullPool)
    try:
        oa_factory = sessionmaker(bind=oa_engine, expire_on_commit=False)
        subjects = SqlAlchemyOaSubjectRegistry(oa_factory)
        memberships = SqlAlchemyOaTenantMembershipRegistry(
            oa_factory, subject_registry=subjects
        )
        membership = memberships.get_membership(
            tenant_id=tenant_id,
            subject_id=str(principal["subject_id"]),
        )
        actual_roles = _membership_roles(membership)
        missing_roles = set(W80_CA00G7_BUSINESS_POSITION_TYPES) - actual_roles
        if missing_roles:
            raise M1ProductAcceptanceSupportError(
                "W80 CA00G7 business approver role admission is incomplete: "
                + ",".join(sorted(missing_roles))
            )

        eos_factory = sessionmaker(bind=eos_engine, expire_on_commit=False)
        policies = SqlAlchemyEosApprovalPolicyRepository(eos_factory)
        effective_from = datetime(2026, 1, 1, tzinfo=UTC)
        tiers = (
            (
                "low",
                None,
                Decimal("14000000.00"),
                W80_CA00G7_BUSINESS_POSITION_TYPES[:1],
            ),
            (
                "middle",
                Decimal("14000000.00"),
                Decimal("16000000.00"),
                W80_CA00G7_BUSINESS_POSITION_TYPES[:2],
            ),
            (
                "high",
                Decimal("16000000.00"),
                None,
                W80_CA00G7_BUSINESS_POSITION_TYPES,
            ),
        )
        projections = []
        for key, minimum, maximum, positions in tiers:
            projections.append(
                policies.create_policy(
                    ApprovalPolicyInput(
                        tenant_id=tenant_id,
                        approval_policy_id=_id(f"w80-ca00g7-{key}-policy"),
                        policy_key=f"mybee.w80.ca00g7.{key}",
                        name=f"W80 CA00G7 {key} tier approval",
                        approval_domain="BUSINESS_FORMAL",
                        effective_from=effective_from,
                        stages=tuple(
                            ApprovalPolicyStageInput(position) for position in positions
                        ),
                        minimum_amount=minimum,
                        maximum_amount=maximum,
                        transaction_type="DOCUMENT_SIGNOFF",
                    )
                )
            )
        return {
            "schema_version": "mybee_w80_ca00g7_approval_matrix_seed.v1",
            "tenant_id": tenant_id,
            "policy_count": len(projections),
            "stage_counts": [len(item["stages"]) for item in projections],
            "thresholds_are_acceptance_data": True,
            "post_request_mutations": 0,
        }
    finally:
        oa_engine.dispose()
        eos_engine.dispose()


def _membership_roles(snapshot: Mapping[str, Any] | None) -> set[str]:
    if snapshot is None:
        return set()
    membership = snapshot.get("membership")
    if not isinstance(membership, Mapping):
        return set()
    roles = membership.get("roles")
    if not isinstance(roles, list):
        return set()
    return {str(role) for role in roles}


def wait_for_installed_authority(
    urls: Mapping[str, str],
    *,
    tenant_id: str,
    expected_project_count: int,
    timeout_seconds: float = 90.0,
) -> dict[str, int]:
    engines = {
        service: create_engine(urls[service], poolclass=NullPool)
        for service in ("nex-oa", "nex-ae-api", "nex-eos")
    }
    try:
        deadline = time.monotonic() + timeout_seconds
        latest: dict[str, int] = {}
        while time.monotonic() < deadline:
            with engines["nex-eos"].connect() as connection:
                latest["pending_outbox"] = int(
                    connection.execute(
                        text(
                            "SELECT count(*) FROM eos_outbox WHERE tenant_id=:tenant "
                            "AND delivery_state <> 'PUBLISHED'"
                        ),
                        {"tenant": tenant_id},
                    ).scalar_one()
                )
            with engines["nex-ae-api"].connect() as connection:
                latest["project_agents"] = int(
                    connection.execute(
                        text(
                            "SELECT count(*) FROM ae_project_agent_sync "
                            "WHERE tenant_id=:tenant AND project_state='ACTIVE'"
                        ),
                        {"tenant": tenant_id},
                    ).scalar_one()
                )
            with engines["nex-oa"].connect() as connection:
                latest["entitlement_events"] = int(
                    connection.execute(
                        text(
                            "SELECT count(*) FROM oa_project_entitlement_inbox "
                            "WHERE tenant_id=:tenant"
                        ),
                        {"tenant": tenant_id},
                    ).scalar_one()
                )
            if (
                latest["pending_outbox"] == 0
                and latest["project_agents"] == expected_project_count
                and latest["entitlement_events"] == expected_project_count
            ):
                return latest
            time.sleep(0.5)
        raise M1ProductAcceptanceSupportError(
            f"installed authority synchronization timed out: {latest}"
        )
    finally:
        for engine in engines.values():
            engine.dispose()


def _seed_oa(
    engine: Engine,
    baseline: Mapping[str, Any],
    *,
    requester_password: str,
    business_approver_password: str,
    accounting_approver_password: str,
    business_approver_position_types: Sequence[str] = (),
) -> None:
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    subjects = SqlAlchemyOaSubjectRegistry(factory)
    memberships = SqlAlchemyOaTenantMembershipRegistry(
        factory, subject_registry=subjects
    )
    credentials = SqlAlchemyOaCredentialRegistry(
        factory, subject_registry=subjects
    )
    tenant_id = baseline["tenant"]["tenant_id"]
    passwords = {
        "requester": requester_password,
        "business_approver": business_approver_password,
        "accounting_approver": accounting_approver_password,
    }
    business_roles = tuple(
        dict.fromkeys(
            (
                M1_BUSINESS_APPROVAL_POSITION_TYPE,
                *business_approver_position_types,
            )
        )
    )
    approval_roles = {
        "business_approver": business_roles,
        "accounting_approver": (
            M1_ACCOUNTING_APPROVAL_POSITION_TYPE,
            M1_NSL_WRITE_APPROVER_ROLE,
        ),
    }
    for role in ("requester", "business_approver", "accounting_approver"):
        principal = baseline["principals"][role]
        credentials.ensure_credential(
            {
                "tenant_id": tenant_id,
                "employee_id": principal["employee_id"],
                "subject_id": principal["subject_id"],
                "password": passwords[role],
                "subject_display_name": principal["display_name"],
                "credential_metadata": {
                    "source": "mybee-m1-product-acceptance"
                },
            }
        )
        memberships.ensure_membership(
            {
                "tenant_id": tenant_id,
                "subject_id": principal["subject_id"],
                "tenant_display_name": baseline["tenant"]["display_name"],
                "subject_display_name": principal["display_name"],
                "roles": [
                    "employee",
                    f"m1-{role}",
                    *approval_roles.get(role, ()),
                ],
                "scopes": list(_OA_SCOPES[role]),
                "membership_metadata": {
                    "source": "mybee-m1-product-acceptance"
                },
            }
        )


def _seed_eos(
    engine: Engine,
    baseline: Mapping[str, Any],
    *,
    include_project_outcomes: bool = True,
    business_approval_position_types: Sequence[str] = (
        M1_BUSINESS_APPROVAL_POSITION_TYPE,
    ),
) -> dict[str, int]:
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    tenant_id = str(baseline["tenant"]["tenant_id"])
    company = baseline["company"]
    requester = baseline["principals"]["requester"]
    business_approver = baseline["principals"]["business_approver"]
    accounting_approver = baseline["principals"]["accounting_approver"]
    projects = baseline["projects"]
    effective_on = date(2026, 1, 1)
    now = datetime(2026, 11, 18, 1, 0, tzinfo=UTC)
    legal = SqlAlchemyEosLegalEntityRepository(factory)
    project_repository = SqlAlchemyEosProjectRepository(factory)
    memberships = SqlAlchemyEosProjectMembershipRepository(factory)
    organization = SqlAlchemyEosOrganizationRepository(factory)

    legal.create_legal_entity(
        LegalEntityInput(
            tenant_id,
            company["company_id"],
            company["company_code"],
            company["name"],
            company["functional_currency"],
            company["functional_currency"],
            "Asia/Seoul",
            effective_on,
        )
    )
    nvt_id = _id("nvt")
    project_repository.create_nvt_project(
        NvtProjectInput(tenant_id, nvt_id, "NVT-M1A7", "M1 Acceptance")
    )
    if include_project_outcomes:
        for index, project in enumerate(projects):
            project_repository.create_project(
                ProjectInput(
                    tenant_id,
                    project["project_id"],
                    project["project_code"],
                    project["name"],
                    nvt_project_id=nvt_id,
                    status="ACTIVE",
                    start_date=effective_on,
                    currency="KRW",
                    project_request_code=project["project_request_code"],
                    purpose_type="D",
                    origin="APPROVED_APPLICATION",
                    approval_evidence_ref=f"acceptance:m1:project:{index + 1}",
                    approval_evidence_hash=HASH_A,
                    project_owner_subject_id=requester["subject_id"],
                    project_manager_subject_id=requester["subject_id"],
                    agent_sync_state="PENDING",
                    authorization_sync_state="PENDING",
                    authorization_version=1,
                )
            )
            legal.create_project_company_binding(
                ProjectCompanyBindingInput(
                    tenant_id,
                    _id(f"binding-{'a' if index == 0 else 'b'}"),
                    project["project_id"],
                    company["company_id"],
                    effective_on,
                    HASH_A,
                )
            )
            for role, member_role in (
                ("requester", "OWNER"),
                ("business_approver", "MEMBER"),
                ("accounting_approver", "MEMBER"),
            ):
                principal = baseline["principals"][role]
                memberships.add_membership(
                    ProjectMembershipInput(
                        tenant_id,
                        _id(
                            f"membership-{'a' if index == 0 else 'b'}-{role}"
                        ),
                        project["project_id"],
                        principal["subject_id"],
                        member_role,
                        requester["subject_id"],
                        valid_from=now,
                    )
                )

    for key, code, name, position_type, principal in (
        (
            "business",
            "M1-BUSINESS",
            "M1 Business",
            M1_BUSINESS_APPROVAL_POSITION_TYPE,
            business_approver,
        ),
        (
            "accounting",
            "M1-FINANCE",
            "M1 Finance",
            M1_ACCOUNTING_APPROVAL_POSITION_TYPE,
            accounting_approver,
        ),
    ):
        organization.create_org_unit(
            OrgUnitInput(
                tenant_id,
                _approval_org_unit_id(key),
                code,
                name,
                "TEAM",
                now,
            )
        )
        organization.create_position(
            PositionInput(
                tenant_id,
                _id(f"position-{key}"),
                position_type,
                _approval_org_unit_id(key),
            )
        )
        organization.assign_position(
            PositionAssignmentInput(
                tenant_id,
                _id(f"position-assignment-{key}"),
                _id(f"position-{key}"),
                {"type": "oa.user", "id": principal["subject_id"]},
                now,
            )
        )
    SqlAlchemyEosAccountingPeriodRepository(factory).create_open_period(
        AccountingPeriodInput(
            tenant_id,
            company["company_id"],
            _id("period"),
            2026,
            11,
            date(2026, 11, 1),
            date(2026, 11, 30),
        )
    )
    _seed_accounts_and_coa(factory, baseline)
    _seed_fx(factory, baseline)
    _seed_approval_policies(
        factory,
        baseline,
        now=now,
        include_project_outcomes=include_project_outcomes,
        business_approval_position_types=business_approval_position_types,
    )
    if include_project_outcomes:
        _seed_work_codes(factory, baseline, effective_on=effective_on)
        _seed_allocation_plan(factory, baseline, now=now)

    project_agent_ids = []
    if include_project_outcomes:
        with factory.begin() as session:
            for project in projects:
                append_project_entitlement_snapshot(
                    session,
                    tenant_id=tenant_id,
                    project_id=project["project_id"],
                    project_code=project["project_code"],
                    project_status="ACTIVE",
                    source_version=1,
                    members=(
                        {
                            "subject_id": requester["subject_id"],
                            "project_role": "OWNER",
                        },
                        {
                            "subject_id": business_approver["subject_id"],
                            "project_role": "MEMBER",
                        },
                        {
                            "subject_id": accounting_approver["subject_id"],
                            "project_role": "MEMBER",
                        },
                    ),
                    correlation_id=(
                        f"m1-acceptance-entitlement-{project['project_code']}"
                    ),
                    causation_id=f"m1-acceptance-project-{project['project_code']}",
                    occurred_at=now,
                )
                append_project_lifecycle_event(
                    session,
                    tenant_id=tenant_id,
                    project_id=project["project_id"],
                    project_code=project["project_code"],
                    previous_state="SUBMITTED",
                    current_state="ACTIVE",
                    project_version=1,
                    profile_policy_ref=PROFILE_POLICY_REF,
                    correlation_id=(
                        f"m1-acceptance-lifecycle-{project['project_code']}"
                    ),
                    causation_id=f"m1-acceptance-project-{project['project_code']}",
                    occurred_at=now,
                )
                project_agent_ids.append(
                    _project_agent_id(tenant_id, project["project_id"])
                )
    return {
        "legal_entity": 1,
        "projects": len(projects) if include_project_outcomes else 0,
        "project_memberships": len(projects) * 3 if include_project_outcomes else 0,
        "project_agents_expected": len(project_agent_ids),
        "approval_policies": 2 if include_project_outcomes else 1,
        "allocation_plans": 1 if include_project_outcomes else 0,
        "post_request_business_mutations": 0,
    }


def _seed_accounts_and_coa(factory: Any, baseline: Mapping[str, Any]) -> None:
    tenant_id = baseline["tenant"]["tenant_id"]
    company_id = baseline["company"]["company_id"]
    catalog = SqlAlchemyEosAccountCatalogRepository(factory)
    catalog.create_catalog_release(
        AccountCatalogReleaseInput(
            tenant_id,
            _id("catalog"),
            "acceptance://mybee/m1/coa/v1",
            "2026.11",
            HASH_A,
            date(2026, 1, 1),
            "m1-product-acceptance",
            HASH_B,
        )
    )
    catalog.create_posting_rule_release(
        PostingRuleReleaseInput(
            tenant_id,
            _id("posting-rule"),
            company_id,
            _id("catalog"),
            "MYBEE-M1-ACCEPTANCE",
            1,
            HASH_B,
            date(2026, 1, 1),
            HASH_C,
            HASH_A,
        )
    )
    account_specs = (
        (
            "debit",
            "80201002",
            "M1 Other Expense",
            "EXPENSE",
            "OTHER_EXPENSE",
            "PL.OTHER_EXPENSE",
            False,
        ),
        (
            "credit",
            "20101002",
            "M1 Accounts Payable FX",
            "LIABILITY",
            "ACCOUNTS_PAYABLE",
            "BS.ACCOUNTS_PAYABLE",
            True,
        ),
        (
            "employee-benefit",
            "60101005",
            "Employee Benefits",
            "EXPENSE",
            "EXPENSE_GENERAL",
            "PL.SGA.EMPLOYEE_BENEFIT",
            False,
        ),
        (
            "travel",
            "60102001",
            "Travel and Transportation",
            "EXPENSE",
            "EXPENSE_GENERAL",
            "PL.SGA.TRAVEL",
            False,
        ),
        (
            "other-payables",
            "20102001",
            "Other Payables",
            "LIABILITY",
            "LIABILITY_GENERAL",
            "BS.OTHER_PAYABLES",
            True,
        ),
    )
    for key, code, name, category, account_type, statement, monetary in account_specs:
        catalog.create_approved_account(
            account=AccountInput(
                tenant_id,
                _id(f"account-{key}"),
                code,
                name,
                category,
                account_type,
                date(2026, 1, 1),
            ),
            policy=CompanyAccountPolicyInput(
                tenant_id,
                _id(f"account-policy-{key}"),
                company_id,
                _id(f"account-{key}"),
                _id("catalog"),
                _id("posting-rule"),
                True,
                monetary,
                statement,
                ("USD", "KRW"),
                date(2026, 1, 1),
                HASH_B,
            ),
        )

    entries = _coa_entries()
    unified = SqlAlchemyEosUnifiedCoaRepository(factory)
    unified.create_draft_release(
        release=CoaDefinitionReleaseInput(
            _id("coa-release"),
            "GLOBAL",
            "MYBEE-KIFRS-M1",
            "2026.11",
            date(2026, 1, 1),
            "acceptance://mybee/m1/coa/v1",
            HASH_A,
            HASH_B,
            HASH_C,
            "m1-product-acceptance",
        ),
        entries=entries,
    )
    operations = SqlAlchemyEosCoaOperationsRepository(factory)
    with factory.begin() as session:
        operations.publish_release(
            session,
            command=_coa_publication_command(),
        )
        operations.adopt_release(
            session,
            CoaAdoptionCommand(
                tenant_id,
                _id("coa-adoption"),
                company_id,
                _id("coa-release"),
                date(2026, 1, 1),
                HASH_B,
                "m1-product-acceptance",
                (
                    CoaBindingCommand(
                        _id("coa-binding-debit"),
                        _id("coa-debit"),
                        _id("account-debit"),
                        HASH_B,
                    ),
                    CoaBindingCommand(
                        _id("coa-binding-credit"),
                        _id("coa-credit"),
                        _id("account-credit"),
                        HASH_B,
                    ),
                    CoaBindingCommand(
                        _id("coa-binding-employee-benefit"),
                        _id("coa-employee-benefit"),
                        _id("account-employee-benefit"),
                        HASH_B,
                    ),
                    CoaBindingCommand(
                        _id("coa-binding-travel"),
                        _id("coa-travel"),
                        _id("account-travel"),
                        HASH_B,
                    ),
                    CoaBindingCommand(
                        _id("coa-binding-other-payables"),
                        _id("coa-other-payables"),
                        _id("account-other-payables"),
                        HASH_B,
                    ),
                ),
            ),
        )


def _coa_publication_command():
    from nex_eos.coa_operations import CoaPublicationCommand

    return CoaPublicationCommand(
        _id("coa-release"),
        "acceptance://mybee/m1/coa/v1",
        HASH_A,
        HASH_B,
        HASH_C,
        "m1-product-acceptance",
    )


def _coa_entries() -> tuple[CoaEntryInput, ...]:
    specs = (
        ("coa-root-expense", "80000000", "MB-COA-EXPENSE", "Expense", 1, "EXPENSE", "ACCOUNT_GROUP", "DR", False, None),
        ("coa-group-expense", "80200000", "MB-COA-NONOPERATING-EXPENSE", "Non-operating expense", 2, "EXPENSE", "ACCOUNT_GROUP", "DR", False, "coa-root-expense"),
        ("coa-family-expense", "80201000", "MB-COA-OTHER-EXPENSE-FAMILY", "Other expense family", 3, "EXPENSE", "ACCOUNT_GROUP", "DR", False, "coa-group-expense"),
        ("coa-debit", "80201002", "MB-COA-OTHER-EXPENSE", "Other expense", 4, "EXPENSE", "OTHER_EXPENSE", "DR", True, "coa-family-expense"),
        ("coa-root-liability", "20000000", "MB-COA-LIABILITY", "Liability", 1, "LIABILITY", "ACCOUNT_GROUP", "CR", False, None),
        ("coa-group-liability", "20100000", "MB-COA-CURRENT-LIABILITY", "Current liability", 2, "LIABILITY", "ACCOUNT_GROUP", "CR", False, "coa-root-liability"),
        ("coa-family-liability", "20101000", "MB-COA-ACCOUNTS-PAYABLE-FAMILY", "Accounts payable family", 3, "LIABILITY", "ACCOUNT_GROUP", "CR", False, "coa-group-liability"),
        ("coa-credit", "20101002", "MB-COA-ACCOUNTS-PAYABLE-FX", "Accounts payable FX", 4, "LIABILITY", "ACCOUNTS_PAYABLE", "CR", True, "coa-family-liability"),
        (
            "coa-family-other-payables",
            "20102000",
            "MB-COA-FAM-20102",
            "Other payables family",
            3,
            "LIABILITY",
            "ACCOUNT_GROUP",
            "CR",
            False,
            "coa-group-liability",
        ),
        (
            "coa-other-payables",
            "20102001",
            "MB-COA-OTHER-PAYABLES",
            "Other payables",
            4,
            "LIABILITY",
            "LIABILITY_GENERAL",
            "CR",
            True,
            "coa-family-other-payables",
        ),
        (
            "coa-root-sga",
            "60000000",
            "MB-COA-ROOT-6",
            "Selling and administrative expenses",
            1,
            "EXPENSE",
            "ACCOUNT_GROUP",
            "DR",
            False,
            None,
        ),
        (
            "coa-group-sga",
            "60100000",
            "MB-COA-GRP-601",
            "Selling and administrative expenses",
            2,
            "EXPENSE",
            "ACCOUNT_GROUP",
            "DR",
            False,
            "coa-root-sga",
        ),
        (
            "coa-family-employee-benefit",
            "60101000",
            "MB-COA-FAM-60101",
            "Payroll and employee benefits",
            3,
            "EXPENSE",
            "ACCOUNT_GROUP",
            "DR",
            False,
            "coa-group-sga",
        ),
        (
            "coa-employee-benefit",
            "60101005",
            "MB-COA-SGA-EMPLOYEE-BENEFIT",
            "Employee benefits",
            4,
            "EXPENSE",
            "EXPENSE_GENERAL",
            "DR",
            True,
            "coa-family-employee-benefit",
        ),
        (
            "coa-family-travel",
            "60102000",
            "MB-COA-FAM-60102",
            "Travel and business expenses",
            3,
            "EXPENSE",
            "ACCOUNT_GROUP",
            "DR",
            False,
            "coa-group-sga",
        ),
        (
            "coa-travel",
            "60102001",
            "MB-COA-SGA-TRAVEL",
            "Travel and transportation",
            4,
            "EXPENSE",
            "EXPENSE_GENERAL",
            "DR",
            True,
            "coa-family-travel",
        ),
    )
    return tuple(
        CoaEntryInput(
            _id(identity),
            code,
            semantic,
            name,
            level,
            category,
            account_type,
            balance,
            False,
            postable,
            account_type == "ACCOUNTS_PAYABLE",
            "mybee-m1-product-acceptance.v1",
            semantic_sha256_hash_ref({"identity": identity, "code": code}),
            parent_entry_id=_id(parent) if parent else None,
        )
        for identity, code, semantic, name, level, category, account_type, balance, postable, parent in specs
    )


def _seed_fx(factory: Any, baseline: Mapping[str, Any]) -> None:
    fx = baseline["fx"]
    tenant_id = baseline["tenant"]["tenant_id"]
    company_id = baseline["company"]["company_id"]
    policy_semantics = {
        "tenant_id": tenant_id,
        "company_id": company_id,
        "policy_id": _id("fx-policy"),
        "version": 1,
        "purpose": "TRANSACTION_SPOT",
        "base_currency": fx["base_currency"],
        "quote_currency": fx["quote_currency"],
        "rate_kind": "MARKET_BASE",
        "source_provider_id": fx["source_provider_id"],
        "publication_selector": "FINAL",
        "effective_from": "2026-01-01",
        "effective_to": None,
        "allow_previous_business_day": True,
        "max_staleness_business_days": 3,
        "rounding_mode": "HALF_EVEN",
        "rate_decimal_scale": 6,
        "approved_by": baseline["principals"]["accounting_approver"]["subject_id"],
        "approval_proof_hash": HASH_A,
    }
    repository = SqlAlchemyEosFxRateRepository(factory)
    repository.create_approved_policy(
        FxRatePolicyInput(
            tenant_id,
            company_id,
            _id("fx-policy"),
            1,
            "TRANSACTION_SPOT",
            fx["base_currency"],
            fx["quote_currency"],
            "MARKET_BASE",
            fx["source_provider_id"],
            "FINAL",
            date(2026, 1, 1),
            True,
            3,
            "HALF_EVEN",
            6,
            baseline["principals"]["accounting_approver"]["subject_id"],
            HASH_A,
            fx_policy_hash(policy_semantics),
        )
    )
    observed = date.fromisoformat(str(baseline["recognition_date"]))
    repository.import_approved_snapshot(
        FxRateSnapshotInput(
            tenant_id,
            company_id,
            _id("fx-snapshot"),
            _id("fx-policy"),
            1,
            fx["source_provider_id"],
            fx["base_currency"],
            fx["quote_currency"],
            Decimal(str(fx["quote_unit"])),
            Decimal(str(fx["published_rate"])),
            observed,
            observed,
            datetime(2026, 11, 18, 0, 30, tzinfo=UTC),
            datetime(2026, 11, 18, 0, 0, tzinfo=UTC),
            "FINAL",
            True,
            "smbs:2026-11-18:usd:final",
            fx["source_uri"],
            semantic_sha256_hash_ref({"source": "smbs", "date": str(observed)}),
            "KR_BUSINESS_DAY_V1",
            "Asia/Seoul",
            {"acquisition_mode": "APPROVED_ACCEPTANCE_IMPORT"},
        )
    )


def _seed_approval_policies(
    factory: Any,
    baseline: Mapping[str, Any],
    *,
    now: datetime,
    include_project_outcomes: bool = True,
    business_approval_position_types: Sequence[str] = (
        M1_BUSINESS_APPROVAL_POSITION_TYPE,
    ),
) -> None:
    tenant_id = baseline["tenant"]["tenant_id"]
    primary_project_id = (
        baseline["projects"][0]["project_id"] if include_project_outcomes else None
    )
    repository = SqlAlchemyEosApprovalPolicyRepository(factory)
    for key, transaction_type, position_types in (
        (
            "business",
            "DOCUMENT_SIGNOFF",
            tuple(business_approval_position_types),
        ),
        (
            "accounting",
            "ACCOUNTING_POSTING",
            (M1_ACCOUNTING_APPROVAL_POSITION_TYPE,),
        ),
    ):
        if transaction_type == "ACCOUNTING_POSTING" and not include_project_outcomes:
            continue
        project_id = (
            None if transaction_type == "DOCUMENT_SIGNOFF" else primary_project_id
        )
        repository.create_policy(
            ApprovalPolicyInput(
                tenant_id,
                _id(f"{key}-policy"),
                f"mybee.m1.acceptance.{key}",
                f"M1 acceptance {key} approval",
                "BUSINESS_FORMAL",
                now,
                tuple(
                    ApprovalPolicyStageInput(position_type)
                    for position_type in position_types
                ),
                transaction_type=transaction_type,
                project_id=project_id,
            )
        )


def _seed_work_codes(
    factory: Any, baseline: Mapping[str, Any], *, effective_on: date
) -> None:
    from nex_eos.project_work_codes import (
        D12_CATALOG_DIGEST,
        D12_CATALOG_ID,
        D12_CATALOG_VERSION,
        MANDATORY_D12_WORK_CODE_IDS,
    )

    tenant_id = baseline["tenant"]["tenant_id"]
    requester = baseline["principals"]["requester"]["subject_id"]
    repository = SqlAlchemyEosProjectWorkCodeRepository(factory)
    for index, project in enumerate(baseline["projects"]):
        agent_id = _project_agent_id(tenant_id, project["project_id"])
        repository.approve(
            ProjectWorkCodeSetApproval(
                tenant_id,
                project["project_id"],
                _id(f"work-set-{'a' if index == 0 else 'b'}"),
                1,
                D12_CATALOG_ID,
                D12_CATALOG_VERSION,
                D12_CATALOG_DIGEST,
                "mybee.d12.required-five",
                "1.0.0",
                MANDATORY_D12_WORK_CODE_IDS,
                HASH_A,
                requester,
                requester,
                agent_id,
                semantic_sha256_hash_ref(
                    {"tenant_id": tenant_id, "agent_id": agent_id}
                ),
                effective_on,
            )
        )


def _seed_allocation_plan(
    factory: Any, baseline: Mapping[str, Any], *, now: datetime
) -> None:
    tenant_id = baseline["tenant"]["tenant_id"]
    company_id = baseline["company"]["company_id"]
    projects = baseline["projects"]
    allocation = baseline["allocation"]
    proof_id = _id("allocation-proof")
    payload = {
        "schema_version": "eos_cost_allocation_plan_release.v1",
        "approval_proof_id": proof_id,
        "plan": {
            "plan_id": _id("allocation-plan"),
            "plan_revision": 1,
            "source_kind": allocation["source_kind"],
            "scope_type": "PROJECT_SET",
            "basis_kind": allocation["basis_kind"],
            "rule_release_hash": HASH_A,
            "basis_source_ref": allocation["basis_source_ref"],
            "basis_source_hash": HASH_B,
            "effective_start": "2026-11-01",
            "effective_end": "2026-11-30",
            "lines": [
                {
                    "line_no": index + 1,
                    "project_id": project["project_id"],
                    "project_code": project["project_code"],
                    "work_code": None,
                    "basis_units": "1.00000000",
                    "allocation_ratio": project["allocation_ratio"],
                    "eligibility_hash": semantic_sha256_hash_ref(
                        {"project_code": project["project_code"]}
                    ),
                    "confidentiality_class": "INTERNAL",
                }
                for index, project in enumerate(projects)
            ],
        },
    }
    _, candidate = allocation_plans._admit_release(
        tenant_id=tenant_id, company_id=company_id, payload=payload
    )
    instance_id = _id("allocation-instance")
    operation_id = _id("allocation-operation")
    decision_id = _id("allocation-decision")
    stage_id = _id("allocation-stage")
    protected_ref = (
        f"eos.cost-allocation-plan:{candidate['plan_id']}:"
        f"revision:{candidate['plan_revision']}"
    )
    with factory.begin() as session:
        session.execute(
            EOS_BUSINESS_OPERATION_TABLE.insert().values(
                tenant_id=tenant_id,
                business_operation_id=operation_id,
                idempotency_key="m1-acceptance-allocation-operation",
                operation="FINANCE.COST_ALLOCATION_PLAN.RELEASE",
                payload_hash=candidate["plan_hash"],
                commit_state="COMMITTED",
                result_json={
                    "plan_id": candidate["plan_id"],
                    "plan_revision": candidate["plan_revision"],
                },
                created_at=now,
                committed_at=now,
            )
        )
        session.execute(
            EOS_APPROVAL_INSTANCE_TABLE.insert().values(
                tenant_id=tenant_id,
                approval_instance_id=instance_id,
                idempotency_key="m1-acceptance-allocation-plan",
                approval_policy_id=_id("business-policy"),
                policy_version=1,
                policy_hash=HASH_E,
                approval_domain="BUSINESS_FORMAL",
                business_operation_id=operation_id,
                operation="FINANCE.COST_ALLOCATION_PLAN.RELEASE",
                protected_operation_ref=protected_ref,
                payload_hash=candidate["plan_hash"],
                write_intent_hash=HASH_A,
                requester_ref_type="oa.user",
                requester_id=baseline["principals"]["requester"]["subject_id"],
                org_unit_id=_approval_org_unit_id("accounting"),
                project_id=projects[0]["project_id"],
                state="APPROVED",
                active_stage_order=None,
                stage_count=1,
                version=2,
                expires_at=None,
                correlation_id="m1-acceptance-allocation",
                causation_id="m1-acceptance-authority",
                binding_hash=semantic_sha256_hash_ref({"instance": instance_id}),
                created_at=now,
                updated_at=now,
            )
        )
        session.execute(
            EOS_APPROVAL_STAGE_TABLE.insert().values(
                tenant_id=tenant_id,
                approval_stage_id=stage_id,
                approval_instance_id=instance_id,
                stage_order=1,
                policy_stage_order=1,
                position_type=M1_ACCOUNTING_APPROVAL_POSITION_TYPE,
                quorum_count=1,
                separation_policy="REQUESTER_EXCLUDED",
                state="APPROVED",
                version=2,
                activated_at=now,
                decided_at=now,
                created_at=now,
                updated_at=now,
            )
        )
        session.execute(
            EOS_APPROVAL_DECISION_TABLE.insert().values(
                tenant_id=tenant_id,
                approval_decision_id=_id("allocation-decision-row"),
                approval_instance_id=instance_id,
                approval_stage_id=stage_id,
                wc_approval_work_item_id=_id("allocation-work-item"),
                wc_decision_id=decision_id,
                decision="APPROVE",
                decision_version=1,
                decided_by_ref_type="oa.user",
                decided_by_id=baseline["principals"]["accounting_approver"][
                    "subject_id"
                ],
                decision_comment="M1 acceptance allocation authority",
                authorized_by_oa=True,
                oa_decision_ref=f"oa.decision:{decision_id}",
                authorization_revision_hash=HASH_D,
                authorization_checked_at=now,
                decided_at=now,
                decision_hash=semantic_sha256_hash_ref({"decision": decision_id}),
                recorded_at=now,
            )
        )
        session.execute(
            EOS_APPROVAL_PROOF_TABLE.insert().values(
                tenant_id=tenant_id,
                approval_proof_id=proof_id,
                approval_instance_id=instance_id,
                business_operation_id=operation_id,
                final_approval_stage_id=stage_id,
                final_wc_decision_id=decision_id,
                approval_domain="BUSINESS_FORMAL",
                protected_operation_ref=protected_ref,
                payload_hash=candidate["plan_hash"],
                write_intent_hash=HASH_A,
                policy_hash=HASH_E,
                instance_binding_hash=semantic_sha256_hash_ref(
                    {"binding": instance_id}
                ),
                decision_chain_hash=semantic_sha256_hash_ref(
                    {"chain": decision_id}
                ),
                final_decision_hash=semantic_sha256_hash_ref(
                    {"final": decision_id}
                ),
                proof_version=1,
                proof_hash=semantic_sha256_hash_ref({"proof": proof_id}),
                issued_at=now,
            )
        )
    SqlAlchemyEosAllocationPlanRepository(factory, clock=lambda: now).release(
        candidate, approval_proof_id=proof_id
    )


def _id(name: str) -> str:
    return str(
        uuid5(
            NAMESPACE_URL,
            f"https://nex-platform.local/acceptance/m1/{name}",
        )
    )


def _approval_org_unit_id(authority_kind: str) -> str:
    try:
        key = M1_APPROVAL_ORG_UNIT_KEYS[authority_kind]
    except KeyError as exc:
        raise M1ProductAcceptanceSupportError(
            "M1 approval authority kind is not registered"
        ) from exc
    return _id(key)


def _project_agent_id(tenant_id: str, project_id: str) -> str:
    return str(
        uuid5(
            NAMESPACE_URL,
            "https://nex-platform.local/ae/project-agent/"
            f"{tenant_id}/{project_id}",
        )
    )


__all__ = [
    "DEFAULT_BASELINE_PATH",
    "M1ProductAcceptanceSupportError",
    "baseline_digest",
    "build_transaction_prompt",
    "load_acceptance_baseline",
    "seed_acceptance_authority",
    "wait_for_installed_authority",
]
