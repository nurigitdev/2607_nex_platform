from __future__ import annotations

import copy

from nex_eos.organization_result_projection import (
    organization_result_projection_hash,
)


def _current_result() -> dict[str, object]:
    return {
        "operation_id": "PROJECT.PROJECT.LIST",
        "selector": {
            "mode": "CURRENT",
            "range_start": "2026-12-20T09:00:00Z",
            "range_end": "2026-12-20T09:00:00Z",
        },
        "organization_scope": {
            "organization_id": "org-research",
            "receipt_hash": "sha256:" + "a" * 64,
            "selector": {
                "roster_time_mode": "CURRENT",
                "observation_time": "2026-12-20T09:00:00Z",
            },
        },
        "items": [
            {
                "project_code": "VO00D260001",
                "project_name": "Voice Platform",
                "authorized_as_of": "2026-12-20T09:00:00Z",
                "organization_project_evidence_hash": "sha256:" + "e" * 64,
            }
        ],
        "next_cursor": "cursor:first",
        "authority": {
            "fresh": True,
            "organization_scope_receipt_hash": "sha256:" + "b" * 64,
            "decided_at": "2026-12-20T09:00:00Z",
        },
    }


def test_current_projection_hash_ignores_short_lived_authority_and_time_fields() -> None:
    first = _current_result()
    replay = copy.deepcopy(first)
    replay["selector"]["range_start"] = "2026-12-20T09:01:00Z"
    replay["selector"]["range_end"] = "2026-12-20T09:01:00Z"
    replay["selector"]["status_filter"] = ["ACTIVE", "CLOSING"]
    replay["organization_scope"]["receipt_hash"] = "sha256:" + "c" * 64
    replay["organization_scope"]["selector"]["observation_time"] = (
        "2026-12-20T09:01:00Z"
    )
    replay["items"][0]["authorized_as_of"] = "2026-12-20T09:01:00Z"
    replay["items"][0]["organization_project_evidence_hash"] = (
        "sha256:" + "f" * 64
    )
    replay["next_cursor"] = "cursor:reissued"
    replay["authority"]["organization_scope_receipt_hash"] = (
        "sha256:" + "d" * 64
    )
    replay["authority"]["decided_at"] = "2026-12-20T09:01:00Z"

    assert organization_result_projection_hash(first) == (
        organization_result_projection_hash(replay)
    )


def test_projection_hash_changes_when_business_result_changes() -> None:
    first = _current_result()
    changed = copy.deepcopy(first)
    changed["items"][0]["project_name"] = "Changed Project"

    assert organization_result_projection_hash(first) != (
        organization_result_projection_hash(changed)
    )
