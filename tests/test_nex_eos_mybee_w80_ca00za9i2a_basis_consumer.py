"""Wire fault/owner-composition components, not installed acceptance."""

import json
from copy import deepcopy
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from nex_eos.hr_approval_effects import EosHrEffectSource
from nex_eos.hr_leave_cancellation_basis import (
    EosHrCancellationBasisResolver,
    EosHrLeaveBasisError,
    HttpHrLeaveCancellationBasisClient,
    build_hr_leave_basis_client,
    build_hr_leave_basis_resolver,
)
from nex_runtime.hr_leave_basis_contracts import (
    HrLeaveBasisQuery,
    HrLeaveBasisResult,
    HrLeaveBasisTarget,
    leave_basis_source_hash,
)
from nex_runtime.hr_leave_cancellation_contracts import CANCELLATION_SCOPE
from test_nex_eos_mybee_w80_ca00za9c_terminal_effect import (
    approve,
    effect_rows,
    setup_product,
    submit_document,
)
from test_nex_runtime_mybee_w80_ca00za9i1_cancellation_contracts import NOW
from test_nex_runtime_mybee_w80_ca00za9i2a_leave_basis_contracts import (
    facts_body,
    query_for,
    seal,
)


def consumer(handler, **updates):
    return HttpHrLeaveCancellationBasisClient(
        "http://hr.component",
        "component-token",
        transport=httpx.MockTransport(handler),
        **{"clock": lambda: NOW, **updates},
    )


def test_strict_consumer_preserves_scope_auth_header_and_no_prompt_or_reason():
    calls = []

    def respond(request):
        calls.append(request)
        assert request.headers["Authorization"] == "Bearer component-token"
        assert request.headers["Cache-Control"] == "no-store"
        assert json.loads(request.content) == query_for().model_dump(mode="json")
        return httpx.Response(200, json=facts_body())

    result = consumer(respond).resolve(query_for())
    assert result.query == query_for() and len(calls) == 1
    assert "component-token" not in repr(consumer(respond))


@pytest.mark.parametrize(
    "case",
    [
        "non-json",
        "wrong-type",
        "large",
        "altered-hash",
        "expired",
        "future",
        "query",
        "raw-json",
        "naive-clock",
    ],
)
def test_bad_wire_cannot_become_pending_or_open(case):
    def respond(request):
        if case == "non-json":
            return httpx.Response(
                200, content=b"private", headers={"content-type": "text/plain"}
            )
        if case == "raw-json":
            return httpx.Response(
                200, content=b"invalid", headers={"content-type": "application/json"}
            )
        if case == "wrong-type":
            return httpx.Response(200, json=[])
        if case == "large":
            return httpx.Response(
                200,
                content=b" " * (4 * 1024 * 1024 + 1),
                headers={"content-type": "application/json"},
            )
        body = facts_body()
        if case == "altered-hash":
            body["source_hash"] = "sha256:" + "b" * 64
        elif case == "expired":
            body["checked_at"] = (NOW - timedelta(seconds=60)).isoformat()
            body["expires_at"] = NOW.isoformat()
        elif case == "future":
            body["checked_at"] = (NOW + timedelta(seconds=1)).isoformat()
            body["expires_at"] = (NOW + timedelta(seconds=61)).isoformat()
        elif case == "query":
            body = facts_body(applied=False)
            body["query"]["employee_ref"] = "foreign"
            body["query_hash"] = HrLeaveBasisQuery.model_validate(
                body["query"]
            ).semantic_hash
            body = seal(body)
        return httpx.Response(200, json=body)

    client = consumer(respond)
    if case == "naive-clock":
        client = HttpHrLeaveCancellationBasisClient(
            client.base_url,
            client.service_token,
            transport=client.transport,
            clock=lambda: NOW.replace(tzinfo=None),
        )
    with pytest.raises(EosHrLeaveBasisError) as denied:
        client.resolve(query_for())
    assert denied.value.status_code == 502 and "private" not in denied.value.detail


@pytest.mark.parametrize(
    "status,expected",
    [
        (403, 403),
        (404, 404),
        (409, 409),
        (422, 422),
        (503, 503),
        (500, 502),
        (302, 502),
        (401, 502),
    ],
)
def test_status_mapping_is_typed_and_never_a_retry_as_open(status, expected):
    with pytest.raises(EosHrLeaveBasisError) as denied:
        consumer(
            lambda request: httpx.Response(status, json={"secret": "private"})
        ).resolve(query_for())
    assert denied.value.status_code == expected and "private" not in denied.value.detail


def test_timeout_does_not_leak_transport_or_token():
    def fail(request):
        raise httpx.ReadTimeout("private service details")

    with pytest.raises(EosHrLeaveBasisError) as denied:
        consumer(fail).resolve(query_for())
    assert denied.value.status_code == 503 and "private" not in denied.value.detail


@pytest.mark.parametrize(
    "address",
    [
        "http://hr.example",
        "https://user:secret@hr.example",
        "https://hr.example/path",
        "https://hr.example?x=1",
        "https://hr.example#x",
        "https://",
    ],
)
def test_installed_client_requires_explicit_secure_owner(address):
    with pytest.raises(ValueError):
        HttpHrLeaveCancellationBasisClient(address, "signed-token")


@pytest.mark.parametrize(
    "options",
    [
        {"service_token": ""},
        {"service_token": " token "},
        {"timeout_seconds": 0},
        {"timeout_seconds": 11},
        {"timeout_seconds": True},
    ],
)
def test_client_configuration_is_bounded(options):
    with pytest.raises(ValueError):
        HttpHrLeaveCancellationBasisClient(
            **{
                "base_url": "https://hr.example",
                "service_token": "signed-token",
                **options,
            }
        )


def test_factory_never_invents_a_default_owner_or_credential():
    assert build_hr_leave_basis_client({}) is None
    assert (
        build_hr_leave_basis_client({"NEX_HR_BASE_URL": "https://hr.example"}) is None
    )
    assert build_hr_leave_basis_client({"NEX_EOS_TO_HR_SERVICE_TOKEN": "token"}) is None
    assert (
        build_hr_leave_basis_client(
            {
                "NEX_HR_BASE_URL": "https://hr.example",
                "NEX_EOS_TO_HR_SERVICE_TOKEN": "token",
            }
        ).base_url
        == "https://hr.example"
    )


@pytest.mark.parametrize(
    "missing", ["sessions", "authorization", "endpoint", "token", "none"]
)
def test_resolver_factory_requires_owner_dependencies_and_uses_real_source(missing):
    sessions, authorization = object(), object()
    env = {
        "NEX_HR_BASE_URL": "https://hr.example",
        "NEX_EOS_TO_HR_SERVICE_TOKEN": "token",
    }
    if missing == "sessions":
        sessions = None
    elif missing == "authorization":
        authorization = None
    elif missing == "endpoint":
        env.pop("NEX_HR_BASE_URL")
    elif missing == "token":
        env.pop("NEX_EOS_TO_HR_SERVICE_TOKEN")
    result = build_hr_leave_basis_resolver(sessions, authorization, env)
    if missing == "none":
        assert isinstance(result, EosHrCancellationBasisResolver)
        assert isinstance(result._source, EosHrEffectSource)
        assert result._source._sessions is sessions
    else:
        assert result is None


@pytest.fixture
def owner():
    runtime = setup_product()
    document = submit_document(
        runtime,
        "HR.LEAVE.REQUEST",
        {
            "leave_class": "ANNUAL_LEAVE",
            "leave_dates": {"start": "2026-11-12", "end": "2026-11-12"},
            "quantity_minutes": "300",
        },
    )
    approve(runtime, document)
    runtime.auth.overrides["scopes"] = [CANCELLATION_SCOPE]
    calls = []

    def respond(request):
        calls.append(request)
        query = HrLeaveBasisQuery.model_validate_json(request.content)
        provisional = HrLeaveBasisResult.model_construct(
            query=query,
            query_hash=query.semantic_hash,
            checked_at=original.decided_at,
            expires_at=original.decided_at + timedelta(seconds=60),
            targets=tuple(
                HrLeaveBasisTarget(selector=item, application_state="PENDING")
                for item in query.targets
            ),
            entitlement=None,
            months=(),
        ).model_dump(mode="json", warnings=False)
        provisional["source_hash"] = leave_basis_source_hash(provisional)
        return httpx.Response(200, json=provisional)

    source = EosHrEffectSource(runtime.sessions)
    event = effect_rows(runtime)[0]
    original = source.get(
        tenant_id=event["tenant_id"], effect_id=event["business_operation_id"]
    ).authority
    request = {
        "original_document_id": str(original.document_id),
        "original_document_revision": original.document_revision,
        "original_document_content_hash": original.document_content_hash,
        "targets": [
            {"original_effect_id": str(original.effect_id), "quantity_minutes": 100}
        ],
        "reason": "private cancellation reason",
    }
    resolver = EosHrCancellationBasisResolver(
        runtime.sessions,
        runtime.auth,
        source,
        consumer(respond, clock=lambda: original.decided_at),
        clock=lambda: original.decided_at,
    )
    try:
        yield SimpleNamespace(
            runtime=runtime,
            resolver=resolver,
            request=request,
            original=original,
            calls=calls,
        )
    finally:
        runtime.sessions.kw["bind"].dispose()


def test_owner_derives_scope_and_checks_current_authority_before_hr_read(owner):
    result = owner.resolver.resolve(
        tenant_id=owner.original.tenant_id,
        actor_subject_id=owner.original.employee_ref,
        request=owner.request,
    )
    assert result.query.employee_ref == owner.original.employee_ref
    assert result.query.company_id == owner.original.company_id
    assert "reason" not in owner.calls[0].content.decode()


def test_user_revoked_during_owner_read_is_denied_before_return(owner):
    previous = owner.resolver._client.transport

    def revoked(request):
        response = previous.handle_request(request)
        owner.runtime.auth.active = False
        return response

    owner.resolver._client = replace(
        owner.resolver._client, transport=httpx.MockTransport(revoked)
    )
    with pytest.raises(EosHrLeaveBasisError) as denied:
        owner.resolver.resolve(
            tenant_id=owner.original.tenant_id,
            actor_subject_id=owner.original.employee_ref,
            request=owner.request,
        )
    assert denied.value.status_code == 403 and len(owner.calls) == 1


@pytest.mark.parametrize(
    "case",
    [
        "inactive",
        "revoked",
        "unavailable",
        "malformed",
        "scope",
        "revision",
        "foreign-doc",
        "employee-mapping",
        "company",
    ],
)
def test_owner_refuses_before_any_hr_read(owner, monkeypatch, case):
    auth = owner.runtime.auth
    request = deepcopy(owner.request)
    if case == "inactive":
        auth.active = False
    elif case == "revoked":
        auth.denied = True
    elif case == "unavailable":
        auth.unavailable = True
    elif case == "malformed":
        auth.non_mapping = True
    elif case == "scope":
        auth.overrides["scopes"] = []
    elif case == "revision":
        auth.overrides["revision_hash"] = "invalid"
    elif case == "foreign-doc":
        request["original_document_id"] = str(uuid4())
    elif case == "employee-mapping":
        monkeypatch.setattr(
            "nex_eos.hr_leave_cancellation_basis.SqlAlchemyEosEmployeeDirectoryRepository.get_profile",
            lambda *a, **kw: None,
        )
    elif case == "company":
        monkeypatch.setattr(
            "nex_eos.hr_leave_cancellation_basis.SqlAlchemyEosLegalEntityRepository.get_legal_entity",
            lambda *a, **kw: None,
        )
    with pytest.raises(EosHrLeaveBasisError):
        owner.resolver.resolve(
            tenant_id=owner.original.tenant_id,
            actor_subject_id=owner.original.employee_ref,
            request=request,
        )
    assert not owner.calls
