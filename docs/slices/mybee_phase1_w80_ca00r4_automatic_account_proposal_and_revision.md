# W80-CA00R.4 Automatic Account Proposal and Immutable User Revision

**Status:** CLOSED on 2026-12-10

## Boundary

This Slice connects the admitted expense Account semantic policy to the
existing transaction-preparation and VoucherCandidate review path. It does not
add a queue, Candidate table, or scenario-specific accounting branch.

## As-Built

- Every preparation checkpoint now records the immutable policy identity,
  policy version/hash, selected rule, selection mode, semantic Account pair,
  and a domain-separated selection hash.
- Checkpoint creation recomputes the selection from the hash-bound business
  context and rejects any drift from the EOS-resolved Account authority before
  a VoucherCandidate can be created.
- The existing EOS business-voucher facade remains the sole requester editing
  path. An edit appends a Candidate revision and retains the prior automatic
  proposal as immutable history.
- Accounting submission binds the latest explicitly selected revision and
  exact Candidate hash. Exact replay returns the prior receipt; stale revision
  values remain rejected by the existing optimistic contract.
- Existing accounting-approver Account-only correction and amount immutability
  contracts are unchanged.

## Productization Invariants

1. Account selection is driven by the versioned policy, never by Tenant,
   Project count, counterparty, filename, or live-scenario constants.
2. EOS remains authoritative for Company Account identities and effective
   Account admission.
3. Automatic selection is a proposal; requester review and explicit submit
   remain mandatory.
4. Prior Candidate revisions are append-only and Posting consumes only the
   exact approved latest revision.
5. Historical contexts retain their explicit replay-only policy mode.

## Verification

- focused AE preparation and EOS product-revision regression: `26 passed`
- policy-bound checkpoint and drift rejection: PASS
- actual `nex_eos_test` PostgreSQL revision/replay/zero-residue smoke: PASS
- AE Slice Gate: `7,639 passed`, `57 skipped`; statement `96.34%`, branch
  `94.27%`; product statement `96.89%`, product branch `94.53%`
- EOS Slice Gate: `2,927 passed`, `81 skipped`; statement `96.70%`, branch
  `94.59%`
- contract, Golden Journey transition, and product dependency audits: PASS
- Ruff and diff hygiene: PASS

Evidence:

- `reports/quality/w80-ca00r4-ae-slice-gate.json`
- `reports/quality/w80-ca00r4-eos-slice-gate.json`
