"""Exact owner-source admission and explicit dispatch; no public cancellation activation."""

import hashlib
import json
import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest
import yaml
from mybee_ax.compatibility import validate_platform_lock
from nex_eos.hr_approval_effects import EosHrApprovalEffectSource, EosHrEffectError
from sqlalchemy.exc import OperationalError

from scripts.quality import build_mybee_w80_ca00za9i2_compatibility as builder

ROOT = Path(__file__).resolve().parents[1]


def test_explicit_union_preserves_every_old_model_and_other_operation(copy_root):
    old = yaml.safe_load(
        subprocess.check_output(
            ["git", "show", builder.SOURCE_REVISION + ":" + builder.CONTRACT], cwd=ROOT
        )
    )
    current = yaml.safe_load((ROOT / builder.CONTRACT).read_text())
    for key, value in old["components"]["schemas"].items():
        assert current["components"]["schemas"][key] == value
    expected = {
        "anyOf": [
            {"$ref": "#/components/schemas/HrEffectSource"},
            {"$ref": "#/components/schemas/HrLeaveCancellationSource"},
        ]
    }
    response = current["paths"][builder.SOURCE_PATH]["get"]["responses"]["200"][
        "content"
    ]["application/json"]["schema"]
    assert response["anyOf"] == expected["anyOf"]
    snapshot, receipt = builder.build()
    assert (ROOT / builder.SNAPSHOT).read_bytes() == builder._bytes(snapshot)
    assert (ROOT / builder.RECEIPT).read_bytes() == builder._bytes(receipt)
    assert (
        copy_root / "domains/mybee/compatibility/platform.lock.json"
    ).read_bytes() == builder._bytes(snapshot)
    assert (
        receipt["runtime_activation"] is False
        and receipt["cancellation_source_signed_only"] is True
    )
    assert (
        validate_platform_lock(
            ROOT, ROOT / "domains/mybee/compatibility/platform.lock.json"
        ).openapi_count
        == 6
    )
    builder.main([])


@pytest.fixture
def copy_root(tmp_path, monkeypatch):
    snapshot = json.loads((ROOT / builder.SNAPSHOT).read_text())
    paths = {
        builder.PREVIOUS,
        builder.PREVIOUS_ADMISSION,
        builder.SNAPSHOT,
        builder.RECEIPT,
        "domains/mybee/compatibility/platform.lock.json",
    }
    paths.update(row["path"] for row in snapshot["openapi"].values())
    for path in paths:
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((ROOT / path).read_bytes())
    git = subprocess.check_output
    # Reproduce the immutable I.2 snapshot, not the later public-entry contract.
    for row in snapshot["openapi"].values():
        raw = git(["git", "show", "d18853e7:" + row["path"]], cwd=ROOT)
        assert "sha256:" + hashlib.sha256(raw).hexdigest() == row["sha256"]
        (tmp_path / row["path"]).write_bytes(raw)
    (tmp_path / "domains/mybee/compatibility/platform.lock.json").write_bytes(
        (ROOT / builder.SNAPSHOT).read_bytes()
    )
    monkeypatch.setattr(
        builder.subprocess,
        "check_output",
        lambda args, **kw: git(args, **{**kw, "cwd": ROOT}),
    )
    monkeypatch.setattr(builder, "ROOT", tmp_path)
    return tmp_path


def test_write_once_and_alias_drift(copy_root):
    builder.main(["--write"])
    alias = copy_root / "domains/mybee/compatibility/platform.lock.json"
    alias.write_text("drift")
    with pytest.raises(ValueError, match="alias drift"):
        builder.main([])
    builder.main(["--write"])
    frozen = copy_root / builder.SNAPSHOT
    frozen.write_text("drift")
    with pytest.raises(ValueError):
        builder.main(["--write"])
    assert frozen.read_text() == "drift"


@pytest.mark.parametrize("kind", ["v2", "unrelated-owner", "new-model", "predecessor"])
def test_unreviewed_contract_changes_fail_closed(copy_root, kind):
    path = copy_root / (
        builder.CONTRACT
        if kind != "unrelated-owner"
        else "contracts/openapi/nex-hr.openapi.yaml"
    )
    spec = yaml.safe_load(path.read_text())
    if kind == "predecessor":
        previous = copy_root / builder.PREVIOUS
        data = json.loads(previous.read_text())
        data["platform"]["unexpected"] = True
        previous.write_text(json.dumps(data))
        with pytest.raises(ValueError, match="predecessor"):
            builder.main([])
        return
    if kind == "v2":
        spec["components"]["schemas"]["HrEffectAuthority"]["title"] = "changed"
    elif kind == "new-model":
        spec["components"]["schemas"]["HrLeaveCancellationSource"]["title"] = "changed"
    else:
        spec["paths"]["/health"]["get"]["summary"] = "changed"
    path.write_text(yaml.safe_dump(spec))
    with pytest.raises(ValueError):
        builder.main([])


def test_composite_source_maps_database_failure_without_legacy_fallback():
    sessions = Mock()
    sessions.return_value.__enter__ = Mock(
        side_effect=OperationalError("read", None, Exception())
    )
    sessions.return_value.__exit__ = Mock()
    with pytest.raises(EosHrEffectError) as caught:
        EosHrApprovalEffectSource(sessions).get(
            tenant_id="scope", effect_id="00000000-0000-0000-0000-000000000001"
        )
    assert caught.value.status_code == 503


def test_cancellation_source_never_accepts_mock_even_in_mock_profile():
    from types import SimpleNamespace

    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from nex_eos.hr_workforce_api import register_hr_workforce_routes
    from nex_runtime import issue_mock_service_token
    from nex_runtime.hr_effect_contracts import HR_EFFECT_READ_SCOPE
    from nex_runtime.hr_leave_cancellation_contracts import HrLeaveCancellationSource
    from nex_runtime.service_token_admission import ServiceTokenAdmissionRuntime

    app = FastAPI()
    app.state.service_token_admission = ServiceTokenAdmissionRuntime(
        expected_audience="nex-eos", rollout_profile="TEST_MOCK"
    )
    # Rejection-only dependency fault; no positive authority or database is supplied.
    app.state.eos_hr_approval_effect_source = SimpleNamespace(
        get=lambda **_: HrLeaveCancellationSource.model_construct()
    )
    register_hr_workforce_routes(app)
    token = issue_mock_service_token(
        service_id="nex-hr",
        audience="nex-eos",
        scopes=("service:call", HR_EFFECT_READ_SCOPE),
    ).access_token
    response = TestClient(app).get(
        "/internal/v1/hr/approval-effects/00000000-0000-0000-0000-000000000001",
        headers={"Authorization": "Bearer " + token, "X-NeX-Tenant-Id": "scope"},
    )
    assert (
        response.status_code == 403 and response.headers["Cache-Control"] == "no-store"
    )
