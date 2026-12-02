# W80-CA00M.10 Tenant Provisioning to Approved Journal Installed Golden Journey

## Status

IMPLEMENTED / BLOCKED BY W80-CA00M.10A PRODUCT BRIDGE CLOSURE

## Boundary

This Slice proves one installed, owner-visible business journey without adding
scenario behavior to product runtime code:

1. a Platform administrator provisions a Tenant and its first Tenant
   administrator;
2. the Tenant administrator provisions the requester, two distinct business
   approvers, and a distinct accounting approver;
3. Role, Group, effective authorization, organization leadership, Project
   membership, and SoD are admitted before the public request;
4. the requester submits one natural-language IA request, reviews the generated
   proposal, selects a two-stage approval line, and explicitly submits it;
5. the two business approvers decide sequentially before a VoucherCandidate
   DRAFT may exist;
6. the requester reviews and submits the voucher, and the accounting approver
   separately approves BUSINESS_FORMAL and NSL_WRITE gates;
7. EOS posts one immutable Journal and AE publishes the terminal IA result;
8. restart, replay, cross-Tenant denial, access-history identity, and zero
   residue are checked.

The journey reuses the canonical installed runtime, the M9 administration
facades, the M9D organization facade, and the G7 protected proposal/voucher
runner. It adds no product table, queue, API, or runtime transition injection.
Authoritative master-data seed is limited to pre-request test preparation.

## Implementation

- Added a single-scenario M10 Playwright orchestrator with separate Platform,
  Tenant/user, organization, Journal, and post-restart phases.
- Generalized the G7 protected runner so each business approval stage can use a
  distinct authenticated principal while preserving the original six-scenario
  contract.
- Reused the M9 eight-service isolated test-database admission with a
  Slice-specific schema prefix and evidence schema.
- Added deterministic Project/member authority, a two-stage amount policy,
  lineage checks, restart checks, and cleanup admission to the installed Python
  runner.
- Added source residue guards and top-level `test_ae_*` ownership so the M10
  tests remain part of every AE Slice Gate.

## Verification

- Focused Python: `18 passed` across M10, G7, and M9.
- Focused Node: `8 passed` across generalized G7 and M10 checks.
- AE Web TypeScript typecheck: `PASS`.
- NeX-AE-API Slice Gate: `7248 passed`, `57` protected skips; statement
  `96.39%`, branch `94.52%`; contract validation and ownership audit passed.
- The first installed attempt correctly failed before business mutation because
  the previously built EOS image did not match the current migration inventory;
  isolated schemas were removed with `zero_residue=true`.

The exact-head canonical release-set rebuild and protected installed journey
receipt will replace this in-progress status before closure.

## Corrective Boundary

The protected installed execution reached both sequential business approvals
and then failed closed with `EOS_VOUCHER_SPEND_BINDING_REQUIRED`. This exposed
an implementation drift from W80-CA00L: Product Preparation still attempted a
direct approved-proposal-to-VoucherCandidate transition.

W80-CA00M.10A now owns the productized SpendExecution and evidence review
bridge. The parent journey resumes only after an explicit EVIDENCE_READY
receipt can produce one spend-bound VoucherCandidate without fixture data.
