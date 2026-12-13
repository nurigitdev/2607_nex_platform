from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from types import SimpleNamespace

import pytest
from nex_ae_api import project_application_intent_activation as activation
from nex_ae_api.product_capability_retirements import (
    ProductCapabilityRetirementProjection,
)
from nex_ae_api.product_domain_intent_activators import (
    build_active_product_domain_intent_activator_registry,
)
from nex_ae_api.project_application_facade import ProjectApplicationFacadeError
from nex_ae_api.project_application_intent_activation import (
    PROJECT_APPLICATION_DRAFT_BINDING_FIELD,
    PROJECT_APPLICATION_DRAFT_OPERATION,
    ProjectApplicationIntentActivationError,
    ProjectApplicationIntentActivator,
)
from nex_ae_api.work_intent import validate_work_intent
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

TENANT = "VO00"
SUBJECT = "employee-41063541"
MANAGER = "employee-41063543"
MEMBER = "employee-41063158"
WORK_INTENT = "8b600000-0000-4000-8000-000000000001"
EXECUTION = "8b600000-0000-4000-8000-000000000002"
NOW = "2026-12-13T01:00:00+00:00"


@dataclass
class DirectoryClient:
    items: list[dict] = field(
        default_factory=lambda: [
            {
                "subject_id": MANAGER,
                "account_id": "41063543",
                "display_name": "손태영",
            },
            {
                "subject_id": MEMBER,
                "account_id": "41063158",
                "display_name": "이호영",
            },
        ]
    )
    error: ProjectApplicationFacadeError | None = None
    calls: list[dict] = field(default_factory=list)

    def request(self, **kwargs):
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return {
            "schema_version": "oa_project_application_directory.v1",
            "items": deepcopy(self.items),
        }, 200


@dataclass
class EosClient:
    error: ProjectApplicationFacadeError | None = None
    fail_after_first_commit: bool = False
    calls: list[dict] = field(default_factory=list)
    stored: dict[str, dict] = field(default_factory=dict)

    def request(self, method, path, **kwargs):
        self.calls.append({"method": method, "path": path, **kwargs})
        if self.error is not None:
            raise self.error
        command = deepcopy(kwargs["payload"])
        application_id = command["application_id"]
        if application_id not in self.stored:
            budget = deepcopy(command["budget_intent"])
            budget["intent_hash"] = semantic_sha256_hash_ref(budget)
            self.stored[application_id] = {
                "schema_version": "eos_project_application.v3",
                "tenant_id": kwargs["tenant_id"],
                "application_id": application_id,
                "project_request_code": "VO00R270001",
                "applicant_subject_id": kwargs["subject_id"],
                "project_owner_subject_id": kwargs["subject_id"],
                "state": "DRAFT",
                "current_revision": 1,
                "version": 1,
                "payload": {**command, "budget_intent": budget},
            }
            if self.fail_after_first_commit:
                self.fail_after_first_commit = False
                raise ProjectApplicationFacadeError(
                    503,
                    "ae.project_application_ack_lost",
                    "private response detail",
                    True,
                )
        return deepcopy(self.stored[application_id]), 201


def _candidate(*values: tuple[str, object]) -> dict:
    return {
        "schema_version": "p65.intent_candidate.v1",
        "intent_label": PROJECT_APPLICATION_DRAFT_OPERATION,
        "suggested_execution_mode": "GENERAL_ANSWER",
        "entity_selectors": [],
        "parameter_candidates": [
            {"name": name, "value": value, "confidence": 0.98} for name, value in values
        ],
        "clarification": {"required": False, "reasons": [], "questions": []},
        "confidence": 0.98,
    }


def _rough_candidate() -> dict:
    return _candidate(
        ("purpose_type", "D"),
        ("name", "AI 상담 자동화"),
        ("project_manager_account", "41063543"),
        ("start_date", "2027-01-01"),
        ("end_date", "2027-12-31"),
        ("currency", "KRW"),
        ("overview", "상담 업무를 자동화한다."),
        ("budget_mode", "ROUGH"),
        ("budget_fiscal_year", 2027),
        ("budget_effective_from", "2027-01-01"),
        ("budget_effective_until", "2027-12-31"),
        ("budget_rationale", "초기 사업성 검토 예산"),
        ("budget_total_amount", "120000000.0000"),
        ("member_account_1", "이호영"),
        ("member_role_1", "MEMBER"),
    )


def _detailed_candidate() -> dict:
    return _candidate(
        ("purpose_type", "O"),
        ("name", "공통 운영 자동화"),
        ("project_manager_account", "손태영"),
        ("start_date", "2027-02-01"),
        ("end_date", "2027-10-31"),
        ("currency", "USD"),
        ("budget_mode", "ACCOUNT_DETAILED"),
        ("budget_fiscal_year", "2027"),
        ("budget_effective_from", "2027-02-01"),
        ("budget_effective_until", "2027-10-31"),
        ("budget_rationale", "계정과목별 실행 계획"),
        ("budget_account_code_1", "8110"),
        ("budget_amount_1", "1250.5000"),
        ("budget_line_rationale_1", "외부 인건비"),
        ("budget_account_code_2", "8210"),
        ("budget_amount_2", "750.0000"),
        ("budget_line_rationale_2", "클라우드 사용료"),
    )


def _work_intent() -> dict:
    value = {
        "schema_version": "1.1",
        "work_intent_id": WORK_INTENT,
        "intent_revision": 1,
        "supersedes_work_intent_id": None,
        "execution_id": EXECUTION,
        "source": {
            "source_type": "PROMPT",
            "source_ref": "AE:INTERACTION:project-application-1",
            "actor_ref": f"OA:SUBJECT:{SUBJECT}",
            "received_at": NOW,
        },
        "execution_mode": "INTERACTIVE",
        "compatibility_execution_mode": "GENERAL_ANSWER",
        "project_ref": None,
        "intent_label": PROJECT_APPLICATION_DRAFT_OPERATION,
        "goal": "Answer the admitted user request.",
        "work_class": "QUERY",
        "required_capability_hints": ["AE.CHAT.COMPATIBILITY"],
        "entity_selectors": [],
        "parameter_candidates": [],
        "constraints": [],
        "completion_criteria": [
            {
                "criterion_id": "C1",
                "description": "A direct response is returned.",
                "required": True,
                "result_contract_ref": "contract://nex/ae/general-answer/v1",
            }
        ],
        "clarification": {"status": "NOT_REQUIRED", "reasons": [], "questions": []},
        "confidence": {
            "overall": 0.98,
            "intent": 0.98,
            "entities": None,
            "parameters": None,
        },
        "provenance": {},
    }
    value["intent_hash"] = semantic_sha256_hash_ref(value)
    return validate_work_intent(value)


@pytest.mark.parametrize(
    ("candidate", "expected_mode", "expected_total", "expected_lines"),
    [
        (_rough_candidate(), "ROUGH", "120000000.0000", 0),
        (_detailed_candidate(), "ACCOUNT_DETAILED", None, 2),
    ],
)
def test_generic_project_application_draft_converges_on_eos_contract_without_submit(
    candidate, expected_mode, expected_total, expected_lines
):
    eos = EosClient()
    activator = ProjectApplicationIntentActivator(eos, DirectoryClient())

    result = activator.activate(
        candidate=candidate,
        work_intent=_work_intent(),
        tenant_id=TENANT,
        principal_id=SUBJECT,
        resolved_at=NOW,
    )

    call = eos.calls[0]
    assert call["method"] == "POST"
    assert call["path"] == "/internal/v2/project-applications"
    assert ":submit" not in call["path"]
    command = call["payload"]
    assert command["project_manager_subject_id"] == MANAGER
    assert command["budget_intent"]["mode"] == expected_mode
    assert len(command["budget_intent"]["account_lines"]) == expected_lines
    if expected_total is not None:
        assert command["budget_intent"]["rough"]["total_amount"] == expected_total
    binding = result.work_intent[PROJECT_APPLICATION_DRAFT_BINDING_FIELD]
    assert binding["application_state"] == "DRAFT"
    assert binding["automatic_submission"] is False
    assert binding["review_route"] == "/projects/applications"
    assert result.work_intent["constraints"][1]["constraint_type"] == (
        "NO_BUDGET_AUTHORITY_FROM_AI"
    )


def test_replay_after_response_loss_reuses_deterministic_application_identity():
    eos = EosClient(fail_after_first_commit=True)
    activator = ProjectApplicationIntentActivator(eos, DirectoryClient())

    with pytest.raises(ProjectApplicationIntentActivationError) as lost:
        activator.activate(
            candidate=_rough_candidate(),
            work_intent=_work_intent(),
            tenant_id=TENANT,
            principal_id=SUBJECT,
            resolved_at=NOW,
        )
    assert lost.value.retryable is True
    assert "private" not in lost.value.detail

    replay = activator.activate(
        candidate=_rough_candidate(),
        work_intent=_work_intent(),
        tenant_id=TENANT,
        principal_id=SUBJECT,
        resolved_at=NOW,
    )
    assert len(eos.stored) == 1
    assert eos.calls[0]["payload"] == eos.calls[1]["payload"]
    assert (
        replay.work_intent[PROJECT_APPLICATION_DRAFT_BINDING_FIELD][
            "application_revision"
        ]
        == 1
    )


def test_context_is_owner_scoped_and_contains_only_hash_bound_draft_reference():
    result = ProjectApplicationIntentActivator(EosClient(), DirectoryClient()).activate(
        candidate=_rough_candidate(),
        work_intent=_work_intent(),
        tenant_id=TENANT,
        principal_id=SUBJECT,
        resolved_at=NOW,
    )
    context = result.context_resolver.resolve(
        SimpleNamespace(
            tenant_id=TENANT,
            principal_id=SUBJECT,
            agent_type="IA",
            source_type="IA_PROMPT",
        )
    )
    assert context.authority_ref is None
    assert context.project_ref is None
    assert context.context_manifest[0]["kind"] == "PROJECT_APPLICATION_DRAFT"
    with pytest.raises(ProjectApplicationIntentActivationError) as denied:
        result.context_resolver.resolve(
            SimpleNamespace(
                tenant_id="OTHER",
                principal_id=SUBJECT,
                agent_type="IA",
                source_type="IA_PROMPT",
            )
        )
    assert denied.value.error_code == "PROJECT_APPLICATION_CONTEXT_SCOPE_MISMATCH"


@pytest.mark.parametrize(
    "candidate",
    [
        _candidate(("name", "missing authority-derived fields")),
        _candidate(
            *(
                (item["name"], item["value"])
                for item in _rough_candidate()["parameter_candidates"]
            ),
            ("budget_total_amount", "1.00001"),
        ),
        _candidate(
            ("purpose_type", "D"),
            ("name", "bad period"),
            ("project_manager_account", "41063543"),
            ("start_date", "2027-12-31"),
            ("end_date", "2027-01-01"),
            ("currency", "KRW"),
            ("budget_mode", "ROUGH"),
            ("budget_fiscal_year", 2027),
            ("budget_effective_from", "2027-01-01"),
            ("budget_rationale", "bad"),
            ("budget_total_amount", "1"),
        ),
        _candidate(
            *(
                (item["name"], item["value"])
                for item in _detailed_candidate()["parameter_candidates"]
                if not item["name"].endswith("_1")
            ),
        ),
    ],
)
def test_missing_ambiguous_or_malformed_candidate_fails_closed_for_clarification(
    candidate,
):
    with pytest.raises(ProjectApplicationIntentActivationError) as raised:
        ProjectApplicationIntentActivator(EosClient(), DirectoryClient()).activate(
            candidate=candidate,
            work_intent=_work_intent(),
            tenant_id=TENANT,
            principal_id=SUBJECT,
            resolved_at=NOW,
        )
    assert raised.value.error_code in {
        "PROJECT_APPLICATION_CLARIFICATION_REQUIRED",
        "PROJECT_APPLICATION_INTENT_INVALID",
    }


def test_ambiguous_directory_and_tampered_eos_response_are_rejected():
    directory = DirectoryClient(
        items=[
            {"subject_id": MANAGER, "account_id": "41063543", "display_name": "동명이"},
            {"subject_id": MEMBER, "account_id": "41063158", "display_name": "동명이"},
        ]
    )
    candidate = deepcopy(_rough_candidate())
    next(
        item
        for item in candidate["parameter_candidates"]
        if item["name"] == "project_manager_account"
    )["value"] = "동명이"
    with pytest.raises(ProjectApplicationIntentActivationError) as ambiguous:
        ProjectApplicationIntentActivator(EosClient(), directory).activate(
            candidate=candidate,
            work_intent=_work_intent(),
            tenant_id=TENANT,
            principal_id=SUBJECT,
            resolved_at=NOW,
        )
    assert ambiguous.value.user_safe is True

    class TamperedEos(EosClient):
        def request(self, method, path, **kwargs):
            response, status = super().request(method, path, **kwargs)
            response["tenant_id"] = "OTHER"
            return response, status

    with pytest.raises(ProjectApplicationIntentActivationError) as tampered:
        ProjectApplicationIntentActivator(TamperedEos(), DirectoryClient()).activate(
            candidate=_rough_candidate(),
            work_intent=_work_intent(),
            tenant_id=TENANT,
            principal_id=SUBJECT,
            resolved_at=NOW,
        )
    assert tampered.value.user_safe is False


def test_installed_registry_exposes_generic_activation_and_requires_complete_injection():
    eos = EosClient()
    directory = DirectoryClient()
    kwargs = {
        "product_capability_registry": SimpleNamespace(
            resolve=lambda *_args, **_kwargs: None
        ),
        "retirement_projection": ProductCapabilityRetirementProjection(),
        "session_factory": object(),
    }
    registry = build_active_product_domain_intent_activator_registry(
        {},
        **kwargs,
        project_application_client=eos,
        project_application_directory_client=directory,
    )
    registered = registry.resolve(PROJECT_APPLICATION_DRAFT_OPERATION, required=True)
    assert registered is not None
    assert registered.activator.eos_client is eos
    assert registered.activator.directory_client is directory
    assert "VO00" not in registered.source_identity

    with pytest.raises(ValueError, match="requires both EOS and OA"):
        build_active_product_domain_intent_activator_registry(
            {}, **kwargs, project_application_client=eos
        )


def test_transport_and_directory_contract_failures_preserve_typed_boundary():
    unavailable = ProjectApplicationFacadeError(
        503, "ae.project_application_unavailable", "private service detail", True
    )
    with pytest.raises(ProjectApplicationIntentActivationError) as raised:
        ProjectApplicationIntentActivator(
            EosClient(), DirectoryClient(error=unavailable)
        ).activate(
            candidate=_rough_candidate(),
            work_intent=_work_intent(),
            tenant_id=TENANT,
            principal_id=SUBJECT,
            resolved_at=NOW,
        )
    assert raised.value.retryable is True
    assert "private" not in raised.value.detail

    bad_directory = DirectoryClient(items=[])
    bad_directory.request = lambda **_kwargs: (
        {"schema_version": "wrong", "items": []},
        200,
    )
    with pytest.raises(ProjectApplicationIntentActivationError) as invalid:
        ProjectApplicationIntentActivator(EosClient(), bad_directory).activate(
            candidate=_rough_candidate(),
            work_intent=_work_intent(),
            tenant_id=TENANT,
            principal_id=SUBJECT,
            resolved_at=NOW,
        )
    assert invalid.value.error_code == "PROJECT_APPLICATION_INTENT_INVALID"


@pytest.mark.parametrize(
    ("value", "allow_zero"),
    [
        ("0", False),
        ("-1", True),
        ("1.00001", True),
        ("not-money", True),
        ("NaN", True),
        ("10000000000000000", True),
    ],
)
def test_money_contract_rejects_noncanonical_values(value, allow_zero):
    with pytest.raises(ProjectApplicationIntentActivationError):
        activation._money("amount", value, allow_zero=allow_zero)


def _parameters(candidate: dict) -> dict:
    return {item["name"]: item["value"] for item in candidate["parameter_candidates"]}


@pytest.mark.parametrize(
    "parameter_candidates",
    [
        None,
        ["bad"],
        [{"name": "unknown", "value": "x"}],
        [{"name": "name", "value": {"nested": True}}],
        [{"name": "name", "value": "a"}, {"name": "name", "value": "b"}],
    ],
)
def test_candidate_envelope_rejects_missing_malformed_or_duplicate_values(
    parameter_candidates,
):
    with pytest.raises(ProjectApplicationIntentActivationError):
        activation._candidate_parameters({"parameter_candidates": parameter_candidates})


@pytest.mark.parametrize(
    "patch",
    [
        {"budget_effective_from": "2028-01-01"},
        {"budget_effective_until": "2028-01-01"},
        {"budget_effective_from": "2027-09-01", "budget_effective_until": "2027-08-31"},
        {"budget_effective_from": "2026-12-31"},
        {"budget_effective_until": None},
    ],
)
def test_budget_period_is_bounded_by_fiscal_year_and_project_period(patch):
    values = _parameters(_rough_candidate())
    values.update(patch)
    with pytest.raises(ProjectApplicationIntentActivationError) as raised:
        activation._budget_intent(
            values,
            project_currency="KRW",
            project_start=activation.date(2027, 1, 1),
            project_end=activation.date(2027, 12, 31),
        )
    assert raised.value.user_safe is True


@pytest.mark.parametrize(
    "patch",
    [
        {"budget_total_amount": None},
        {"budget_account_code_1": "8110"},
    ],
)
def test_rough_budget_rejects_missing_total_or_account_detail(patch):
    values = _parameters(_rough_candidate())
    if patch.get("budget_total_amount", object()) is None:
        values.pop("budget_total_amount")
    else:
        values.update(patch)
    with pytest.raises(ProjectApplicationIntentActivationError):
        activation._budget_intent(
            values,
            project_currency="KRW",
            project_start=activation.date(2027, 1, 1),
            project_end=activation.date(2027, 12, 31),
        )


@pytest.mark.parametrize(
    "mutate",
    [
        lambda values: values.update(budget_total_amount="1.0000"),
        lambda values: values.pop("budget_amount_2"),
        lambda values: values.update(
            budget_partition_intent_1="MOTHER_DIRECT",
            budget_partition_intent_2="UNALLOCATED_POOL",
            budget_partition_intent_3="MOTHER_DIRECT",
        ),
        lambda values: values.update(budget_account_code_1="bad account"),
    ],
)
def test_detailed_budget_rejects_mixed_incomplete_or_invalid_lines(mutate):
    values = _parameters(_detailed_candidate())
    mutate(values)
    with pytest.raises(ProjectApplicationIntentActivationError):
        activation._budget_intent(
            values,
            project_currency="USD",
            project_start=activation.date(2027, 2, 1),
            project_end=activation.date(2027, 10, 31),
        )


def test_detailed_budget_accepts_explicit_partition_candidate_without_authorizing_it():
    values = _parameters(_detailed_candidate())
    values["budget_partition_intent_1"] = "UNALLOCATED_POOL"
    admitted = activation._budget_intent(
        values,
        project_currency="USD",
        project_start=activation.date(2027, 2, 1),
        project_end=activation.date(2027, 10, 31),
    )
    assert admitted["account_lines"][0]["partition_intent"] == "UNALLOCATED_POOL"
    assert admitted["account_lines"][1]["partition_intent"] is None


def test_member_contract_defaults_role_and_rejects_orphan_or_duplicate_entries():
    directory = DirectoryClient().items
    defaulted = activation._members(
        {"member_account_1": "41063158"}, directory=directory
    )
    assert defaulted == [{"subject_id": MEMBER, "member_role": "MEMBER"}]

    with pytest.raises(ProjectApplicationIntentActivationError):
        activation._members({"member_role_1": "VIEWER"}, directory=directory)
    with pytest.raises(ProjectApplicationIntentActivationError):
        activation._members(
            {
                "member_account_1": "41063158",
                "member_account_2": "이호영",
            },
            directory=directory,
        )
    with pytest.raises(ProjectApplicationIntentActivationError):
        activation._resolve_subject(directory, "", field_name="member")


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("tenant_id", "OTHER"),
        ("state", "SUBMITTED"),
        ("applicant_subject_id", "other"),
        ("project_owner_subject_id", "other"),
        ("application_id", "other"),
        ("project_request_code", "invalid"),
        ("payload", None),
        ("current_revision", "1"),
        ("version", "1"),
    ],
)
def test_eos_draft_receipt_identity_and_revision_tamper_fail_closed(field, value):
    eos = EosClient()
    command = activation._draft_command(
        _parameters(_rough_candidate()),
        tenant_id=TENANT,
        work_intent_id=WORK_INTENT,
        manager_id=MANAGER,
        members=[],
    )
    response, _status = eos.request(
        "POST",
        "/internal/v2/project-applications",
        tenant_id=TENANT,
        subject_id=SUBJECT,
        payload=command,
    )
    response[field] = value
    with pytest.raises(ProjectApplicationIntentActivationError):
        activation._draft_binding(
            response, command=command, tenant_id=TENANT, principal_id=SUBJECT
        )


def test_eos_budget_receipt_mode_and_hash_tamper_fail_closed():
    eos = EosClient()
    command = activation._draft_command(
        _parameters(_rough_candidate()),
        tenant_id=TENANT,
        work_intent_id=WORK_INTENT,
        manager_id=MANAGER,
        members=[],
    )
    response, _status = eos.request(
        "POST",
        "/internal/v2/project-applications",
        tenant_id=TENANT,
        subject_id=SUBJECT,
        payload=command,
    )
    response["payload"]["budget_intent"]["mode"] = "ACCOUNT_DETAILED"
    with pytest.raises(ProjectApplicationIntentActivationError):
        activation._draft_binding(
            response, command=command, tenant_id=TENANT, principal_id=SUBJECT
        )

    response["payload"]["budget_intent"]["mode"] = "ROUGH"
    response["payload"]["budget_intent"]["intent_hash"] = "invalid"
    with pytest.raises(ProjectApplicationIntentActivationError):
        activation._draft_binding(
            response, command=command, tenant_id=TENANT, principal_id=SUBJECT
        )


@pytest.mark.parametrize(
    ("helper", "args"),
    [
        (activation._transport_ids, ("not-a-uuid",)),
        (activation._integer, ("year", True)),
        (activation._integer, ("year", "not-int")),
        (activation._integer, ("year", 1999)),
        (activation._date, ("date", "13/12/2026")),
        (activation._choice, ("currency", "GBP", activation._CURRENCIES)),
        (activation._text, ("name", "")),
    ],
)
def test_scalar_contract_helpers_fail_closed(helper, args):
    kwargs = {"maximum": 10} if helper is activation._text else {}
    with pytest.raises(ProjectApplicationIntentActivationError):
        helper(*args, **kwargs)


def test_optional_scalar_helpers_and_transport_classification():
    assert activation._optional_date("end", None) is None
    assert (
        activation._optional_choice("policy", "", activation._POSTING_POLICIES) is None
    )
    assert activation._optional_text("overview", None, maximum=10) == ""
    assert str(activation._invalid("invalid")) == "invalid"
    clarification = activation._transport_error(
        ProjectApplicationFacadeError(422, "invalid", "private")
    )
    assert clarification.user_safe is True


def test_optional_posting_policy_and_http_builder_use_installed_clients(monkeypatch):
    values = _parameters(_rough_candidate())
    values["requested_posting_policy"] = "child_only"
    admitted = activation._budget_intent(
        values,
        project_currency="KRW",
        project_start=activation.date(2027, 1, 1),
        project_end=activation.date(2027, 12, 31),
    )
    assert admitted["requested_posting_policy"] == "CHILD_ONLY"

    eos = EosClient()
    directory = DirectoryClient()
    monkeypatch.setattr(
        activation, "build_default_eos_project_application_client", lambda _env: eos
    )
    monkeypatch.setattr(
        activation,
        "build_default_oa_project_application_directory_client",
        lambda _env: directory,
    )
    built = activation.build_http_project_application_intent_activator({})
    assert built.eos_client is eos
    assert built.directory_client is directory


def test_invalid_work_intent_capability_and_directory_shapes_fail_closed():
    wrong = deepcopy(_work_intent())
    wrong["intent_label"] = "OTHER.OPERATION"
    wrong["intent_hash"] = semantic_sha256_hash_ref(
        {key: value for key, value in wrong.items() if key != "intent_hash"}
    )
    with pytest.raises(ProjectApplicationIntentActivationError):
        ProjectApplicationIntentActivator(EosClient(), DirectoryClient()).activate(
            candidate=_rough_candidate(),
            work_intent=wrong,
            tenant_id=TENANT,
            principal_id=SUBJECT,
            resolved_at=NOW,
        )

    for items in (
        "bad",
        [None],
        [{"subject_id": "", "account_id": "a", "display_name": "b"}],
    ):
        directory = DirectoryClient()
        directory.request = lambda items=items, **_kwargs: (
            {
                "schema_version": "oa_project_application_directory.v1",
                "items": items,
            },
            200,
        )
        with pytest.raises(ProjectApplicationIntentActivationError):
            ProjectApplicationIntentActivator(EosClient(), directory).activate(
                candidate=_rough_candidate(),
                work_intent=_work_intent(),
                tenant_id=TENANT,
                principal_id=SUBJECT,
                resolved_at=NOW,
            )
