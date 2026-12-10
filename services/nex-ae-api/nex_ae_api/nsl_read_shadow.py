"""AE public Job projection and Python Primary / native READ Shadow facade.

Concrete NSL construction, provider validation and native execution belong to
Platform's READ host adapter. AE crosses it using detached public wire data.
"""
from copy import deepcopy
from pathlib import Path
from typing import Callable, Mapping
from nsl.api import SkillExecutionJob
from nex_nsl_read_host import ReadShadowError, ReadShadowOutcome, digest, execute_host
import nex_nsl_read_transport as transport
from .nsl_read_backends import build_v01_skill_execution_job


def execute_read_shadow(*, request, context_projection, artifact, package: bytes, catalog_document: dict,
    verification_keys: Mapping[str, bytes], handlers: Mapping[str, Callable], executable: Path,
    expected_binary_sha256: str, timeout_seconds=30.0) -> ReadShadowOutcome:
    request, context_projection = deepcopy((request, context_projection))
    if (request["principal_context_ref"] != context_projection["verified_principal"]["auth_context_ref"]
        or request["data_policy_ref"] != context_projection["data_policy"]["policy_ref"]
        or request["explicit_resource_refs"] != context_projection["explicit_resource_refs"]):
        raise ReadShadowError("$.context_projection.binding")
    job = build_v01_skill_execution_job(request=request, context_projection=context_projection, artifact=artifact)
    wire = SkillExecutionJob.from_data(job).to_bytes()
    outcome = execute_host(job_bytes=wire, context_projection_hash=request["context_projection_hash"],
        artifact=artifact, package=package, catalog_document=catalog_document, verification_keys=verification_keys,
        handlers=handlers, executable=executable, expected_binary_sha256=expected_binary_sha256, timeout_seconds=timeout_seconds)
    comparison=deepcopy(outcome.comparison)
    comparison.update(executable_plan_id=request["executable_plan_id"],executable_step_id=request["executable_step_id"])
    return ReadShadowOutcome(deepcopy(outcome.primary_result_envelope), comparison)
