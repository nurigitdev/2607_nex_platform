from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILDER_PATH = (
    ROOT / "scripts/deployment/build_canonical_platform_ae_runtime_image.py"
)
CURRENT_CHECKPOINT = Path(
    "deployment/locks/ae-mybee-m1-signed-skill-checkpoint.v8.json"
)


def _load_builder():
    spec = importlib.util.spec_from_file_location("ca00v8_ae_image_builder", BUILDER_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_installed_ae_runtime_stages_current_signed_release_refs(
    tmp_path: Path,
) -> None:
    builder = _load_builder()

    builder._stage_context(
        tmp_path,
        wheel_path=builder.DEFAULT_WHEEL,
        wheel_filename=builder.DEFAULT_WHEEL.name,
    )

    checkpoint = json.loads((ROOT / CURRENT_CHECKPOINT).read_text(encoding="utf-8"))
    refs = {
        Path(record["source_ref"])
        for record in checkpoint["skills"]
    } | {
        Path(record["contract_admission_ref"].split("#", 1)[0])
        for record in checkpoint["skills"]
    }
    for relative in refs:
        staged = tmp_path / "repository" / relative
        assert staged.read_bytes() == (ROOT / relative).read_bytes()
