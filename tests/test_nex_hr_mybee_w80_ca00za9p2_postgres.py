"""Actual four-owner DB and real payload signatures; TEST_MOCK HTTP, not Compose."""

import os
from datetime import UTC, datetime

import httpx
import pytest
import test_platform_mybee_w80_ca00za9h2_postgres as admission_gate
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_ae_api.attendance_facade import HttpHrAttendanceClient
from nex_ae_api.hr_payroll_facade import (
    HttpHrPayrollAttendanceClient,
    register_hr_payroll_facade,
)
from nex_hr.app import create_hr_app
from nex_hr.payroll_attendance import AuthenticatedPayrollAttendanceReader
from nex_hr.payroll_attestation import SignedPayrollAttendanceService
from nex_runtime import issue_mock_service_token, issue_mock_user_token
from nex_runtime.hr_authority_contracts import HR_PAYROLL_ATTENDANCE_SCOPE
from nex_runtime.hr_payroll_attestation import PAYROLL_PUBLIC_PATH
from nex_runtime.openbao_transit_signer import OpenBaoTransitRsaSigningProvider
from sqlalchemy import text
from test_nex_eos_mybee_w80_ca00za9h3_history_resolution import history_runtime
from test_nex_hr_mybee_w80_ca00za9p1_postgres import prepare_product_month, public_grant
from test_nex_hr_mybee_w80_ca00za9p2_signed_payroll import admitted
from test_nex_hr_mybee_w80_ca00za9p2_signed_payroll import (
    keys as key_materials,  # noqa: F401
)
from test_nex_oa_openbao_transit_signer import TransitTransport
from test_platform_mybee_w80_ca00za9c_postgres import owner_schema


@pytest.mark.skipif(
    os.getenv("NEX_MYBEE_W80_CA00ZA9P2_POSTGRES") != "1",
    reason="Explicit signed payroll four-owner PostgreSQL gate is disabled",
)
def test_actual_signed_public_consumer_revocation_reopen_replay_and_zero_mutation(
    monkeypatch, record_property, request
):
    keys = request.getfixturevalue("key_materials")

    def exercise(runtime):
        with owner_schema("nex-hr", record_property) as (engine, sessions):
            owner, store, post, period, closed = prepare_product_month(
                runtime, sessions
            )
            admission = admitted(keys, datetime.now(UTC))
            reader = AuthenticatedPayrollAttendanceReader(owner, store)
            signer = OpenBaoTransitRsaSigningProvider(
                TransitTransport(key=keys[0]), "component-signing-token"
            )
            service = SignedPayrollAttendanceService(reader, admission, signer)
            hr = create_hr_app(environ={})
            hr.state.hr_signed_payroll_service = service
            owner_http = TestClient(hr)

            def transport(request):
                response = owner_http.request(
                    request.method,
                    request.url.path,
                    content=request.content,
                    headers=dict(request.headers),
                )
                return httpx.Response(response.status_code, json=response.json())

            token = issue_mock_service_token(
                service_id="nex-ae-api",
                audience="nex-hr",
                scopes=("service:call", HR_PAYROLL_ATTENDANCE_SCOPE),
            ).access_token
            hr_client = HttpHrAttendanceClient(
                "http://hr.component", token, transport=httpx.MockTransport(transport)
            )
            consumer = HttpHrPayrollAttendanceClient(hr_client, admission)
            ae = FastAPI()
            register_hr_payroll_facade(ae, hr_client=hr_client, payroll_client=consumer)
            api = TestClient(ae)
            payload = {
                "company_id": runtime.company,
                "employee_ref": "worker",
                **period,
            }
            browser = issue_mock_user_token(
                tenant_id=runtime.tenant,
                user_id="worker",
                audience="nex-ae-api",
                scopes=("workspace:use", HR_PAYROLL_ATTENDANCE_SCOPE),
            ).access_token

            def read(**changes):
                return api.get(
                    PAYROLL_PUBLIC_PATH,
                    params={**payload, **changes},
                    headers={"Authorization": "Bearer " + browser},
                )

            assert read().status_code == 403
            grant = public_grant(runtime)
            grant("roles/payroll", scopes=[HR_PAYROLL_ATTENDANCE_SCOPE])
            grant("groups/payroll")
            grant("groups/payroll/roles/payroll")
            member = grant("groups/payroll/members/worker")
            response = read()
            assert response.status_code == 200, response.text
            first = response.json()
            assert first["summary"]["recognized_regular_work_minutes"] == 480
            assert first["summary"]["close_id"] == closed["close_id"]
            again = read(expected_snapshot_hash=first["summary"]["snapshot_hash"])
            assert (
                again.status_code == 200 and again.json()["summary"] == first["summary"]
            )
            assert again.json()["attestation_jws"] != first["attestation_jws"]
            engine.dispose()
            runtime.engine.dispose()
            assert read().json()["summary"] == first["summary"]
            assert (
                read(company_id="00000000-0000-0000-0000-000000000001").status_code
                == 403
            )
            assert read(employee_ref="missing").status_code == 404
            assert read(expected_snapshot_hash="sha256:" + "f" * 64).status_code == 409
            # Replaying a real old signature cannot satisfy a new AE-generated nonce.
            old = consumer.client
            consumer.client = HttpHrAttendanceClient(
                "http://hr.component",
                token,
                transport=httpx.MockTransport(
                    lambda _: httpx.Response(200, json=first)
                ),
            )
            assert read().status_code == 503
            consumer.client = old
            post(
                "attendance/periods:reopen",
                **period,
                expected_close_id=closed["close_id"],
                reason="Public correction",
            )
            assert read().status_code == 409
            preview = post("attendance/periods:preview-close", **period)
            post(
                "attendance/periods:close",
                **period,
                expected_preview_hash=preview["preview_hash"],
            )
            corrected = read()
            assert (
                corrected.status_code == 200
                and corrected.json()["summary"]["close_revision"] == 3
            )
            assert (
                corrected.json()["summary"]["summary_hash"]
                != first["summary"]["summary_hash"]
            )
            grant(
                "groups/payroll/members/worker",
                expected_revision=member["record"]["revision"],
                status="DISABLED",
            )
            assert read().status_code == 403
            with sessions() as session:
                assert (
                    session.scalar(
                        text("SELECT count(*) FROM hr_attendance_period_close")
                    )
                    == 3
                )
                assert (
                    session.scalar(
                        text(
                            "SELECT count(*) FROM hr_monthly_attendance_capacity_snapshot"
                        )
                    )
                    == 2
                )
                assert (
                    session.scalar(
                        text(
                            "SELECT semantic_hash FROM hr_attendance_period_close WHERE close_id=:id"
                        ),
                        {"id": first["summary"]["close_id"]},
                    )
                    == first["summary"]["close_hash"]
                )
            record_property(
                "payroll_delivery",
                "REAL_RS256_PUBLIC_AE_STRICT_OWNER_NONCE_CURRENT_OA_POSTGRES_COMPONENT",
            )
            record_property("installed_openbao_tls_acceptance", "NOT_GRANTED")

    monkeypatch.setattr(admission_gate, "build_runtime", history_runtime)
    monkeypatch.setattr(admission_gate, "exercise_public_approval", exercise)
    admission_gate.test_actual_postgres_public_history_review_reconnect_and_zero_residue(
        record_property, "approve"
    )
