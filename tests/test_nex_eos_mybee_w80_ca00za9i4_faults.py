"""Dependency refusals only; accepted owner authority is covered in PostgreSQL."""

from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest
from nex_eos import hr_leave_cancellation_entry as module
from nex_eos.authorization import AuthorizationSubjectDenied
from nex_eos.hr_leave_cancellation_basis import EosHrLeaveBasisError
from test_nex_hr_mybee_w80_ca00za9i3_cancellation import source_for
from test_nex_runtime_mybee_w80_ca00za9i1_cancellation_contracts import NOW


@pytest.mark.parametrize(
    "failure",
    ["network", "denied", "unexpected-status", "non-json", "malformed", "oversized"],
)
def test_inspection_client_never_falls_back_to_inferred_success(failure):
    def handler(request):
        assert request.url.path.endswith(":inspect")
        assert request.headers["Cache-Control"] == "no-store"
        if failure == "network":
            raise httpx.ConnectError("unavailable", request=request)
        if failure == "denied":
            return httpx.Response(403)
        if failure == "unexpected-status":
            return httpx.Response(302, headers={"location": "https://foreign.unit"})
        if failure == "non-json":
            return httpx.Response(200, text="{}")
        if failure == "oversized":
            return httpx.Response(
                200,
                content=b"x" * (1024 * 1024 + 1),
                headers={"content-type": "application/json"},
            )
        return httpx.Response(200, json={})

    client = module.HttpHrCancellationInspectionClient(
        "https://hr.unit",
        "unit-token",
        transport=httpx.MockTransport(handler),
        clock=lambda: NOW,
    )
    with pytest.raises(EosHrLeaveBasisError) as error:
        client.resolve(source_for().delivery)
    assert error.value.status_code == {"network": 503, "denied": 403}.get(failure, 502)


@pytest.mark.parametrize(
    "failure",
    [
        "inactive",
        "tenant",
        "subject",
        "scope",
        "revision",
        "unavailable",
        "subject-denied",
        "employee-missing",
        "employee-inactive",
    ],
)
def test_current_authority_never_comes_from_titles_or_old_receipts(
    monkeypatch, failure
):
    auth = {
        "tenant_id": "T100",
        "subject_id": "employee",
        "active": True,
        "scopes": ["hr:leave:cancel"],
        "revision_hash": "sha256:" + "a" * 64,
    }
    if failure in {"tenant", "subject"}:
        auth[failure + "_id"] = "foreign"
    if failure == "inactive":
        auth["active"] = False
    if failure == "scope":
        auth["scopes"] = []
    if failure == "revision":
        auth["revision_hash"] = "malformed"
    source = Mock()
    source.effective_authorization.return_value = auth
    if failure == "unavailable":
        source.effective_authorization.side_effect = RuntimeError("owner unavailable")
    if failure == "subject-denied":
        source.effective_authorization.side_effect = AuthorizationSubjectDenied(
            "denied"
        )
    employee = (
        None
        if failure == "employee-missing"
        else {"status": "INACTIVE" if failure == "employee-inactive" else "ACTIVE"}
    )
    monkeypatch.setattr(
        module,
        "SqlAlchemyEosEmployeeDirectoryRepository",
        lambda _: SimpleNamespace(get_profile=lambda **_: employee),
    )
    with pytest.raises(EosHrLeaveBasisError) as error:
        module.EosHrCancellationEntry(None, source, None, None).current(
            "T100", "employee", "hr:leave:cancel"
        )
    assert error.value.status_code == (
        503 if failure in {"unavailable", "revision"} else 403
    )


@pytest.mark.parametrize(
    "failure", ["missing", "renderer", "inactive", "future", "expired", "operation"]
)
def test_catalog_activation_must_be_current_and_renderer_admitted(monkeypatch, failure):
    from datetime import timedelta

    definition = {
        "document_type_code": "HR.LEAVE.CANCEL",
        "renderer_compatibility_version": 2,
        "activation": {
            "state": "ACTIVE",
            "effective_from": NOW,
            "effective_until": None,
        },
    }
    if failure == "renderer":
        definition["renderer_compatibility_version"] = 1
    if failure == "inactive":
        definition["activation"]["state"] = "ADMITTED_INACTIVE"
    if failure == "future":
        definition["activation"]["effective_from"] = (
            NOW + timedelta(seconds=1)
        ).isoformat()
    if failure == "expired":
        definition["activation"]["effective_until"] = NOW
    if failure == "operation":
        definition["document_type_code"] = "HR.LEAVE.REQUEST"
    monkeypatch.setattr(
        module,
        "SqlAlchemyEosElectronicApprovalCatalogRepository",
        lambda _: SimpleNamespace(
            get_definition=lambda **_: None if failure == "missing" else definition
        ),
    )
    with pytest.raises(EosHrLeaveBasisError):
        module.EosHrCancellationEntry(
            None, None, None, None, clock=lambda: NOW
        )._active("T100", "definition")
