# W80-CA00W-A.3 OA Historical Entitlement Evidence Resolver

**Status:** CLOSED

**Date:** 2026-12-16

## Scope

This Slice admits the existing durable OA Project entitlement inbox as
historical authorization evidence. It does not copy EOS history into a new OA
table and does not reinterpret mutable `oa_project_grant` rows as history.

## Delivered

- Added a PostgreSQL-backed OA historical evidence repository over
  `oa_project_entitlement_inbox`.
- Selects the latest admitted complete snapshot at or before the requested
  point in time.
- Revalidates snapshot payload hash, source version, Project identity/status,
  complete member set, role values, inbox state, and timestamp.
- Revalidates EOS point evidence hash, tenant/subject/time binding, interval
  completeness, and role.
- Returns hash-bound typed outcomes:
  - `ALIGNED` and `ALIGNED_NOT_MEMBER`;
  - `MISSING_EOS_EVIDENCE` and `MISSING_OA_EVIDENCE`;
  - `INCOMPLETE_EOS_EVIDENCE` and `INCOMPLETE_OA_EVIDENCE`;
  - `STALE_OA_EVIDENCE`; and
  - `DIVERGENT_EVIDENCE`.
- Preserves `oa_project_grant` as the current projection and adds no migration,
  process, worker, queue, API route, or provider dependency.

## Verification

- Focused resolver tests: `29 passed`.
- New resolver module: statement `100%`, branch `100%`.
- Existing EOS/OA entitlement lifecycle and sync regression:
  `99 passed, 2 skipped`.
- OA Slice Gate: `1400 passed, 15 skipped`; statement `96.47%`, branch
  `94.75%`.

## Decision

OA now has a fail-closed, source-backed temporal evidence resolver without a
second history SoR. The next Slice is `W80-CA00W-A.4`, which combines this
evidence with fresh current subject, Tenant, scope, and privacy authority to
issue historical-read authorization decisions.
