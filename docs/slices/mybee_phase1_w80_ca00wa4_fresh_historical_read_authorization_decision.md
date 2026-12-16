# W80-CA00W-A.4 Fresh Historical-Read Authorization Decision

**Status:** CLOSED

**Date:** 2026-12-16

## Scope

This Slice adds the server-only `HISTORICAL_SELF` authorization decision that
combines fresh current OA authority with immutable EOS membership evidence and
the admitted OA entitlement snapshot history. It does not let a browser, model,
or caller manufacture temporal authority and it does not add a process, worker,
queue, or database migration.

## Delivered

- Added the protected internal route
  `POST /internal/v1/auth/project-historical-decisions`.
- Rechecks the current subject/Tenant effective authorization and current read
  scope before resolving historical evidence.
- Admits only `project:project:read` and `project:pnl:read` in
  `HISTORICAL_SELF`; every historical WRITE and future timestamp fails closed.
- Combines the EOS point evidence from W80-CA00W-A.2 with the OA snapshot
  evidence resolver from W80-CA00W-A.3.
- Issues a deterministic hash-bound receipt containing the proven interval,
  source version, OA snapshot reference, and current authorization revision.
- Binds P&L reads to `project-pnl-privacy.v1`. OA does not disclose amounts;
  the EOS P&L privacy and difference-attack guard remains mandatory before data
  release.
- Added memory/PostgreSQL runtime repository selection so installed OA and
  focused in-memory profiles share the same resolver contract.

## Denial Semantics

- current subject or Tenant inactive;
- current Project/P&L read scope missing;
- future timestamp or historical WRITE;
- missing, incomplete, stale, or divergent EOS/OA evidence;
- point outside a proven membership interval; and
- malformed or cross-bound evidence.

Denied decisions return bounded reason codes and do not expose raw snapshots,
tokens, prompts, plans, or P&L values.

## Verification

- Focused W80-CA00W-A.3/A.4 suite: `62 passed`.
- New history and authorization modules: statement `100%`, branch `100%`.
- Existing Project entitlement lifecycle/sync regression:
  `175 passed, 3 skipped`.
- OA Slice Gate: `1433 passed, 15 skipped`; statement `96.52%`, branch
  `94.83%`.
- Ruff formatting and static checks: passed.

## Decision

Fresh current authority and immutable historical evidence are now separate and
both mandatory. W80-CA00W-A.5 may perform the actual EOS/OA PostgreSQL denial,
restart, replay, concurrency, ACK-loss, and zero-residue gate before Stage B.
