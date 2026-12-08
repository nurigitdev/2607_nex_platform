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
    assert result["direct_business_database_writes_admissible"] is False
    assert result["revision_scoped_approval_required"] is True
    assert result["remote_provider_required"] is False


def test_ca00q3_ui_allows_rejected_proposal_correction() -> None:
    source = (
        ROOT / "apps/nex-ae-web/src/features/proposals/ProposalPage.tsx"
    ).read_text(encoding="utf-8")

    assert 'proposal.state === "DRAFT" || proposal.state === "REJECTED"' in source
    assert "revision 저장" in source
