"""Current exact human-HR admission and byte-preserved historical replay."""

import json
import subprocess
from copy import deepcopy
from pathlib import Path

import pytest
import yaml
from mybee_ax.compatibility import CompatibilityError, validate_platform_lock
from nex_oa.human_authority_profiles import OaHumanAuthorityProfile
from nex_runtime.deployment_oci import AE_PRODUCT_RUNTIME_CONTEXT_PATHS

from scripts.deployment import build_canonical_platform_ae_runtime_image as image
from scripts.quality import build_mybee_w80_ca00za9i4_compatibility as historical
from scripts.quality import build_mybee_w80_ca00za9i6a_compatibility as builder

ROOT = Path(__file__).resolve().parents[1]


def test_canonical_ae_staging_preserves_new_immutable_human_authority_artifacts(
    tmp_path,
):
    context = tmp_path / "context"
    context.mkdir()
    wheel_input = tmp_path / "packaging-input.whl"
    wheel_input.write_bytes(b"INPUT_ONLY_NOT_AN_ADMITTED_OR_INSTALLED_WHEEL")
    image._stage_context(
        context, wheel_path=wheel_input, wheel_filename=wheel_input.name
    )
    for path in builder.build():
        assert (context / "repository" / path).read_bytes() == (
            ROOT / path
        ).read_bytes()
    assert (
        context / "wheel" / wheel_input.name
    ).read_bytes() == wheel_input.read_bytes()


def test_current_admission_changes_only_two_oa_enum_values_and_exact_human_policy():
    documents = builder.build()
    for path, value in documents.items():
        assert (ROOT / path).read_bytes() == builder._bytes(value)
    assert set(documents) <= set(AE_PRODUCT_RUNTIME_CONTEXT_PATHS)
    before = json.loads(builder.baseline(builder.PREVIOUS))
    after = documents[builder.SNAPSHOT]
    assert (
        before["platform"] == after["platform"]
        and before["nsl_runtime"] == after["nsl_runtime"]
    )
    for owner, row in before["openapi"].items():
        old = builder.baseline(row["path"])
        current = subprocess.check_output(["git", "show", "53fa7142:" + row["path"]], cwd=ROOT)
        if owner == "nex-oa":
            expected = yaml.safe_load(old)
            expected["components"]["schemas"]["TenantUserCreateRequest"]["properties"][
                "authority_profile"
            ]["enum"].extend(builder.PROFILES)
            assert yaml.safe_load(current) == expected
        else:
            assert current == old
    receipt = documents[builder.RECEIPT]
    assert receipt["new_table_queue_process_count"] == 0
    assert (
        not receipt["existing_accounts_auto_granted"] and not receipt["nsl_activation"]
    )
    assert (
        not receipt["installed_acceptance_passed"]
        and receipt["stage_b_entry"] == "BLOCK"
    )
    assert set(receipt["tenant_delegable_hr_actions"]) == builder.DELEGABLE
    assert validate_platform_lock(ROOT, ROOT / builder.ALIAS).openapi_count == 6
    alias = (ROOT / builder.ALIAS).read_bytes()
    historical.main([])
    historical.main(["--write"])
    assert (ROOT / builder.ALIAS).read_bytes() == alias
    for path in historical.build(historical=True):
        assert (ROOT / path).read_bytes() == builder.baseline(path)


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    snapshot = json.loads((ROOT / builder.SNAPSHOT).read_text())
    for path in {
        builder.PREVIOUS,
        builder.ALIAS,
        *builder.build(),
        *(item["path"] for item in snapshot["openapi"].values()),
    }:
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((ROOT / path).read_bytes())
    for item in snapshot["openapi"].values():
        (tmp_path / item["path"]).write_bytes(subprocess.check_output(["git", "show", "53fa7142:" + item["path"]], cwd=ROOT))
    (tmp_path / builder.ALIAS).write_bytes((ROOT / builder.SNAPSHOT).read_bytes())
    monkeypatch.setattr(builder, "OA_HUMAN_AUTHORITY_PROFILES", {k: v for k, v in builder.OA_HUMAN_AUTHORITY_PROFILES.items() if k != "PAYROLL_ATTENDANCE_CONSUMER"})
    monkeypatch.setattr(builder, "OA_HR_PRODUCT_DELEGABLE_SCOPES", builder.DELEGABLE)
    original = subprocess.check_output
    monkeypatch.setattr(
        builder.subprocess,
        "check_output",
        lambda args, **kwargs: original(args, **{**kwargs, "cwd": ROOT}),
    )
    monkeypatch.setattr(builder, "ROOT", tmp_path)
    return tmp_path


@pytest.mark.parametrize(
    "path",
    [
        builder.PREVIOUS,
        builder.ALIAS,
        builder.RECEIPT,
        builder.ACTIVATION,
        builder.ROLLBACK,
        builder.SNAPSHOT,
        "contracts/openapi/nex-oa.openapi.yaml",
        "contracts/openapi/nex-eos.openapi.yaml",
    ],
)
def test_unreviewed_drift_is_refused_without_overwriting(isolated, path):
    target = isolated / path
    target.write_text("unreviewed")
    with pytest.raises((ValueError, TypeError)):
        builder.main(["--write"])
    assert target.read_text() == "unreviewed"


def test_new_artifacts_are_write_once_and_alias_only_can_promote_from_exact_predecessor(
    isolated,
):
    for path in builder.build():
        (isolated / path).unlink()
    alias = isolated / builder.ALIAS
    alias.write_bytes((isolated / builder.PREVIOUS).read_bytes())
    builder.main(["--write"])
    builder.main([])
    alias.write_bytes((isolated / builder.PREVIOUS).read_bytes())
    with pytest.raises(ValueError, match="alias"):
        builder.main([])
    with pytest.raises(CompatibilityError, match="HASH_MISMATCH"):
        validate_platform_lock(ROOT, ROOT / builder.PREVIOUS)


def test_unknown_profile_or_hr_action_is_not_implicitly_admitted(monkeypatch):
    profiles = deepcopy(builder.OA_HUMAN_AUTHORITY_PROFILES)
    profiles["UNREVIEWED"] = OaHumanAuthorityProfile("UNREVIEWED", (), ())
    with monkeypatch.context() as patch:
        patch.setattr(builder, "OA_HUMAN_AUTHORITY_PROFILES", profiles)
        with pytest.raises(ValueError, match="inventory"):
            builder.build()
    monkeypatch.setattr(
        builder,
        "OA_HR_PRODUCT_DELEGABLE_SCOPES",
        builder.DELEGABLE | {"hr:unreviewed:write"},
    )
    with pytest.raises(ValueError, match="delegation"):
        builder.build()
