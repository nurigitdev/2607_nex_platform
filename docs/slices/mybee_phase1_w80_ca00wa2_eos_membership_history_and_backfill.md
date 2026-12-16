# W80-CA00W-A.2 EOS Immutable Membership History And Backfill

**Status:** CLOSED

**Date:** 2026-12-16

## Scope

This Slice adds EOS-owned, append-only Project membership history while
preserving `eos_project_member` as the current-state projection. The same EOS
transaction now records membership creation, role change, removal, and
reactivation events. No API, NSL source, worker, process, queue, or remote
provider was added.

## Delivered

- Added migration `2577_eos_project_membership_history` with:
  - one immutable event row per membership source version;
  - subject/Project temporal indexes;
  - DB-level `UPDATE`/`DELETE` rejection;
  - deterministic `BASELINE_ACTIVE` or `BASELINE_REMOVED` backfill.
- Added hash-bound `ADDED`, `ROLE_CHANGED`, `REMOVED`, and `REACTIVATED`
  events in the existing membership transaction boundary.
- Preserved no-op replay without producing duplicate history.
- Marked reconstructable baselines `COMPLETE_FROM_FOUNDATION` and older
  overwritten timelines `PARTIAL_PRE_FOUNDATION`; no historical interval is
  guessed.
- Added a reusable repository for event inventory and idempotent legacy
  backfill.
- Added point-in-time and range evidence resolvers that reconstruct role
  changes and membership intervals using half-open semantics, with typed
  `FOUND`, `OUTSIDE_MEMBERSHIP`, and `MISSING_EVIDENCE` outcomes.
- Made the W80-CA00W-A.1 baseline audit forward-compatible with admitted
  additive migrations while retaining its exact 2576 entry baseline.

## Verification

- Focused history contract: `12 passed`; the new history module reports
  statement and branch coverage of `100%`.
- Focused history/lifecycle/audit regression: `24 passed`.
- Extended membership, entitlement, assignment, and WorkCode regression:
  `91 passed, 3 skipped`.
- Actual `nex_eos_test` migration applied through the canonical runner.
- Protected PostgreSQL smoke verifies migration receipt, complete baseline
  coverage, hash/origin validity, installed trigger, and SQLSTATE `55000`
  immutable-update rejection.
- EOS Slice Gate: `3283 passed, 89 skipped`; statement `96.72%`, branch
  `94.47%`.

## Decision

EOS current membership writes and immutable history are now transactionally
coupled. Pre-foundation uncertainty remains explicit and fail-closed. The next
Slice is `W80-CA00W-A.3`, which resolves OA historical entitlement evidence
from admitted immutable snapshots without treating the mutable grant table as
history.
