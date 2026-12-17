# NeX MyBee W80-CA00W-B.9A Project-Inception Partial-Period P&L Authorization Reconciliation v1.0

## 1. Status And Purpose

- State: COMPLETE
- Parent: `W80-CA00W-B.9`
- Owner service: NeX-EOS
- Authority service: NeX-OA
- New DB migration, queue, worker, process, or public API: none

The installed W80-CA00W-B.9 journey found that a Project approved after an
AccountingPeriod began could never authorize its first-period P&L. The original
full-period rule required membership before the Project existed. This amendment
reconciles that impossible interval without weakening historical membership,
fresh OA authority, privacy, or difference-attack protection.

## 2. Canonical Authorization Interval

For each Project and AccountingPeriod, EOS determines:

```text
project_attributable_interval =
    AccountingPeriod
    INTERSECT
    authoritative Project lifecycle in ACTIVE, INACTIVE, or CLOSING state
```

The requester must have continuous, complete Project membership over the whole
`project_attributable_interval`. Membership beginning after that interval starts
does not authorize the aggregate. A Project that already existed at period start
therefore retains the original full-AccountingPeriod requirement.

`CLOSED` is a terminal boundary and is not an attributable state. A Project
closed during a period can authorize only the interval before the close event.
Discontinuous or incomplete lifecycle evidence fails closed.

## 3. Authoritative Evidence

1. Lifecycle boundaries come only from hash-verified
   `PROJECT_LIFECYCLE_CHANGED` EOS outbox evidence.
2. Planned `start_date`, current Project status, client input, and inferred
   creation time never establish historical P&L authority.
3. Membership boundaries come from the append-only EOS Project-membership
   history admitted by W80-CA00W-A.
4. OA still performs a fresh historical decision using the point evidence at the
   beginning of the attributable interval and current subject/Tenant/read scope.
5. Lifecycle evidence hash, membership-range evidence hash, and effective
   interval bounds are bound into an authorization-interval hash and then into
   the public query hash.

## 4. LIST And GET Behavior

- `FINANCE.PROJECT_PNL.LIST` omits Project-period candidates whose membership
  does not completely cover the attributable interval.
- `FINANCE.PROJECT_PNL.GET` returns
  `PNL_PERIOD_NOT_FULLY_AUTHORIZED` for the same partial-membership condition.
- Missing or incomplete lifecycle evidence is not replaced with current state;
  exact GET fails retryably and LIST does not expose an unproven candidate.
- The READ path never refreshes, rebuilds, or mutates a P&L projection.
- Existing payroll privacy, difference-attack, stale-projection, cursor,
  cross-Tenant, and projection-version guards remain unchanged.

## 5. Compatibility And Productization

This amendment changes only the historical authorization interval used by the
existing EOS temporal P&L owner handler. It reuses the current AccountingPeriod,
Project lifecycle outbox, membership history, OA historical decision, and P&L
privacy structures. No scenario-specific Project, date, Tenant, member, fixture,
or fallback authority is admitted.

The amendment takes precedence over W80-CA00W-B v1.0 only where that document
requires membership over time before a Project's authoritative activated
lifecycle. All other W80-CA00W-B contracts remain in force.

## 6. Acceptance

The Slice closes only when all of the following pass:

1. Project active before period start requires full-period membership.
2. Project activated mid-period admits an initial member from activation time.
3. A member joining after activation is denied for that aggregate.
4. A mid-period close truncates the attributable interval deterministically.
5. Incomplete, malformed, discontinuous, or drifted lifecycle evidence fails
   closed.
6. Authorization query hash changes when lifecycle or membership evidence
   changes.
7. Existing temporal P&L unit, API, privacy, cursor, and denial regression pass.
8. Actual EOS/OA PostgreSQL and installed DGX-backed W80-CA00W-B.9 P&L detail
   journey pass with restart/replay and zero residue.

## 7. As-Built Closure

The implementation and protected acceptance are recorded in:

[`docs/slices/mybee_phase1_w80_ca00wb9a_project_inception_partial_period_pnl_authorization.md`](../../slices/mybee_phase1_w80_ca00wb9a_project_inception_partial_period_pnl_authorization.md)

