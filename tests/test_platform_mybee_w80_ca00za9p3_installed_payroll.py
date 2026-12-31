"""DB-free operator/orchestration guards; not installed custody evidence."""

import json
from datetime import UTC, datetime
from types import SimpleNamespace

import hr_payroll_custody as custody
import pytest
import run_mybee_w80_ca00za9p3_installed_payroll as journey
import yaml
from fastapi.testclient import TestClient
from nex_oa.token_signing import public_jwk_from_key
from nex_runtime import issue_mock_service_token
from nex_runtime.hr_payroll_attestation import HrPayrollKeyAdmission
from nex_runtime.semantic_hashes import sha256_text
from test_nex_hr_mybee_w80_ca00za9p1_payroll_attendance import NOW, TENANT, query
from test_nex_hr_mybee_w80_ca00za9p2_signed_payroll import (
    NONCE,
    make_facade,
    signed_unit,
)
from test_nex_hr_mybee_w80_ca00za9p2_signed_payroll import keys as key_materials
from test_nex_oa_openbao_transit_keys import ProvisioningTransport


class CustodyTransport(ProvisioningTransport):
    def request(self, method, path, *, token=None, payload=None):
        if path.endswith("/role-id"):
            return {"data": {"role_id": "private-role-id-test-only"}}
        if path.endswith("/secret-id"):
            return {"data": {"secret_id": "private-secret-id-test-only"}}
        if path == "/v1/sys/capabilities-self":
            return {
                "data": {
                    value: ["update"] if i == 0 else ["deny"]
                    for i, value in enumerate(payload["paths"])
                }
            }
        return super().request(method, path, token=token, payload=payload)


def test_provisioning_and_rotation_reuse_external_metadata_and_dedicated_roles(
    tmp_path, request
):
    keys = request.getfixturevalue("key_materials")
    (tmp_path / "credentials").mkdir()
    jwks = {"keys": [public_jwk_from_key(keys[1], key_id="oa-exclusion")]}
    client = CustodyTransport()
    env, proof = custody.provision_payroll_custody(
        client, root_token="operator-only-root-test", runtime_dir=tmp_path, oa_jwks=jwks
    )
    first_path = tmp_path / "hr-payroll/admission-v1.json"
    old = first_path.read_bytes()
    assert proof["non_exportable"] and not proof["automatic_human_grants"]
    assert not proof["private_material_exported"]
    assert "private-role-id-test-only" not in json.dumps(proof)
    assert env["NEX_HR_PAYROLL_KEY_ADMISSION_SHA256"].startswith("sha256:")
    assert custody.verify_signer_policy(client, tmp_path)["dedicated_sign_update_only"]
    changed, admission = custody.rotate_payroll_custody(
        client, runtime_dir=tmp_path, oa_jwks=jwks
    )
    assert changed["NEX_HR_PAYROLL_KEY_ADMISSION_NAME"] == "admission-v2.json"
    assert first_path.read_bytes() == old
    assert [key.state for key in admission.keys] == ["VERIFY_ONLY", "ACTIVE"]
    assert admission.active_kid == "hr-payroll-attendance:v2"
    assert (
        admission.keys[0].verify_until.timestamp() <= datetime.now(UTC).timestamp() + 60
    )
    assert not any("/export" in row[1] for row in client.requests)
    count = len(client.requests)
    with pytest.raises(ValueError, match="explicit rotation"):
        custody.provision_payroll_custody(
            client,
            root_token="operator-only-root-test",
            runtime_dir=tmp_path,
            oa_jwks=jwks,
        )
    assert len(client.requests) == count
    with pytest.raises(FileExistsError):
        custody.write_admission(tmp_path, admission, generation=2)
    with pytest.raises(ValueError):
        custody.write_admission(tmp_path, admission, generation=True)


def test_proxy_config_drops_all_query_headers_and_preserves_other_settings(tmp_path):
    (tmp_path / "hr-payroll").mkdir()
    source = journey.ROOT / "deployment/compose/traefik/static.yaml"
    raw = source.read_bytes()
    custody.write_metadata_only_proxy_config(journey.ROOT, tmp_path)
    config = yaml.safe_load((tmp_path / "hr-payroll/traefik-static.yaml").read_text())
    original = yaml.safe_load(raw)
    assert {k: v for k, v in config.items() if k != "accessLog"} == {
        k: v for k, v in original.items() if k != "accessLog"
    }
    assert config["accessLog"]["fields"]["defaultMode"] == "drop"
    assert config["accessLog"]["fields"]["headers"]["defaultMode"] == "drop"
    assert "RequestPath" not in config["accessLog"]["fields"]["names"]
    assert source.read_bytes() == raw


def test_missing_opt_in_never_contacts_any_owner(monkeypatch):
    monkeypatch.setattr(
        journey.history,
        "run_acceptance",
        lambda *a, **k: pytest.fail("owner contacted"),
    )
    for execute, env in (
        (False, {}),
        (True, {}),
        (False, {journey.EXECUTION_ENV: "1"}),
    ):
        proof = journey.run_acceptance(env, execute=execute)
        assert not proof["executed"] and proof["stage_b_entry"] == "BLOCK"
    profile = journey.build_profile("unit-payroll")
    assert profile["screen_sequence_start"] == 1
    assert all(
        person["profile"] in {"ORDINARY_USER", "ATTENDANCE_MANAGER"}
        for person in profile["payroll_people"]
    )
    assert not {"admission_hash", "signed_summary", "authority_receipt"}.intersection(
        profile
    )


def test_bare_parent_pass_is_not_installed_payroll_authority(monkeypatch):
    monkeypatch.setattr(
        journey.history, "run_acceptance", lambda *a, **k: {"status": "PASS"}
    )
    result = journey.run_acceptance({journey.EXECUTION_ENV: "1"}, execute=True)
    assert result["status"] == "FAIL"
    assert result["payroll_installed_acceptance"] == "NOT_GRANTED"
    assert result["failure_code"] == "HR_HISTORY_P3_REQUIRED_INSTALLED_PROOF_MISSING"


def test_metadata_evidence_requires_both_owners_and_forbids_payload_fields(tmp_path):
    file = tmp_path / "test.jsonl"
    records = [
        {
            "service_id": owner,
            "payload": {
                "method": "GET",
                "path": path,
                "response_status": 200,
                "duration_ms": 12,
                "payload_capture": "REDACTED_SENSITIVE_ROUTE",
            },
        }
        for owner, path in (
            ("nex-hr", "/internal/v1/payroll-attendance:resolve"),
            ("nex-ae-api", "/api/v1/hr/attendance/payroll-summary"),
        )
    ]
    file.write_text("\n".join(json.dumps(row) for row in records))
    assert journey.inspect_metadata_only_evidence(tmp_path)["status"] == "PASS"
    records[0]["payload"]["response_body"] = {"summary": {}}
    file.write_text("\n".join(json.dumps(row) for row in records))
    with pytest.raises(RuntimeError, match="PAYLOAD_LOG_DISCLOSURE"):
        journey.inspect_metadata_only_evidence(tmp_path)
    file.write_text("")
    with pytest.raises(RuntimeError, match="METADATA_LOG_EVIDENCE_MISSING"):
        journey.inspect_metadata_only_evidence(tmp_path)


def test_optional_compose_only_mounts_public_trust_to_ae_and_sign_credentials_to_hr():
    config = yaml.safe_load(
        (
            journey.ROOT / "deployment/compose/hr-payroll-signed-read.override.yaml"
        ).read_text()
    )
    assert set(config["services"]) == {"nex-hr", "nex-ae-api", "traefik"}
    assert "secrets" not in config["services"]["nex-ae-api"]
    assert all("provisioner" not in row["file"] for row in config["secrets"].values())
    assert "--no-access-log" in config["services"]["nex-hr"]["command"]
    assert "--no-access-log" in config["services"]["nex-ae-api"]["command"]
    assert config["services"]["traefik"]["volumes"][0].endswith(
        ":/etc/traefik/traefik.yaml:ro"
    )


def test_public_custody_archive_never_overwrites_or_copies_private_credentials(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(journey, "ROOT", tmp_path)
    directory = tmp_path / "runtime/hr-payroll"
    directory.mkdir(parents=True)
    (directory / "admission-v1.json").write_text('{"public": true}')
    values = {
        "runtime_dir": tmp_path / "runtime",
        "runtime_env": {"NEX_CANONICAL_PLATFORM_COMPOSE_PROJECT": "unit-p3"},
    }
    proof = journey.archive_public_custody(values, 1)
    path = tmp_path / "reports/private/unit-p3/payroll-custody/admission-v1.json"
    assert proof["private_evidence_file"] == str(path)
    assert path.read_bytes() == (directory / path.name).read_bytes()
    assert path.stat().st_mode & 0o777 == 0o600
    with pytest.raises(ValueError, match="Preserve"):
        journey.archive_public_custody(values, 1)


def test_custody_outage_orchestration_requires_real_failure_code_then_verified_recovery(
    tmp_path, monkeypatch, request
):
    service, *_ = signed_unit(request.getfixturevalue("key_materials"))
    _, hr = make_facade(service)
    signer = service.signer

    def unavailable(**kwargs):
        raise RuntimeError("unit custody outage")

    service.signer = SimpleNamespace(sign=unavailable)
    token = issue_mock_service_token(
        service_id="nex-ae-api",
        audience="nex-hr",
        scopes=("service:call", "hr:payroll-attendance:read"),
    ).access_token
    response = TestClient(hr).post(
        "/internal/v1/payroll-attendance:resolve",
        json=query(),
        headers={
            "Authorization": "Bearer " + token,
            "X-NeX-Tenant-Id": TENANT,
            "X-NeX-Subject-Id": "payroll-reader",
            "X-NeX-Payroll-Nonce": NONCE,
        },
    )
    assert response.status_code == 503
    problem = response.json()
    assert (
        problem["title"] == "HR_PAYROLL_SIGNING_UNAVAILABLE"
        and "error_code" not in problem
    )
    service.signer = signer
    directory = tmp_path / "admin"
    directory.mkdir()
    (directory / "unseal-key").write_text("unit-bootstrap-only")
    config = {
        **query(),
        "tenant_id": TENANT,
        "hr_user": "employee",
        "payroll_user": "payroll-reader",
    }
    # The established P.2 source uses its own employee selector, not this harness's account.
    config["hr_user"] = query()["employee_ref"]
    values = {
        "materials": {
            "nex-ae-api": SimpleNamespace(
                credential_id="unit", client_secret="private-unit"
            )
        },
        "runtime_dir": tmp_path,
        "runtime_env": {},
    }
    calls = []

    def exchange(host, path, **kwargs):
        if path.endswith("service-token"):
            return 200, {"access_token": "unit-only-token"}
        calls.append(kwargs)
        if len(calls) == 1:
            return response.status_code, problem
        return 200, service.resolve(
            tenant_id=TENANT,
            actor_subject_id="payroll-reader",
            payload=kwargs["body"],
            nonce=kwargs["headers"]["X-NeX-Payroll-Nonce"],
        ).model_dump(mode="json")

    monkeypatch.setattr(journey.history.installed, "_https_json", exchange)
    compose = []
    monkeypatch.setattr(
        journey.history.installed,
        "_compose",
        lambda *a, **k: compose.append(k["arguments"]),
    )
    monkeypatch.setattr(
        journey,
        "OpenBaoAdminClient",
        lambda *a, **k: SimpleNamespace(request=lambda *a, **k: {}),
    )
    monkeypatch.setattr(journey, "datetime", SimpleNamespace(now=lambda *a: NOW))
    proof = journey.verify_custody_outage_and_recovery(
        values, config, service.admission
    )
    assert (
        proof["custody_outage_failed_closed"] and proof["recovered_signed_summary_hash"]
    )
    assert compose == [("stop", "openbao"), ("up", "-d", "openbao")]
    assert len(calls) == 2 and calls[0]["headers"] == calls[1]["headers"]


def test_operator_cli_reuses_provision_and_rotation_without_emitting_credentials(
    tmp_path, monkeypatch, capsys, request
):
    keys = request.getfixturevalue("key_materials")
    (tmp_path / "credentials").mkdir()
    jwks = tmp_path / "oa-public.json"
    jwks.write_text(
        json.dumps({"keys": [public_jwk_from_key(keys[1], key_id="oa-excluded")]})
    )
    token = tmp_path / "bootstrap-private"
    token.write_text("private-unit-bootstrap-only")
    client = CustodyTransport()
    monkeypatch.setattr(custody, "OpenBaoAdminClient", lambda *a, **k: client)
    args = [
        "--address",
        "https://openbao.test",
        "--ca-file",
        str(tmp_path / "ca"),
        "--runtime-dir",
        str(tmp_path),
        "--oa-jwks",
        str(jwks),
        "--oa-jwks-sha256",
        "sha256:" + sha256_text(jwks.read_text()),
    ]
    assert custody.main([*args, "--root-token-file", str(token)]) == 0
    first = capsys.readouterr().out
    assert (
        "private-unit-bootstrap-only" not in first
        and "private-role-id-test-only" not in first
    )
    assert json.loads(first)["automatic_human_grants"] is False
    assert custody.main([*args, "--rotate"]) == 0
    assert json.loads(capsys.readouterr().out)["custody"]["status"] == "ROTATED"
    with pytest.raises(ValueError, match="at least two"):
        custody.main([*args, "--rotate", "--generation", "1"])


assert key_materials and HrPayrollKeyAdmission
