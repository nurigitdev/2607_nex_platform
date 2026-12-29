"""Reconstruct original locked inputs, never replace the active owner contract."""

import io
import subprocess
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
ADMITTED_REVISION = "342a903228f51ea552fd07b10e9d1e5c22704ef9"


@pytest.fixture(scope="session")
def historical_read_repository(tmp_path_factory):
    destination = tmp_path_factory.mktemp("mybee-read-admitted-history")
    return _extract_repository(destination, ADMITTED_REVISION)


@pytest.fixture(scope="session")
def attendance_review_admitted_repository(tmp_path_factory):
    destination = tmp_path_factory.mktemp("mybee-attendance-read-history")
    return _extract_repository(destination, "2e81d0815a6165a41f7d14ec51b71e809dc23776")


@pytest.fixture(scope="session")
def hr_product_entry_admitted_repository(tmp_path_factory):
    destination = tmp_path_factory.mktemp("mybee-hr-product-entry-history")
    return _extract_repository(destination, "05c698f1b2d2b242ba79474450cf84c3b8ee4bc6")


@pytest.fixture(scope="session")
def history_source_admitted_repository(tmp_path_factory):
    destination = tmp_path_factory.mktemp("mybee-history-source-admitted")
    return _extract_repository(destination, "ae1da63af0cc46cc9a35f413860ab0264f223b9f")


@pytest.fixture(scope="session")
def cancellation_entry_predecessor_repository(tmp_path_factory):
    destination = tmp_path_factory.mktemp("mybee-cancellation-entry-predecessor")
    return _extract_repository(destination, "78f7c0f7c8ef630c6bf96bac23ee2b6023f221e1")


def _extract_repository(destination, revision):
    archive = subprocess.check_output(
        [
            "git",
            "archive",
            revision,
            "deployment",
            "contracts",
            "domains",
            "scripts",
            "database",
            "services",
        ],
        cwd=ROOT,
    )
    with tarfile.open(fileobj=io.BytesIO(archive)) as source:
        source.extractall(destination, filter="data")
    return destination
