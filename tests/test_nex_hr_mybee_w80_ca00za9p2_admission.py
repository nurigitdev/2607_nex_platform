"""Exact additive payroll API/profile admission, with predecessor bytes retained."""

import json
from pathlib import Path

import yaml
from mybee_ax.compatibility import validate_platform_lock
from nex_runtime.deployment_oci import AE_PRODUCT_RUNTIME_CONTEXT_PATHS
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref

from scripts.quality import build_mybee_w80_ca00za9p2_compatibility as builder

ROOT = Path(__file__).resolve().parents[1]


def test_active_signed_read_admission_is_additive_and_reproducible():
    documents = builder.build()
    for path, value in documents.items():
        assert (ROOT / path).read_bytes() == builder._bytes(value)
        assert path in AE_PRODUCT_RUNTIME_CONTEXT_PATHS
    prior = json.loads(builder.baseline(builder.PREVIOUS))
    assert (ROOT / builder.PREVIOUS).read_bytes() == builder.baseline(builder.PREVIOUS)
    active = documents[builder.SNAPSHOT]
    assert (
        active["platform"] == prior["platform"]
        and active["nsl_runtime"] == prior["nsl_runtime"]
    )
    for owner in ("nex-hr", "nex-ae-api"):
        path = prior["openapi"][owner]["path"]
        before, after = (
            yaml.safe_load(builder.baseline(path)),
            yaml.safe_load((ROOT / path).read_text()),
        )
        for name, body in before["paths"].items():
            assert after["paths"][name] == body
        for name, body in before["components"]["schemas"].items():
            assert after["components"]["schemas"][name] == body
        assert len(set(after["paths"]) - set(before["paths"])) == 1
    receipt = documents[builder.RECEIPT]
    assert receipt["content_hash"] == semantic_sha256_hash_ref(
        {k: v for k, v in receipt.items() if k != "content_hash"}
    )
    assert (
        not receipt["automatic_grants"] and not receipt["installed_acceptance_passed"]
    )
    assert receipt["new_table_queue_process_count"] == 0
    assert (ROOT / builder.ALIAS).read_bytes() == (ROOT / builder.SNAPSHOT).read_bytes()
    assert validate_platform_lock(ROOT, ROOT / builder.ALIAS).openapi_count == 6
    builder.main([])
