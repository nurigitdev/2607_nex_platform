# W80-CA00Q.6 Taxi Voucher Journey

## Status

- State: CLOSED
- Date: 2026-12-09
- Database migration: none
- New table or queue: none
- Remote provider: actual Qwen3.8 generation used

## Objective

Prove that the product-grade proposal, spend, evidence, accounting correction,
NSL WRITE, Journal Posting, and IA publication path can process a second night
taxi expense without reusing the dinner expense's business identity, replay
identity, evidence, approval, or Journal lineage.

## Product Boundary

1. The common protected Playwright matrix remains the single UI product-flow
   driver. It now reports the bounded `proposal_id`, `approved_envelope_id`,
   `spend_execution_id`, and `candidate_id` created by each scenario.
2. Q5's PostgreSQL verifier resolves the exact browser-bound Candidate instead
   of assuming that a Tenant contains only one Candidate. Existing Q5 behavior
   remains a one-scenario wrapper over the common expense journey.
3. Q6 executes the dinner and night-taxi expense definitions admitted by the
   versioned live profile in one isolated installed environment. Both use the
   same generic product path and the same accounting policy contract.
4. Each scenario independently performs two-stage business approval, explicit
   spend/evidence review, VoucherCandidate review, accounting rejection,
   immutable correction evidence and Candidate revision, accounting approval,
   NSL WRITE, immutable Journal Posting, and IA result publication.
5. Q6 fails closed unless proposal, approved-envelope, SpendExecution,
   VoucherCandidate, rejected case, approved case, Journal, Journal number,
   interaction, spend replay key, spend semantic hash, and evidence hash set
   are independent.
6. Scenario values are read from the admitted profile. No Tenant, Project,
   employee, amount, ratio, Candidate, Journal, or replay identity is embedded
   in product runtime code.
7. No direct business-table mutation, new queue, or migration is introduced.

## Restart And Replay

After canonical service restart, Q6 resolves both browser-bound Candidates
again and requires stable Candidate, SpendExecution, revision, evidence, and
Journal projections. `TEST_MYBEE_005` and `TEST_MYBEE_006` checkpoint replay
must both be exact, and the cross-scenario independence matrix must remain
true.

## Verification

- Python compile: PASS
- Node syntax checks for shared/Q5/Q6 runners: PASS
- `git diff --check`: PASS
- Q5 and Q6 focused regression: `15 passed`
- Q6 source admission: PASS
- AE Slice Gate: `7520 passed`, `57 skipped`
- AE statement coverage: `96.38%` (threshold `95.00%`)
- AE branch coverage: `94.40%` (threshold `94.00%`)
- contract, Golden Journey transition, product dependency, and AE coverage
  ownership audits: PASS
- coverage evidence: `reports/quality/w80-ca00q6-ae-slice-gate.json`
- exact-head canonical release set: PASS (`9` images, `12` background process
  checks, non-root `9/9`)
- actual PostgreSQL, Compose, OpenBao, RustFS, Playwright, and Qwen3.8 remote
  generation acceptance: PASS
- Q5 and Q6 checkpoint exact replay and post-restart identity stability: PASS
- cross-scenario independence matrix: PASS (`13/13`)
- screen evidence: `62` captures in the full stateful journey, including `13`
  ordered Q5 and `13` ordered Q6 captures
- cleanup: PASS (`zero_residue=true`)

## Acceptance Evidence

The protected acceptance records its public evidence in
`reports/deployment/mybee-w80-ca00q6-taxi-voucher.json`, browser evidence in
`reports/deployment/mybee-w80-ca00q6-browser-evidence.json`, and ordered screen
captures under `reports/mybee/w80-ca00q6-taxi-voucher/`. Private failure logs,
when needed, remain mode `0600` under `reports/private/` and are not release
evidence.

The accepted provider was `Qwen3.8-Flash-Next` at immutable revision
`hf:fc694b54fb0174e0913e6adf86691ef85a4ead47`. Both expense journeys produced
one SpendExecution, one browser-bound VoucherCandidate, three immutable
Candidate revisions, two immutable evidence rows, one rejected and one
approved accounting case, one immutable PostedJournal, and one `SUCCEEDED` IA
result. Q5 posted `VO00-NVTX-JE-2026-000001`; Q6 posted
`VO00-NVTX-JE-2026-000002`. Their SpendExecution, Candidate, rejected case,
approved case, Journal, interaction, replay-key, semantic-hash, and evidence
identities were all distinct.

Three fail-closed attempts preceded closure and each ended with zero residue:

1. checkpoint ordering rejected Q6 before Q5 completion;
2. the verifier exposed a non-canonical Decimal evidence serialization;
3. the sequential journey exposed a harness assumption that an already
   admitted accounting policy could not be returned as an exact replay.

The corrections generalized stage sequencing, canonical evidence projection,
and immutable policy replay admission. They did not add scenario-specific
runtime behavior, a database migration, a table, or a queue.
