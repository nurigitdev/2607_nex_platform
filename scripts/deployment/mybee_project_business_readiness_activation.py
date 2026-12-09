from __future__ import annotations

import sys
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

ROOT = Path(__file__).resolve().parents[2]
for relative in (
    "services/_shared",
    "services/nex-ae-api",
    "services/nex-eos",
    "domains/mybee",
    "scripts/deployment",
):
    sys.path.insert(0, str(ROOT / relative))

import run_canonical_platform_installed_acceptance as installed
from mybee_ax.domain.project_templates import load_d12_project_template
from nex_runtime.database import sqlalchemy_database_url
from nex_runtime.semantic_hashes import semantic_sha256_hash_ref


class ProjectBusinessReadinessActivationError(RuntimeError):
    pass


def activate_project_business_readiness(
    *,
    runtime_dir: Path,
    materials: Mapping[str, Any],
    ae_database_url: str,
    tenant_id: str,
    approved_project: Mapping[str, Any],
    template_source: Callable[[], Any] | None = None,
    project_agent_source: Callable[..., Mapping[str, Any]] | None = None,
    service_token_source: Callable[..., str] | None = None,
) -> dict[str, Any]:
    """Activate the signed default D12 set for one authoritative Project."""

    project_id = str(approved_project["project_id"])
    subject_id = str(approved_project["project_manager_subject_id"])
    agent_source = project_agent_source or _project_agent_binding
    token_source = service_token_source or _issue_eos_service_token
    agent = agent_source(
        ae_database_url,
        tenant_id=tenant_id,
        project_id=project_id,
    )
    template = (template_source or load_d12_project_template)()
    operation_id = str(
        uuid5(NAMESPACE_URL, f"{tenant_id}:{project_id}:d12-work-code-set:v1")
    )
    request = template.approval_request(
        tenant_id=tenant_id,
        project_id=project_id,
        subject_id=subject_id,
        business_operation_id=operation_id,
        idempotency_key=f"project-work-code-set:{project_id}:v1",
        work_set_id=str(
            uuid5(NAMESPACE_URL, f"{tenant_id}:{project_id}:d12-required-five:v1")
        ),
        revision=1,
        approved_proof_hash=str(approved_project["approval_evidence_hash"]),
        pm_subject_id=subject_id,
        pa_agent_id=str(agent["agent_id"]),
        pa_identity_evidence_hash=semantic_sha256_hash_ref(
            {
                "schema_version": "ae_project_agent_identity_evidence.v1",
                "tenant_id": tenant_id,
                "project_id": project_id,
                "agent_id": str(agent["agent_id"]),
                "profile_policy_hash": str(agent["profile_policy_hash"]),
                "lifecycle_event_payload_hash": str(
                    agent["last_event_payload_hash"]
                ),
            }
        ),
        effective_from=approved_project["start_date"],
    )
    token = token_source(runtime_dir=runtime_dir, materials=materials)
    headers = {"Authorization": f"Bearer {token}"}
    status, response = installed._https_json(
        "eos.nex-staging.test",
        request.path,
        ca_file=runtime_dir / "tls/platform-ca.crt",
        method=request.method,
        headers=headers,
        body=request.payload,
    )
    if status not in {200, 201} or not isinstance(response.get("result"), Mapping):
        error_code = str(response.get("error_code") or "INVALID_RESPONSE")
        raise ProjectBusinessReadinessActivationError(
            "Approved Project D12 WorkCodeSet activation failed "
            f"(status={status}, error_code={error_code})"
        )
    work_set = template.admit_work_set(
        response["result"].get("work_set"),
        tenant_id=tenant_id,
        project_id=project_id,
    )
    replay_status, replay = installed._https_json(
        "eos.nex-staging.test",
        request.path,
        ca_file=runtime_dir / "tls/platform-ca.crt",
        method=request.method,
        headers=headers,
        body=request.payload,
    )
    replay_result = replay.get("result")
    if replay_status != 200 or not isinstance(replay_result, Mapping):
        error_code = str(replay.get("error_code") or "INVALID_RESPONSE")
        raise ProjectBusinessReadinessActivationError(
            "D12 WorkCodeSet replay did not converge "
            f"(status={replay_status}, error_code={error_code})"
        )
    replay_set = template.admit_work_set(
        replay_result.get("work_set"),
        tenant_id=tenant_id,
        project_id=project_id,
    )
    if replay_set["work_set_hash"] != work_set["work_set_hash"]:
        raise ProjectBusinessReadinessActivationError(
            "D12 WorkCodeSet replay changed semantics"
        )
    effective_on = approved_project["start_date"].isoformat()
    readiness_status, readiness_payload = installed._https_json(
        "eos.nex-staging.test",
        f"/internal/v2/projects/{project_id}/business-readiness"
        f"?effective_on={effective_on}",
        ca_file=runtime_dir / "tls/platform-ca.crt",
        headers={
            **headers,
            "X-NeX-Tenant-Id": tenant_id,
            "X-NeX-Subject-Id": subject_id,
        },
    )
    if readiness_status != 200:
        error_code = str(readiness_payload.get("error_code") or "INVALID_RESPONSE")
        raise ProjectBusinessReadinessActivationError(
            "Approved Project business readiness lookup failed "
            f"(status={readiness_status}, error_code={error_code})"
        )
    readiness = template.require_business_ready(
        readiness_payload,
        tenant_id=tenant_id,
        project_id=project_id,
    )
    return {
        "status": "PASS",
        "operation_id": request.operation_id,
        "project_id": project_id,
        "work_set_hash": readiness.work_set_hash,
        "readiness_source_hash": readiness.source_hash,
        "replay_status": replay_status,
        "secret_included": False,
    }


def _project_agent_binding(
    ae_database_url: str, *, tenant_id: str, project_id: str
) -> dict[str, Any]:
    engine = create_engine(
        sqlalchemy_database_url(ae_database_url), poolclass=NullPool
    )
    try:
        with engine.connect() as connection:
            rows = list(
                connection.execute(
                    text(
                        "SELECT agent_id::text, profile_policy_hash, "
                        "last_event_payload_hash FROM ae_project_agent_sync "
                        "WHERE tenant_id=:tenant AND project_id=:project "
                        "AND project_state='ACTIVE' AND agent_status='ACTIVE'"
                    ),
                    {"tenant": tenant_id, "project": project_id},
                ).mappings()
            )
    finally:
        engine.dispose()
    if len(rows) != 1:
        raise ProjectBusinessReadinessActivationError(
            "Approved Project has no unique active Project Agent binding"
        )
    return dict(rows[0])


def _issue_eos_service_token(
    *, runtime_dir: Path, materials: Mapping[str, Any]
) -> str:
    material = materials["nex-ae-api"]
    status, payload = installed._https_json(
        "oa.nex-staging.test",
        "/api/v1/auth/service-token",
        ca_file=runtime_dir / "tls/platform-ca.crt",
        method="POST",
        body={
            "grant_type": "client_credentials",
            "credential_id": material.credential_id,
            "client_secret": material.client_secret,
            "audience": "nex-eos",
            "scope": "service:call",
        },
    )
    token = payload.get("access_token")
    if status != 200 or not isinstance(token, str) or not token:
        raise ProjectBusinessReadinessActivationError(
            "EOS signed service token exchange failed"
        )
    return token


__all__ = [
    "ProjectBusinessReadinessActivationError",
    "activate_project_business_readiness",
]
