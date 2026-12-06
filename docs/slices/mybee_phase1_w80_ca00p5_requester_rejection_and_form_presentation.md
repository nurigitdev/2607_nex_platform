# W80-CA00P.5: Requester Rejection Receipt and Form Presentation

## Objective

Close the applicant-facing Project application form and terminal rejection
projection without weakening the authority-derived owner, company, NVT,
directory, immutable revision, or private-object boundaries established by
W80-CA00P.1 through `.4`.

## Implemented Boundary

- EOS resolves terminal rejection receipts from the immutable
  `eos_project_app_decision` record only after fresh OA
  `project:application:read` authorization and exact applicant ownership.
- every rejected application returned by the AE facade must have one exact
  rejection timestamp, non-empty reason, and rejecting stage; missing,
  duplicated, cross-owner, or timestamp-inconsistent receipts fail closed.
- WC rejection comments are required again at the EOS admission boundary, not
  only in the browser.
- the Project form displays one read-only session-derived owner, directory
  selectors for PM and members, account/name/department labels, a bounded
  overview, Korean `YYYY/MM/DD` dates, and `KRW`, `USD`, `JPY`, `CNY`, `VND`,
  and `EUR` currencies.
- rejected applications display the rejection time and reason and remain
  terminal read-only records.

## Attachment Presentation

- a Project DRAFT is saved before files can be selected;
- upload, private object persistence, scan admission, and manifest lock reuse
  the existing Project-scoped AE attachment routes;
- the browser receives only `ae_project_application_attachment_manifest.v1`
  display metadata. Private `object_ref`, object versions, owner internals, and
  storage coordinates are not returned;
- AE reloads the locked authoritative manifest from persistence, compares its
  complete browser-safe projection, and forwards the full manifest to EOS over
  the service boundary;
- the exact locked manifest is bound in one optimistic-concurrency DRAFT
  revision. Submitted applications remain immutable.

## Compatibility and Storage

- no database migration, queue, approval aggregate, or Project aggregate was
  added;
- existing EOS Project application/decision tables, AE private attachment
  persistence, and WC BUSINESS_FORMAL decisions remain authoritative;
- existing full private manifest input remains admitted for compatible internal
  callers, while installed browser flows use the safe projection;
- ACTIVE Project handoff, OA entitlement, and Project Agent synchronization are
  unchanged.

## Verification

- focused Project application regression: `246 passed`, `2 skipped`;
- focused Python receipt/facade/attachment regression: `162 passed`, `1 skipped`;
- AE Web React suite: `230 passed`; TypeScript typecheck and production build:
  pass;
- private object reference absence, exact safe-manifest rehydration, mandatory
  rejection reason, owner scope, timestamp consistency, Korean date input, and
  six-currency presentation are covered;
- AE API Slice Gate: `7426 passed`, `57 skipped`; statement `96.45%`,
  branch `94.39%`, and product statement/branch `96.88%`/`94.55%`;
- EOS Slice Gate: `2779 passed`, `78 skipped`; statement `96.69%`, branch
  `94.61%`;
- both service-owned product coverage baselines are equal to or higher than the
  W80-CA00P.4 baseline.
