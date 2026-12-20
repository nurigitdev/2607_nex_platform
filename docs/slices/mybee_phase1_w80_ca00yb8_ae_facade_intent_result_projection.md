# W80-CA00Y-B.8 AE Facade, IA Intent, Clarification, And Result Projection

## Status

- Slice: `W80-CA00Y-B.8`
- Status: `IMPLEMENTED_VERIFIED`
- Remote provider required: no
- Database migration required: no
- New process, worker, queue, or image: none

## Product Boundary

- The installed AE API and Runtime worker reuse the eight signed READ
  operations admitted by `.7`; no scenario-specific execution path was added.
- The intent profile is versioned as
  `mybee-organization-resource-read-intent.v2`. It accepts only business-facing
  scope, period, member, Project, proposal, and Voucher selectors.
- Tenant, requester, company, organization identity, roster evidence, current
  authority, and receipt hashes remain server-derived. Model- or
  browser-supplied authority fields fail closed.
- `SELF` remains compatible for Project and P&L reads. Proposal and Voucher
  organization reads require an explicit `LED_ORGANIZATION` scope and a
  bounded resource period.
- `CURRENT`, `AS_OF`, and `DURING` roster semantics are deterministic.
  Ambiguous organization, member, Project, detail reference, period, or status
  input returns a user-safe clarification instead of guessing.

## Facade And Publication

- Project and Project P&L public facades now admit the organization selector
  while preserving their existing self-scoped routes.
- A strict Proposal/Voucher organization-resource facade derives tenant and
  subject from the authenticated browser session, calls the EOS owner handler,
  and validates operation, schema, freshness, query hash, and result hash.
- Public projections remove organization receipts, evidence hashes, internal
  IDs, and unadmitted fields. Voucher journal and line projections retain only
  user-facing accounting data.
- Workspace result summaries cover Project, P&L, proposal, and Voucher
  LIST/GET results through one temporal publication contract.
- Active prompt `v21` covers all eight operations. Prompt `v20` remains an
  immutable historical seed for replay compatibility.

## Release Reconciliation

The first full AE Gate exposed tests and audits that mixed the `.7` active
release with historical lock identifiers. The reconciliation preserved all
historical artifacts and aligned active expectations to:

- Product Capability Registry `v11`;
- runtime admission and activation `v11`;
- Product Coordinator activation and rollback `v11`;
- Accounting Allocation Coordinator activation and rollback `v5`;
- tool catalog `v8`; and
- signed Skill checkpoint `v10`.

The CA00V3 boundary audit now consumes both immutable temporal-read and
organization-read artifact admissions. It reports 29 NSL sources and continues
to reject undeclared operations, browser-to-owner coupling, WC READ routing,
and added process topology.

## Verification

- New and compatibility focused regressions: `120 passed`, `1` protected
  PostgreSQL smoke skipped.
- Branch hardening focused regression: `28 passed`.
- Final AE Slice Gate: `8125 passed`, `58 skipped`, `6/6` commands.
- AE statement coverage: `96.21%` against `95.00%`.
- AE branch coverage: `94.07%` against `94.00%`.
- AE product coverage: statement `96.73%`, branch `94.31%`.
- Contract validation: `310` schemas, `325` examples, `262` negative examples,
  and `10` OpenAPI documents.
- Golden Journey transition, product dependency, coverage ownership, Ruff, and
  `git diff --check`: PASS.
- Gate evidence:
  `reports/quality/mybee-w80-ca00yb8-ae-slice-gate.json`.

## Handoff

`W80-CA00Y-B.9` may run the actual EOS/OA/AE PostgreSQL matrix, query-plan and
cursor checks, revocation/restart/replay checks, installed lock readiness, and
zero-mutation proof. It must not require a remote generation provider.
