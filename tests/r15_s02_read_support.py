"""Synthetic rehearsal identities around the unmodified signed D12 release."""
import base64
from datetime import timedelta
import json
import os
from pathlib import Path
import sys
from uuid import uuid4

from sqlalchemy import create_engine

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services/nsl-production"))
from nex_nsl_production.model import canonical, CORE, ORACLE, PARITY, PYTHON_WHEEL
from nex_nsl_production.read_admission import TARGET, BOUNDS, BINARIES, PARENT, sha, admit, RUNTIME_FILES
from test_r15_s02_rollout import Harness, NOW


def case():
    from r14_read_shadow_support import fixture, rehash
    from nex_ae_api.nsl_read_backends import build_v01_skill_execution_job
    value = fixture()
    context, artifact, request = (value[k] for k in ("context_projection", "artifact", "request"))
    context["verified_principal"].update(tenant_id="test-tenant", subject_id="test-subject", scopes=["nsl:skill:execute", TARGET["required_scope"]])
    context["runtime_context_entries"] = []
    rehash(context, "projection_hash")
    key = json.loads((ROOT / "domains/mybee/skills/m1_checkpoint/mybee-m1-release-public-key.v3.json").read_bytes())
    artifact.update(skill_id=TARGET["skill_id"], skill_version=TARGET["skill_version"], skill_semantic_hash=TARGET["semantic_hash"], package_hash=TARGET["package_hash"], package_id="nsp:" + TARGET["package_hash"].removeprefix("sha256:"), signing_key_id=key["key_id"], backend_artifact_handle="nsp+sha256://" + TARGET["package_hash"].removeprefix("sha256:") + "/" + TARGET["skill_id"] + "@1.0.0")
    rehash(artifact, "artifact_hash")
    inputs = dict(tenant_id="test-tenant", requester_subject_id="test-subject", project_id="test-project", effective_on="2026-12-11")
    request.update(tenant_id="test-tenant", skill_id=TARGET["skill_id"], exact_skill_version="1.0.0", expected_semantic_hash=TARGET["semantic_hash"], compiled_inputs=inputs, input_provenance={k:"USER" for k in inputs}, context_projection_hash=context["projection_hash"])
    job = build_v01_skill_execution_job(request=request, context_projection=context, artifact=artifact)
    job["execution_id"] = "limited-read-" + uuid4().hex
    return dict(job=job, package=(ROOT / "domains/mybee/skills/m1_checkpoint/mybee-m1-d04-d12.v3.nsp").read_bytes(), catalog_document=json.loads((ROOT / "domains/mybee/skills/m1_checkpoint/tool_catalog.v1.json").read_bytes()), verification_keys={key["key_id"]:base64.urlsafe_b64decode(key["public_key_base64"] + "=" * (-len(key["public_key_base64"]) % 4))}, context_projection_hash=context["projection_hash"])


def admission(directory, binary=None):
    import platform
    target = "x86_64-pc-windows-msvc" if os.name == "nt" else "x86_64-unknown-linux-gnu"
    binary = Path(binary or os.environ.get("NEX_R15_S02_READ_HOST", ROOT / ("native/nsl-limited-read-host/target/debug/" + BINARIES[target])))
    directory.mkdir()
    raw = binary.read_bytes()
    source = "a" * 40  # Explicit synthetic admission, never an actual producer claim.
    m = dict(format="NEX-NSL-LIMITED-READ-BUNDLE", schema_version="1.0", profile="LIMITED_READ_PRIMARY", realm="rehearsal", production_admission=False, source_commit=source, source_files_sha256={name:sha((ROOT/name).read_bytes())for name in RUNTIME_FILES.values()}, core_commit=CORE, oracle_commit=ORACLE, parity_lock_sha256=PARITY, python_wheel_sha256=PYTHON_WHEEL, target=target, rust_toolchain="1.99.1", dependency_review=dict(registry_packages=55,changed_external_packages=[],core_revision=CORE), selection=TARGET, bounds=BOUNDS, binary=dict(filename=BINARIES[target], sha256=sha(raw), size_bytes=len(raw)), platform_abi=None, build_environment=None)
    (directory / BINARIES[target]).write_bytes(raw)
    (directory / "limited-read-manifest.json").write_bytes(canonical(m))
    (directory / "limited-read-manifest.sha256").write_bytes((sha(canonical(m)) + "  limited-read-manifest.json\n").encode())
    parity = ROOT / "deployment/locks/rust" / CORE / "rust-parity-lock.json"
    (directory / "rust-parity-lock.json").write_bytes(parity.read_bytes())
    pin = dict(manifest_sha256=sha(canonical(m)),binary_sha256=sha(raw),binary_size_bytes=len(raw),bundle_tar_sha256="0"*64)
    entry = dict(format="NEX-NSL-LIMITED-READ-ADMISSION", schema_version="1.0", realm="rehearsal", production_admission=False, source_commit=source, core_commit=CORE, oracle_commit=ORACLE, parity_lock_sha256=PARITY, python_wheel_sha256=PYTHON_WHEEL, parent_admission_sha256=PARENT, selection=TARGET, bounds=BOUNDS, producer_run_id=1, targets={t:pin for t in BINARIES})
    data = canonical(entry)
    return admit(data, sha(data), directory, target), data


def harness(directory, admitted):
    engine = create_engine("sqlite:///" + str(directory / "read.sqlite"))
    with engine.begin() as c:
        for path in sorted((ROOT / "database/nex-ae-api/limited-primary-migrations").glob("*.sql")):
            for statement in path.read_text().split(";"):
                if statement.strip(): c.exec_driver_sql(statement)
    h = Harness(engine)
    h.d.update(skill_id=TARGET["skill_id"],skill_version=TARGET["skill_version"],semantic_hash=TARGET["semantic_hash"],package_hash=TARGET["package_hash"],contracts={TARGET["tool_id"]:TARGET["contract_hash"]},admission_sha256=admitted.digest,producer_commit=admitted.source,activated_from=NOW.isoformat(),expires_at=(NOW+timedelta(minutes=30)).isoformat(),max_new_jobs=10,max_inflight=1)
    h.verify = admitted.verify_descriptor
    h.activate()
    return h
