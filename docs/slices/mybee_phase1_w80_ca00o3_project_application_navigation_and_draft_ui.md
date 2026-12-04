# W80-CA00O.3 Project Application Navigation and Draft UI

## Status

- Slice: `W80-CA00O.3`
- Status: `IMPLEMENTED_AND_VERIFIED`
- Date: `2026-12-04`
- Database migration: none
- Remote provider: not required

## Implementation

The authenticated AE Web shell now owns separate `Project > My Projects` and
`Project > Project Applications` entries. The new application page uses only
the same-origin AE facade introduced by `W80-CA00O.2`; it never calls an EOS
internal route or supplies Tenant and applicant identity from browser input.

The DRAFT editor provides:

- session-derived, read-only applicant identity;
- independent Project Owner and Project Manager accounts;
- active NVT Project selection using display code and name;
- purpose, date, currency, and multiple initial-member inputs;
- exact-version revise and submit commands; and
- user-facing validation and dependency failures.

The page stops after explicit submission. It does not request committee
approval or synthesize an ACTIVE Project. Those responsibilities remain in
`W80-CA00O.4` and `.5`.

## Reference Boundary

The AE facade adds a bounded, session-scoped NVT reference projection. It
accepts only EOS `ACTIVE` entries and strips Tenant, request hash, and other
authority metadata before returning code, name, and the opaque command
reference needed for create/revise operations.

Raw Project, NVT, and company UUIDs are not rendered as user-facing identity.
There is not yet a canonical user-facing company catalog selector in the
installed product, so this Slice does not invent one or accept an arbitrary
company UUID from the browser. The optional company authority remains absent
until a typed code-backed selector is admitted.

## Verification

AE Project application facade and reference projection:

```text
14 passed
```

Focused React UI, client, navigation, and shell regression:

```text
4 files passed
27 tests passed
```

Complete React regression:

```text
48 files passed
224 tests passed
```

Legacy Web regression:

```text
69 suites passed
430 tests passed
```

Additional gates:

```text
TypeScript typecheck: PASS
Vite production build: PASS
contract/schema/OpenAPI validation: PASS
MyBee compatibility lock: PASS
```

The known non-blocking Vite bundle-size and module-directive warnings remain
unchanged. The latest full AE coverage gate from `W80-CA00O.2` remains the
coverage baseline at statement `96.35%` and branch `94.34%`; this Slice adds
focused branch tests and no persistence or runtime worker path.

## Preserved Boundaries

- EOS remains the Project application SoR.
- OA session authority remains the source of applicant and Tenant identity.
- Internal UUIDs remain command references, not visible business identity.
- Direct ACTIVE Project creation and approval-side effects remain absent.
- No parallel application table, queue, or browser-side authority source was
  introduced.

## Handoff

`W80-CA00O.3` is closed. `W80-CA00O.4` may connect explicit approval request,
sequential committee review, and mandatory rejection reason to the existing
approval inbox.
