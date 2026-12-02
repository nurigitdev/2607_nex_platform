# W80-CA00M.10 Tenant Provisioning to Approved Journal Installed Golden Journey

## Status

CLOSED / PROTECTED INSTALLED GOLDEN JOURNEY PASS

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
5. the two business approvers decide sequentially before any SpendExecution or
   VoucherCandidate DRAFT may exist;
6. the requester explicitly records the approved spend, submits one protected
   evidence object, and reaches `EVIDENCE_READY` before voucher creation;
7. the requester reviews and submits the voucher, and the accounting approver
   separately approves BUSINESS_FORMAL and NSL_WRITE gates;
8. EOS posts one immutable Journal and AE publishes the terminal IA result;
9. restart, replay, cross-Tenant denial, access-history identity, and zero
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
- Integrated the productized W80-CA00M.10A SpendExecution and evidence-review
  bridge through the existing generalized wait/event and RuntimeJob resume
  mechanics. No M10-specific product branch, new queue, or new table was added.

## Verification

- Focused post-restart acceptance: Python `15 passed`, Node `5 passed`.
- AE Web TypeScript typecheck: `PASS`.
- NeX-AE-API Slice Gate: `7302 passed`, `57` protected skips; statement
  `96.40%`, branch `94.52%`; all contract and ownership audits passed.
- Exact implementation head `15fdc045d7dc` canonical OCI release set: `9/9`
  images and manifests, `9/9` non-root, `12` background-process checks,
  complete release set `PASS`.
- Actual test PostgreSQL: `8` service databases and `226` current migrations.
- Actual Qwen3.8 provider, OpenBao, RustFS, Docker Compose, authenticated
  Playwright, restart, replay, and cross-Tenant denial: `PASS`.
- Product facts after execution and restart: one approved proposal, one
  EVIDENCE_READY SpendExecution, one immutable evidence object, one voucher,
  one immutable Journal, one acknowledged IA result; all lineage checks
  `PASS`.
- Post-restart Workspace visibly rendered the recovered `전표 등록 결과`
  card with Journal number, amount, Project, accounts, and approval state.
- Post-restart pending AE RuntimeJobs, WC delivery rows, and EOS outbox rows:
  `0`; cleanup `zero_residue=true`.
- Screen evidence: `15` captures under
  `reports/mybee/w80-ca00m10-tenant-to-journal`.

## Corrective Boundary

The protected installed execution reached both sequential business approvals
and then failed closed with `EOS_VOUCHER_SPEND_BINDING_REQUIRED`. This exposed
an implementation drift from W80-CA00L: Product Preparation still attempted a
direct approved-proposal-to-VoucherCandidate transition.

W80-CA00M.10A owns the productized SpendExecution and evidence-review bridge.
The exact-head protected journey proved that only an explicit
`EVIDENCE_READY` receipt produces the spend-bound VoucherCandidate and that the
same lineage survives service restart without fixture data or duplicate
business mutation.
