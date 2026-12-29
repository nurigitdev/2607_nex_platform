"""Signed token admission tests; in-process HTTP is not installed TLS acceptance."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from nex_hr.app import create_hr_app
from nex_hr.leave_cancellation_basis_api import register_leave_cancellation_basis_routes
from nex_runtime import issue_mock_service_token
from nex_runtime.hr_leave_basis_contracts import LEAVE_BASIS_PATH, LEAVE_BASIS_SCOPE
from nex_runtime.service_token_admission import ServiceTokenAdmissionRuntime
from test_nex_hr_mybee_w80_ca00za9i2a_basis_source import seed
from test_nex_hr_mybee_w80_ca00za9i2a_basis_source import storage as _storage
from test_nex_runtime_mybee_w80_ca00za9i1_cancellation_contracts import original_effect
from test_nex_runtime_mybee_w80_ca00za9i2a_leave_basis_contracts import query_for
from test_nex_runtime_service_token_admission import (
    _token,
    _verifier,
)
from test_nex_runtime_service_token_admission import (
    signing_runtime as _signing_runtime,
)

storage = _storage
signing_runtime = _signing_runtime


def signed_app(storage, signing_runtime):
    app = FastAPI()
    app.state.service_token_admission = ServiceTokenAdmissionRuntime(
        expected_audience="nex-hr",
        rollout_profile="SIGNED_ONLY",
        signed_verifier=_verifier(signing_runtime),
        clock=lambda: 600,
    )
    app.state.hr_leave_cancellation_basis_source = storage.source
    register_leave_cancellation_basis_routes(app)
    return app


def service_token(signing_runtime, **changes):
    return _token(
        signing_runtime,
        **{
            "aud": "nex-hr",
            "sub": "service:nex-eos",
            "service_id": "nex-eos",
            "scope": "service:call " + LEAVE_BASIS_SCOPE,
            **changes,
        },
    )


def test_signed_owner_read_and_schema_registration(storage, signing_runtime):
    app = signed_app(storage, signing_runtime)
    seed(storage.sessions, original_effect())
    reply = TestClient(app).post(
        LEAVE_BASIS_PATH,
        json=query_for().model_dump(mode="json"),
        headers={"Authorization": "Bearer " + service_token(signing_runtime)},
    )
    assert reply.status_code == 200, reply.text
    assert reply.headers["Cache-Control"] == "no-store"
    assert reply.json()["targets"][0]["application_state"] == "APPLIED"
    assert reply.json()["entitlement"]["period_start"] == "2026-01-01"
    schema = app.openapi()
    assert (
        schema["paths"][LEAVE_BASIS_PATH]["post"]["operationId"]
        == "HR.LEAVE_CANCELLATION_BASIS.RESOLVE"
    )
    assert "HrLeaveBasisResult" in schema["components"]["schemas"]


@pytest.mark.parametrize(
    "case",
    [
        "missing",
        "mock",
        "wrong-service",
        "wrong-audience",
        "wrong-scope",
        "expired",
        "tampered",
    ],
)
def test_service_boundary_rejects_without_owner_read(
    storage, signing_runtime, monkeypatch, case
):
    app = signed_app(storage, signing_runtime)

    def forbidden(*args):
        pytest.fail("No HR read is permitted after failed service admission")

    monkeypatch.setattr(storage.source, "resolve", forbidden)
    token = service_token(signing_runtime)
    if case == "missing":
        token = None
    elif case == "mock":
        token = issue_mock_service_token(
            service_id="nex-eos",
            audience="nex-hr",
            scopes=("service:call", LEAVE_BASIS_SCOPE),
        ).access_token
    elif case == "wrong-service":
        token = service_token(
            signing_runtime, sub="service:nex-ae-api", service_id="nex-ae-api"
        )
    elif case == "wrong-audience":
        token = service_token(signing_runtime, aud="nex-eos")
    elif case == "wrong-scope":
        token = service_token(signing_runtime, scope="service:call")
    elif case == "expired":
        token = service_token(signing_runtime, exp=550)
    elif case == "tampered":
        head, body, signature = token.split(".")
        token = ".".join(
            (head, body, ("A" if signature[0] != "A" else "B") + signature[1:])
        )
    reply = TestClient(app).post(
        LEAVE_BASIS_PATH,
        json=query_for().model_dump(mode="json"),
        headers={} if token is None else {"Authorization": "Bearer " + token},
    )
    assert reply.status_code in {401, 403}
    assert reply.headers["Cache-Control"] == "no-store"


def test_even_test_mock_rollout_cannot_enable_this_owner_read(storage):
    app = create_hr_app(environ={})
    app.state.hr_leave_cancellation_basis_source = storage.source
    token = issue_mock_service_token(
        service_id="nex-eos",
        audience="nex-hr",
        scopes=("service:call", LEAVE_BASIS_SCOPE),
    ).access_token
    reply = TestClient(app).post(
        LEAVE_BASIS_PATH,
        json=query_for().model_dump(mode="json"),
        headers={"Authorization": "Bearer " + token},
    )
    assert reply.status_code == 403


@pytest.mark.parametrize("case", ["missing-source", "invalid-source", "bad-query"])
def test_unavailable_or_invalid_owner_never_returns_open(
    storage, signing_runtime, case
):
    app = signed_app(storage, signing_runtime)
    query = query_for().model_dump(mode="json")
    if case == "missing-source":
        app.state.hr_leave_cancellation_basis_source = None
    elif case == "invalid-source":
        seed(storage.sessions, original_effect())
        query["company_id"] = "00000000-0000-0000-0000-000000000999"
    else:
        query["tenant_id"] = ""
    reply = TestClient(app).post(
        LEAVE_BASIS_PATH,
        json=query,
        headers={"Authorization": "Bearer " + service_token(signing_runtime)},
    )
    assert (
        reply.status_code
        == {"missing-source": 503, "invalid-source": 409, "bad-query": 422}[case]
    )
    assert "APPLIED" not in reply.text
