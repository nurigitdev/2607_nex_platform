from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILDER_PATH = (
    ROOT / "scripts/deployment/build_canonical_platform_ae_runtime_image.py"
)
WRITE_ADMISSION = Path(
    "contracts/admissions/nex_eos/"
    "w80_ca00v_voucher_candidate_write_operation_admission.v1.json"
)


def _load_builder():
    spec = importlib.util.spec_from_file_location("ca00v8_ae_image_builder", BUILDER_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_installed_ae_runtime_stages_current_write_admission(tmp_path: Path) -> None:
    builder = _load_builder()

    builder._stage_context(
        tmp_path,
        wheel_path=builder.DEFAULT_WHEEL,
        wheel_filename=builder.DEFAULT_WHEEL.name,
    )

    staged = tmp_path / "repository" / WRITE_ADMISSION
    assert staged.read_bytes() == (ROOT / WRITE_ADMISSION).read_bytes()
