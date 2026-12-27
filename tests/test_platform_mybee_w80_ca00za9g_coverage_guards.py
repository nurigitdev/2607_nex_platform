"""Coverage ownership tooling must reject stale or malformed evidence."""

import json
from pathlib import Path

import pytest
import report_ae_coverage_ownership as ownership
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

ROOT = Path(__file__).resolve().parents[1]


def manifest():
    return json.loads((ROOT / ownership.MANIFEST_PATH).read_text())


def seal(value):
    value["content_hash"] = semantic_sha256_hash_ref(
        {key: item for key, item in value.items() if key != "content_hash"}
    )
    return value


@pytest.mark.parametrize(
    "field,value,message",
    [
        ("schema_version", "invalid", "schema"),
        ("inventory_version", 99, "version"),
        ("baseline", None, "baseline"),
        ("source_root", "services/unavailable", "unavailable"),
        ("scope_overrides", None, "array"),
        ("default_scope", "UNDECLARED", "scope"),
        ("coverage_optional_paths", ["services/foreign/module.py"], "optional"),
    ],
)
def test_ownership_manifest_does_not_weaken_on_malformed_fields(field, value, message):
    document = manifest()
    document[field] = value
    with pytest.raises(ownership.AeCoverageOwnershipError, match=message):
        ownership.build_ownership_inventory(ROOT, manifest=seal(document))


@pytest.mark.parametrize("value", [True, -1, "1"])
def test_coverage_baseline_rejects_non_integer_or_negative_counts(value):
    document = manifest()
    document["baseline"]["statements"] = value
    with pytest.raises(ownership.AeCoverageOwnershipError, match="baseline"):
        ownership.build_ownership_inventory(ROOT, manifest=seal(document))


@pytest.mark.parametrize(
    "override", [None, {"path": "unit", "scope": "BAD", "rationale": "unit"}]
)
def test_scope_overrides_cannot_hide_unknown_sources(override):
    document = manifest()
    document["scope_overrides"] = [override]
    with pytest.raises(ownership.AeCoverageOwnershipError):
        ownership.build_ownership_inventory(ROOT, manifest=seal(document))


def test_unmeasured_inventory_reports_no_synthetic_coverage():
    report = ownership.build_ownership_inventory(ROOT)
    assert report["status"] == "PASS"
    assert report["current_coverage"] is None
    assert "coverage=not-provided" in ownership.summary_line(report)


@pytest.mark.parametrize("mode", ["pass", "reported-fail", "malformed"])
def test_ownership_cli_records_result_and_fails_closed(
    monkeypatch, tmp_path, capsys, mode
):
    monkeypatch.setattr(ownership, "ROOT", tmp_path)
    (tmp_path / "manifest.json").write_text(
        "[]" if mode == "malformed" else '{"unit": true}'
    )
    (tmp_path / "coverage.json").write_text('{"files": {}}')

    def build(root, *, manifest, coverage):
        assert root == tmp_path and manifest == {"unit": True}
        assert coverage == {"files": {}}
        return {"status": "FAIL" if mode == "reported-fail" else "PASS"}

    monkeypatch.setattr(ownership, "build_ownership_inventory", build)
    result = ownership.main(
        [
            "--manifest",
            "manifest.json",
            "--coverage",
            "coverage.json",
            "--output",
            "result.json",
        ]
    )
    assert result == int(mode != "pass")
    if mode == "malformed":
        assert not (tmp_path / "result.json").exists()
        assert "fail" in capsys.readouterr().out
    else:
        assert json.loads((tmp_path / "result.json").read_text())["status"] == (
            "PASS" if mode == "pass" else "FAIL"
        )
