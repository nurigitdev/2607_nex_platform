from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "scripts/deployment/run_mybee_w80_ca00q3_proposal_reentry.py"


def _module():
    spec = importlib.util.spec_from_file_location("w80_ca00q3_runner", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_ca00q3_source_admission_reuses_product_revision_and_approval_contracts() -> None:
    result = _module().run_proposal_reentry({}, root=ROOT)

    assert result["status"] == "SOURCE_ADMITTED"
    assert result["stateful_parent"] == "W80-CA00Q.2"
    assert result["profile_schema_version"] == "mybee_product_live_profile.v2"
    assert result["direct_business_database_writes_admissible"] is False
    assert result["revision_scoped_approval_required"] is True
    assert result["remote_provider_required"] is False


def test_ca00q3_ui_allows_rejected_proposal_correction() -> None:
    source = (
        ROOT / "apps/nex-ae-web/src/features/proposals/ProposalPage.tsx"
    ).read_text(encoding="utf-8")

    assert 'proposal.state === "DRAFT" || proposal.state === "REJECTED"' in source
    assert "revision 저장" in source
    runner = (
        ROOT / "apps/nex-ae-web/scripts/runMyBeeW80Ca00Q3ProposalReentry.mjs"
    ).read_text(encoding="utf-8")
    assert "APPROVAL_RESPONSE_TIMEOUT_MS = 90_000" in runner
    assert 'name: "세 줄 미리보기", exact: true' in runner
    assert "const [previewHttp] = await Promise.all([" in runner


def test_ca00q3_role_pool_consent_is_claimed_before_decision_panel_wait() -> None:
    source = (
        ROOT / "apps/nex-ae-web/scripts/runMyBeeW80Ca00Q3ProposalReentry.mjs"
    ).read_text(encoding="utf-8")
    start = source.index("export async function decide")
    decide = source[start : source.index("export async function run", start)]

    assert decide.index('name: "담당하기"') < decide.index(
        'name: "승인 결정"'
    )


def test_ca00q3_installed_composition_requires_v2_profile(monkeypatch) -> None:
    module = _module()
    captured = {}

    def execute(_env, **kwargs):
        captured.update(kwargs)
        return {"status": "PASS"}

    monkeypatch.setattr(module.q2, "_execute", execute)

    result = module.run_proposal_reentry(
        {module.EXECUTION_ENV: "1"}, execute=True, root=ROOT
    )

    assert result["status"] == "PASS"
    assert captured["profile_schema_path"] == (
        ROOT / "contracts/schemas/common/mybee_product_live_profile.v2.schema.json"
    )
    assert captured["required_profile_schema_version"] == (
        "mybee_product_live_profile.v2"
    )
