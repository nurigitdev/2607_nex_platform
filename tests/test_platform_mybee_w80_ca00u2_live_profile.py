from __future__ import annotations

import copy
import json
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services/_shared"))
sys.path.insert(0, str(ROOT / "scripts/deployment"))

from mybee_product_live_journey import (
    CA00U_PROFILE_SCHEMA_VERSION,
    INITIAL_PASSWORD_FILE_ENV,
    PROFILE_FILE_ENV,
    PROFILE_SCHEMA_VERSION,
    ProductLiveJourneyError,
    admit_live_profile,
    validate_profile_contract,
)

V1_SCHEMA = ROOT / "contracts/schemas/common/mybee_product_live_profile.v1.schema.json"
V1_EXAMPLE = ROOT / "contracts/examples/common/mybee_product_live_profile.synthetic.json"
V1_NEGATIVE = ROOT / (
    "contracts/tests/negative/common/mybee_product_live_profile.secret_leak.json"
)
V2_SCHEMA = ROOT / "contracts/schemas/common/mybee_product_live_profile.v2.schema.json"
V2_EXAMPLE = ROOT / (
    "contracts/examples/common/mybee_product_live_profile.v2.synthetic.json"
)
V2_NEGATIVE = ROOT / (
    "contracts/tests/negative/common/mybee_product_live_profile.v2.secret_leak.json"
)


def _profile() -> dict:
    return json.loads(V2_EXAMPLE.read_text(encoding="utf-8"))


def _protected_inputs(tmp_path: Path, profile: dict) -> dict[str, str]:
    profile_path = tmp_path / "profile.json"
    profile_path.write_text(json.dumps(profile), encoding="utf-8")
    profile_path.chmod(0o600)
    password_path = tmp_path / "password"
    password_path.write_text("synthetic-password!\n", encoding="utf-8")
    password_path.chmod(0o600)
    return {
        PROFILE_FILE_ENV: str(profile_path),
        INITIAL_PASSWORD_FILE_ENV: str(password_path),
    }


def _admit(tmp_path: Path, profile: dict):
    return admit_live_profile(
        _protected_inputs(tmp_path, profile),
        schema_path=V2_SCHEMA,
        expected_tenant_id="TST0",
        required_schema_version=CA00U_PROFILE_SCHEMA_VERSION,
    )


def test_v2_contract_and_redacted_receipt_are_admitted(tmp_path: Path) -> None:
    contract = validate_profile_contract(
        schema_path=V2_SCHEMA,
        example_path=V2_EXAMPLE,
        negative_path=V2_NEGATIVE,
    )
    admitted = _admit(tmp_path, _profile())
    receipt = admitted.receipt()

    assert contract["schema_version"] == CA00U_PROFILE_SCHEMA_VERSION
    assert contract["negative_example_rejected"] is True
    assert receipt["schema_version"] == "mybee_product_live_profile_admission.v2"
    assert receipt["profile_schema_version"] == CA00U_PROFILE_SCHEMA_VERSION
    assert receipt["secret_included"] is False
    assert receipt["contact_values_included"] is False
    serialized = json.dumps(receipt)
    assert "synthetic-password" not in serialized
    assert "requester@example.invalid" not in serialized
    assert "Ordinary Requester" not in serialized


def test_v1_contract_and_receipt_remain_exactly_compatible(tmp_path: Path) -> None:
    profile = json.loads(V1_EXAMPLE.read_text(encoding="utf-8"))
    admitted = admit_live_profile(
        _protected_inputs(tmp_path, profile),
        schema_path=V1_SCHEMA,
        required_schema_version=PROFILE_SCHEMA_VERSION,
    )

    assert admitted.receipt()["schema_version"] == (
        "mybee_product_live_profile_admission.v1"
    )
    assert "profile_schema_version" not in admitted.receipt()
    with pytest.raises(ProductLiveJourneyError) as caught:
        admit_live_profile(
            _protected_inputs(tmp_path, profile),
            schema_path=V1_SCHEMA,
            required_schema_version=CA00U_PROFILE_SCHEMA_VERSION,
        )
    assert caught.value.error_code == "mybee_live_profile.schema_version_mismatch"


def test_v2_rough_budget_variant_is_admitted(tmp_path: Path) -> None:
    profile = _profile()
    budget = profile["scenarios"]["project"]["budget_intent"]
    budget["mode"] = "ROUGH"
    budget["account_lines"] = []

    admitted = _admit(tmp_path, profile)

    assert admitted.profile["scenarios"]["project"]["budget_intent"]["mode"] == (
        "ROUGH"
    )


def test_admission_rejects_unsupported_version_and_schema_drift(tmp_path: Path) -> None:
    profile = _profile()
    profile["schema_version"] = "mybee_product_live_profile.v999"
    permissive_schema = tmp_path / "permissive.schema.json"
    permissive_schema.write_text(
        json.dumps({"$schema": "https://json-schema.org/draft/2020-12/schema"}),
        encoding="utf-8",
    )
    with pytest.raises(ProductLiveJourneyError) as unsupported:
        admit_live_profile(
            _protected_inputs(tmp_path, profile),
            schema_path=permissive_schema,
        )
    assert unsupported.value.error_code == (
        "mybee_live_profile.schema_version_unsupported"
    )

    profile = _profile()
    del profile["scenarios"]["project"]["budget_intent"]
    with pytest.raises(ProductLiveJourneyError) as drift:
        _admit(tmp_path, profile)
    assert drift.value.error_code == "mybee_live_profile.schema_invalid"


def test_admission_rejects_shared_secret_file_and_invalid_password(
    tmp_path: Path,
) -> None:
    profile_path = tmp_path / "profile.json"
    profile_path.write_text(json.dumps(_profile()), encoding="utf-8")
    profile_path.chmod(0o600)
    with pytest.raises(ProductLiveJourneyError) as shared:
        admit_live_profile(
            {
                PROFILE_FILE_ENV: str(profile_path),
                INITIAL_PASSWORD_FILE_ENV: str(profile_path),
            },
            schema_path=V2_SCHEMA,
        )
    assert shared.value.error_code == "mybee_live_profile.secret_not_separated"

    environment = _protected_inputs(tmp_path, _profile())
    password_path = Path(environment[INITIAL_PASSWORD_FILE_ENV])
    password_path.write_text("short\n", encoding="utf-8")
    password_path.chmod(0o600)
    with pytest.raises(ProductLiveJourneyError) as password:
        admit_live_profile(environment, schema_path=V2_SCHEMA)
    assert password.value.error_code == "mybee_live_profile.initial_password_invalid"


def test_contract_validation_rejects_unsupported_and_non_negative_examples(
    tmp_path: Path,
) -> None:
    schema = tmp_path / "schema.json"
    schema.write_text(
        json.dumps(
            {
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                "type": "object",
                "required": ["schema_version"],
                "properties": {"schema_version": {"type": "string"}},
            }
        ),
        encoding="utf-8",
    )
    unsupported = tmp_path / "unsupported.json"
    unsupported.write_text(
        json.dumps({"schema_version": "unsupported"}), encoding="utf-8"
    )
    negative = tmp_path / "negative.json"
    negative.write_text("{}", encoding="utf-8")
    with pytest.raises(ProductLiveJourneyError) as version:
        validate_profile_contract(
            schema_path=schema,
            example_path=unsupported,
            negative_path=negative,
        )
    assert version.value.error_code == "mybee_live_profile.schema_version_unsupported"

    valid = tmp_path / "valid.json"
    valid.write_text(
        json.dumps({"schema_version": PROFILE_SCHEMA_VERSION}), encoding="utf-8"
    )
    with pytest.raises(ProductLiveJourneyError) as admitted:
        validate_profile_contract(
            schema_path=schema,
            example_path=valid,
            negative_path=valid,
        )
    assert admitted.value.error_code == "mybee_live_profile.negative_example_admitted"


def _unknown_parent(profile: dict) -> None:
    profile["organizations"][1]["parent_alias"] = "unknown_org"


def _unknown_actor_organization(profile: dict) -> None:
    profile["actors"][0]["organization_alias"] = "unknown_org"


def _unknown_project_actor(profile: dict) -> None:
    profile["scenarios"]["project"]["manager_alias"] = "unknown_actor"


def _unknown_selector(profile: dict) -> None:
    profile["scenarios"]["project"]["participation_lines"]["approval"][0][
        "selector_value"
    ] = "PART_LEAD"


def _duplicate_selector(profile: dict) -> None:
    lines = profile["scenarios"]["project"]["participation_lines"]["approval"]
    lines.append(copy.deepcopy(lines[0]))


def _rough_with_lines(profile: dict) -> None:
    profile["scenarios"]["project"]["budget_intent"]["mode"] = "ROUGH"


def _detailed_without_lines(profile: dict) -> None:
    profile["scenarios"]["project"]["budget_intent"]["account_lines"] = []


def _duplicate_account(profile: dict) -> None:
    lines = profile["scenarios"]["project"]["budget_intent"]["account_lines"]
    lines[1]["account_code"] = lines[0]["account_code"]


def _budget_total_mismatch(profile: dict) -> None:
    profile["scenarios"]["project"]["budget_intent"]["total_amount"] = "1"


def _mother_direct_with_child_only_policy(profile: dict) -> None:
    budget = profile["scenarios"]["project"]["budget_intent"]
    budget["posting_policy"] = "CHILD_ONLY"


def _partition_without_policy(profile: dict) -> None:
    budget = profile["scenarios"]["project"]["budget_intent"]
    budget["posting_policy"] = None
    for line in budget["account_lines"]:
        line["partition_intent"] = "UNALLOCATED_POOL"


def _two_stage_mismatch(profile: dict) -> None:
    profile["scenarios"]["proposal_two_stage"]["approval_expectation"][
        "decision_stage_count"
    ] = 3


def _rejection_stage_mismatch(profile: dict) -> None:
    profile["scenarios"]["proposal_two_stage"]["approval_expectation"][
        "rejection_stage"
    ] = 3


def _pnl_outside_project(profile: dict) -> None:
    profile["scenarios"]["project_pnl"]["period_end"] = "2028-01-01"


@pytest.mark.parametrize(
    ("mutator", "error_code"),
    (
        (_unknown_parent, "mybee_live_profile.organization_parent_unknown"),
        (
            _unknown_actor_organization,
            "mybee_live_profile.actor_organization_unknown",
        ),
        (_unknown_project_actor, "mybee_live_profile.project_actor_unknown"),
        (_unknown_selector, "mybee_live_profile.participant_selector_unknown"),
        (
            _duplicate_selector,
            "mybee_live_profile.participant_selector_duplicate",
        ),
        (_rough_with_lines, "mybee_live_profile.rough_budget_has_account_lines"),
        (
            _detailed_without_lines,
            "mybee_live_profile.detailed_budget_lines_required",
        ),
        (_duplicate_account, "mybee_live_profile.budget_account_duplicate"),
        (_budget_total_mismatch, "mybee_live_profile.budget_total_mismatch"),
        (
            _mother_direct_with_child_only_policy,
            "mybee_live_profile.mother_direct_policy_invalid",
        ),
        (
            _partition_without_policy,
            "mybee_live_profile.partition_without_policy",
        ),
        (_two_stage_mismatch, "mybee_live_profile.proposal_stage_count_invalid"),
        (
            _rejection_stage_mismatch,
            "mybee_live_profile.proposal_rejection_stage_invalid",
        ),
        (_pnl_outside_project, "mybee_live_profile.pnl_period_outside_project"),
    ),
)
def test_v2_semantic_drift_fails_closed(
    tmp_path: Path,
    mutator: Callable[[dict], None],
    error_code: str,
) -> None:
    profile = _profile()
    mutator(profile)

    with pytest.raises(ProductLiveJourneyError) as caught:
        _admit(tmp_path, profile)

    assert caught.value.error_code == error_code
