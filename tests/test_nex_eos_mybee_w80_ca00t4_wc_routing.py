from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from nex_eos import (
    ApprovalLineWcRoutingRequest,
    EosApprovalLineWcError,
    EosApprovalLineWcRouter,
    deterministic_approval_line_work_item_id,
)
from nex_wc.approvals import (
    ApprovalWorkItemService,
    InMemoryApprovalWorkItemRepository,
)

TENANT = "tenant-ca00t4"
REVISION_ID = "ca00a004-0000-4000-8000-000000000001"
OPERATION_ID = "ca00a004-0000-4000-8000-000000000002"
NOW = datetime(2026, 12, 13, 8, 0, tzinfo=UTC)
HASH_A = "sha256:" + "a" * 64
HASH_B = "sha256:" + "b" * 64
HASH_C = "sha256:" + "c" * 64


class _RevisionSource:
    def __init__(self):
        self.value = {
            "tenant_id": TENANT,
            "line_revision_id": REVISION_ID,
            "requester_subject_id": "requester",
            "semantic_hash": HASH_A,
            "entries": [
                {
                    "line_type": "APPROVAL",
                    "line_order": 1,
                    "execution_order": 1,
                    "routing_mode": "ORGANIZATION_LADDER",
                    "position_type": "TEAM_LEAD",
                    "principal_ref": "team-lead",
                    "authority_role": None,
                    "authority_hash": HASH_B,
                },
                {
                    "line_type": "CONSENT",
                    "line_order": 1,
                    "execution_order": 2,
                    "routing_mode": "DIRECT_PRINCIPAL",
                    "position_type": None,
                    "principal_ref": "finance-direct",
                    "authority_role": "finance_approver",
                    "authority_hash": HASH_C,
                },
                {
                    "line_type": "CONSENT",
                    "line_order": 2,
                    "execution_order": 3,
                    "routing_mode": "AUTHORITY_ROLE",
                    "position_type": None,
                    "principal_ref": None,
                    "authority_role": "legal_reviewer",
                    "authority_hash": HASH_B,
                },
                {
                    "line_type": "REFERENCE",
                    "line_order": 1,
                    "execution_order": None,
                    "routing_mode": "REFERENCE",
                    "position_type": None,
                    "principal_ref": "observer",
                    "authority_role": None,
                    "authority_hash": HASH_C,
                },
            ],
        }

    def get(self, **_kwargs):
        return self.value


class _Progress:
    def __init__(self, order=1, state="PENDING"):
        self.order = order
        self.state = state

    def load_progress(self, **_kwargs):
        return {
            "state": self.state,
            "active_execution_order": self.order,
            "line_revision_hash": HASH_A,
        }


class _WcClient:
    def __init__(self):
        self.repository = InMemoryApprovalWorkItemRepository()
        self.service = ApprovalWorkItemService(self.repository)

    def create_or_get(self, work_item):
        return self.service.create_or_get(work_item)


def _request(**overrides):
    values = {
        "tenant_id": TENANT,
        "line_revision_id": REVISION_ID,
        "business_operation_id": OPERATION_ID,
        "protected_request_ref": "eos.proposal:proposal-ca00t4",
        "title": "Review business proposal",
        "display_safe_summary": {"document": "proposal-ca00t4"},
        "target_org_scope_ref": "org-ca00t4",
        "target_project_scope_ref": "project-ca00t4",
        "created_at": NOW,
    }
    values.update(overrides)
    return ApprovalLineWcRoutingRequest(**values)


def _router(progress=None, revision=None, wc_client=None):
    return EosApprovalLineWcRouter(
        line_revisions=revision or _RevisionSource(),
        progress=progress or _Progress(),
        wc_client=wc_client or _WcClient(),
    )


def test_ca00t4_routes_only_active_blocking_gate_and_nonblocking_reference() -> None:
    client = _WcClient()
    routed = _router(wc_client=client).route(_request())

    gate = routed["active_gate"]["work_item"]
    reference = routed["references"][0]["work_item"]
    assert gate["routing_mode"] == "LEGACY_TARGETS"
    assert gate["target_approver_ref"] == "team-lead"
    assert reference["routing_mode"] == "REFERENCE"
    assert reference["target_approver_ref"] == "observer"
    assert reference["required_authority_role_ref"] is None
    assert len(client.repository._records) == 2

    replay = _router(wc_client=client).route(_request())
    assert replay["active_gate"]["created"] is False
    assert replay["references"][0]["created"] is False
    assert len(client.repository._records) == 2


@pytest.mark.parametrize(
    "order,expected_mode,expected_target,expected_role",
    (
        (2, "DIRECT_PRINCIPAL", "finance-direct", "finance_approver"),
        (3, "AUTHORITY_ROLE_POOL", None, "legal_reviewer"),
    ),
)
def test_ca00t4_maps_direct_and_role_pool_consent_without_fixture_values(
    order, expected_mode, expected_target, expected_role
) -> None:
    routed = _router(progress=_Progress(order=order)).route(_request())
    gate = routed["active_gate"]["work_item"]

    assert gate["routing_mode"] == expected_mode
    assert gate["target_approver_ref"] == expected_target
    assert gate["required_authority_role_ref"] == expected_role


def test_ca00t4_terminal_progress_keeps_reference_delivery_nonblocking() -> None:
    routed = _router(progress=_Progress(order=None, state="APPROVED")).route(_request())

    assert routed["active_gate"] is None
    assert len(routed["references"]) == 1


def test_ca00t4_reference_only_route_does_not_require_blocking_progress() -> None:
    client = _WcClient()
    router = EosApprovalLineWcRouter(
        line_revisions=_RevisionSource(),
        progress=None,
        wc_client=client,
    )

    routed = router.route_references(_request())
    replay = router.route_references(_request())

    assert routed["schema_version"] == "eos_approval_line_wc_reference_route.v1"
    assert len(routed["references"]) == 1
    assert routed["references"][0]["created"] is True
    assert replay["references"][0]["created"] is False
    assert len(client.repository._records) == 1


@pytest.mark.parametrize(
    "mutate,expected_status",
    (
        (lambda revision, progress: setattr(revision, "value", None), 404),
        (
            lambda revision, progress: progress.__dict__.update(order=9),
            409,
        ),
        (
            lambda revision, progress: progress.__dict__.update(state="UNKNOWN"),
            409,
        ),
        (
            lambda revision, progress: revision.value.update(tenant_id="other"),
            409,
        ),
    ),
)
def test_ca00t4_lineage_and_progress_fail_closed(mutate, expected_status) -> None:
    revision = _RevisionSource()
    progress = _Progress()
    mutate(revision, progress)

    with pytest.raises(EosApprovalLineWcError) as caught:
        _router(progress=progress, revision=revision).route(_request())

    assert caught.value.status_code == expected_status


def test_ca00t4_wc_ack_loss_replay_and_response_drift_fail_closed() -> None:
    class _DriftClient:
        def create_or_get(self, work_item):
            return {"work_item": {**work_item, "source_ref": "wrong"}, "created": False}

    with pytest.raises(EosApprovalLineWcError) as caught:
        _router(wc_client=_DriftClient()).route(_request())

    assert caught.value.status_code == 503


@pytest.mark.parametrize(
    "source_name,exception,expected_detail",
    (
        ("revision", RuntimeError("db down"), "revision persistence"),
        ("progress", RuntimeError("db down"), "progress is unavailable"),
        ("wc", RuntimeError("network down"), "delivery is unavailable"),
    ),
)
def test_ca00t4_dependency_failures_are_retryable(
    source_name, exception, expected_detail
) -> None:
    class _BrokenRevision(_RevisionSource):
        def get(self, **_kwargs):
            raise exception

    class _BrokenProgress(_Progress):
        def load_progress(self, **_kwargs):
            raise exception

    class _BrokenWc:
        def create_or_get(self, _work_item):
            raise exception

    with pytest.raises(EosApprovalLineWcError) as caught:
        _router(
            revision=_BrokenRevision() if source_name == "revision" else None,
            progress=_BrokenProgress() if source_name == "progress" else None,
            wc_client=_BrokenWc() if source_name == "wc" else None,
        ).route(_request())

    assert caught.value.status_code == 503
    assert caught.value.retryable is True
    assert expected_detail in caught.value.detail


def test_ca00t4_typed_dependency_error_is_not_rewritten() -> None:
    expected = EosApprovalLineWcError("typed", "typed failure", status_code=409)

    class _TypedProgress(_Progress):
        def load_progress(self, **_kwargs):
            raise expected

    with pytest.raises(EosApprovalLineWcError) as caught:
        _router(progress=_TypedProgress()).route(_request())

    assert caught.value is expected


@pytest.mark.parametrize(
    "response",
    (
        None,
        {},
        {"work_item": {}, "created": "yes"},
    ),
)
def test_ca00t4_malformed_wc_ack_fails_closed(response) -> None:
    class _MalformedWc:
        def create_or_get(self, _work_item):
            return response

    with pytest.raises(EosApprovalLineWcError) as caught:
        _router(wc_client=_MalformedWc()).route(_request())

    assert caught.value.status_code == 503
    assert "malformed" in caught.value.detail


@pytest.mark.parametrize(
    "overrides,detail",
    (
        ({"line_revision_id": "not-a-uuid"}, "must be a UUID"),
        ({"tenant_id": "tenant with spaces"}, "scoped identity"),
        ({"title": ""}, "1..300"),
        ({"created_at": NOW.replace(tzinfo=None)}, "timezone-aware"),
        (
            {"expires_at": NOW - timedelta(seconds=1)},
            "expires_at must follow",
        ),
        ({"display_safe_summary": "not-an-object"}, "must be an object"),
        ({"display_safe_summary": {"value": "x" * 2001}}, "exceeds 2000"),
    ),
)
def test_ca00t4_request_contract_rejects_malformed_input(overrides, detail) -> None:
    with pytest.raises(EosApprovalLineWcError) as caught:
        _router().route(_request(**overrides))

    assert caught.value.status_code == 422
    assert detail in caught.value.detail


@pytest.mark.parametrize(
    "mutation,detail",
    (
        (lambda value: value.update(line_revision_id=OPERATION_ID), "identity"),
        (lambda value: value.update(semantic_hash="bad"), "semantic_hash"),
        (lambda value: value.update(entries="bad"), "entries are malformed"),
        (lambda value: value.update(entries=[]), "has no entries"),
        (lambda value: value.update(entries=["bad"]), "entry is malformed"),
        (
            lambda value: value.update(
                entries=[
                    {
                        "line_type": "UNKNOWN",
                        "line_order": 1,
                        "execution_order": 1,
                        "routing_mode": "UNKNOWN",
                        "principal_ref": "person",
                        "authority_role": None,
                        "position_type": None,
                        "authority_hash": HASH_B,
                    }
                ]
            ),
            "entry routing is malformed",
        ),
    ),
)
def test_ca00t4_frozen_revision_contract_rejects_drift(mutation, detail) -> None:
    revision = _RevisionSource()
    mutation(revision.value)

    with pytest.raises(EosApprovalLineWcError) as caught:
        _router(revision=revision).route(_request())

    assert caught.value.status_code == 409
    assert detail in caught.value.detail


@pytest.mark.parametrize(
    "progress,detail",
    (
        (
            {
                "state": "PENDING",
                "active_execution_order": 1,
                "line_revision_hash": HASH_B,
            },
            "revision hash",
        ),
        (
            {
                "state": "APPROVED",
                "active_execution_order": 1,
                "line_revision_hash": HASH_A,
            },
            "state is malformed",
        ),
        (
            {
                "state": "PENDING",
                "active_execution_order": True,
                "line_revision_hash": HASH_A,
            },
            "positive integer",
        ),
    ),
)
def test_ca00t4_progress_contract_rejects_drift(progress, detail) -> None:
    class _DriftProgress:
        def load_progress(self, **_kwargs):
            return progress

    with pytest.raises(EosApprovalLineWcError) as caught:
        _router(progress=_DriftProgress()).route(_request())

    assert caught.value.status_code == 409
    assert detail in caught.value.detail


def test_ca00t4_work_item_identity_is_deterministic_and_entry_scoped() -> None:
    first = deterministic_approval_line_work_item_id(
        tenant_id=TENANT,
        line_revision_id=REVISION_ID,
        line_type="APPROVAL",
        line_order=1,
    )
    replay = deterministic_approval_line_work_item_id(
        tenant_id=TENANT,
        line_revision_id=REVISION_ID,
        line_type="APPROVAL",
        line_order=1,
    )
    different = deterministic_approval_line_work_item_id(
        tenant_id=TENANT,
        line_revision_id=REVISION_ID,
        line_type="REFERENCE",
        line_order=1,
    )

    assert first == replay
    assert first != different
