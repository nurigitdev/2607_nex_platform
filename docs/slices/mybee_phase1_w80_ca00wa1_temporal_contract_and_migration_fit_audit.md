# W80-CA00W-A.1 Temporal Contract And Migration-Fit Audit

**Status:** CLOSED

**Date:** 2026-12-16

## Scope

This Slice freezes the temporal membership, historical evidence, and fresh
authorization contracts before any database or runtime change. It audits the
actual EOS/OA migration heads, current membership/grant projections, immutable
entitlement snapshots, Project lifecycle evidence, and product retention
paths.

It adds no migration, NSL source, Web route, process, worker, queue, or remote
provider dependency.

## Source-Backed Decisions

- EOS migration head is `2576_eos_direct_consent_authority_role`.
- OA migration head is `2560_oa_administrative_session_authority`.
- `eos_project_member` remains the current membership projection.
- Reactivation overwrites its prior interval, so an additive EOS immutable
  history migration is required in `W80-CA00W-A.2`.
- `oa_project_grant` remains the current authorization projection.
- `oa_project_entitlement_inbox` contains hash-bound, versioned, complete
  Project member snapshots and is admitted as historical evidence.
- `PROJECT_LIFECYCLE_CHANGED` events are hash-bound and Project-versioned.
- No product source under `services/`, `scripts/`, or `database/` deletes or
  truncates the admitted OA inbox or EOS outbox evidence.
- Existing OA and lifecycle evidence is reusable only while the no-cleanup
  retention contract remains enforced by the drift audit.

## Delivered

- Added the machine-readable temporal foundation contract at
  `domains/mybee/config/project_history/w80_ca00wa_temporal_foundation.v1.json`.
- Added a source/migration/retention drift audit at
  `scripts/quality/run_mybee_w80_ca00wa1_temporal_contract_audit.py`.
- Added top-level AE-owned focused tests so the audit participates in the
  ordinary Slice Gate.

## Verification

```text
mybee_w80_ca00wa1_temporal_contract_audit=pass eos_head=2576_eos_direct_consent_authority_role oa_head=2560_oa_administrative_session_authority issues=0
```

Focused tests verify exact migration heads, source-backed projection and
snapshot contracts, forbidden model/browser authority, retention drift
detection, and stable evidence output.

## Decision

The OA inbox and EOS lifecycle outbox are admitted for historical evidence
reuse under the frozen no-cleanup contract. No additional OA or lifecycle
history table is required by the current source baseline. The next Slice is
`W80-CA00W-A.2`, which adds EOS immutable membership history and backfill.
