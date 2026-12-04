# W80-CA00O.4 Committee Approval and Rejection UX

## Status

- Slice: `W80-CA00O.4`
- Status: `IMPLEMENTED_AND_VERIFIED`
- Date: `2026-12-04`
- Database migration: none
- Remote provider: not required
- Protected PostgreSQL/Playwright acceptance: deferred to `W80-CA00O.8`

## Product Boundary

Project application approval now reuses the installed EOS/WC
`BUSINESS_FORMAL` approval runtime. No Project-specific queue, approval table,
or browser-owned authority source was added.

The browser submits a version-checked Project application and requests
approval through the AE same-origin facade. The browser does not select or
transmit an approval-policy UUID. EOS resolves exactly one current, active,
unscoped `PROJECT_APPLICATION` policy for the Tenant and fails closed when no
policy or multiple policies match. An explicit policy identifier remains an
optional internal compatibility override, including exact replay of older
requests.

## User-Facing Projection

The WC work item and AE approval projection now expose a typed Project
application summary containing:

- Project request code and name;
- purpose, applicant, owner, and Project Manager;
- current committee stage; and
- a user-facing `Project application approval` title.

Sequential-stage visibility, requester-excluded SoD, fresh authority checks,
mandatory rejection reason, stale-stage rejection, replay, and terminal
rejection continue to be enforced by the existing WC approval service. The
Project application screen performs submit and approval request as separate
commands; a submitted application presents an exact retry action when the
second command is interrupted.

## Contract Reconciliation

The AE and EOS OpenAPI contracts now describe `approval_policy_id` as an
optional compatibility field. The resulting EOS OpenAPI digest was propagated
through the admitted W70 D04/D12 manifests, immutable bundle locks, product
capability registry, MyBee platform lock, and foundation-gate receipt.

## Verification

Focused EOS, AE, WC, and projection regression:

```text
133 passed, 1 skipped
```

Focused React client and Project application UI:

```text
3 files passed
25 tests passed
```

Complete React regression and production build:

```text
48 files passed
224 tests passed
Vite production build: PASS
```

Service Slice Gates:

```text
EOS: 2754 passed, 78 skipped; statement 96.62%; branch 94.49%; 5/5 gates
WC:   764 passed, 27 skipped; statement 97.36%; branch 94.52%; 5/5 gates
AE:   7361 passed, 57 skipped; statement 96.42%; branch 94.34%; 6/6 gates
```

Additional gates:

```text
ruff check and format: PASS
schema/example/OpenAPI validation: PASS
W70 product capability registry check: PASS
W70 S8-01 foundation gate check: PASS
MyBee compatibility lock: PASS
```

The known non-blocking Vite bundle-size and third-party module-directive
warnings are unchanged.

## Preserved Boundaries

- EOS remains the Project application and approval-policy authority.
- WC remains the committee workflow and approval-decision authority.
- OA remains the principal and effective-authorization authority.
- The browser cannot choose Tenant, requester, approval policy, or approval
  stage.
- Rejection remains terminal for the same Project application.
- ACTIVE Project creation, entitlement synchronization, and PA readiness remain
  in `W80-CA00O.5`.

## Handoff

`W80-CA00O.4` is closed. `W80-CA00O.5` may now project the final approved
Project code and require both OA entitlement and AE Project Agent
synchronization before downstream Project-scoped work becomes ready.
