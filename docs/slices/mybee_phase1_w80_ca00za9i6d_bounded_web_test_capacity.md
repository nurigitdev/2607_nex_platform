# W80-CA00Z-A.9I.6D Bounded Web Test Capacity Admission

- Status: `CLOSED_CANONICAL_BOUNDED_REACT_AND_REPOSITORY_FULL_GATE_PASS`.
- Frozen preflight source: `4354ddc7f4f0b12b9ca6b02c50f1239d38ca3ea1`.
- User approved minimal quality-only change, repeat verification, local commit
  and a fresh complete Full Gate r4; no push.
- I.6 installed r5 remains source-bound PASS. I.6C repairs admitted deployment
  test baselines; current Full Gate is not PASS. A.9 NOT_GRANTED, Stage B BLOCK.

## Source-Backed Boundary

Two clean-source closure preflights independently stop in the default React
suite: one proposal test exceeds the unchanged 5,000-ms test budget; another
run misses the cancellation original selector within the existing async lookup
budget. Other tests pass (292/293 each). Vitest has no explicit worker cap in
the existing application config. The host exposes 16 processors; the exact
default worker count was not independently measured. Treat execution contention
as a supported hypothesis, not a proven exclusive root cause.

No-source/no-budget-change full React repeat passes 55 files/293 tests in
29.48 seconds. A separate `--maxWorkers=2` comparison also passes all 293 tests
in 42.66 seconds; the previously timed-out proposal test body takes 404 ms
instead of 5,125 ms. Explicitly bounded execution is a stability policy, not a
claim that whole-suite elapsed time is always faster.

Preserve failed `w80-ca00za9i6c-closure-preflight-r1/r2.log/.json`, default
repeat JUnit `w80-ca00za9i6c-react-repeat-r1.xml`, and bounded comparison JUnit
`w80-ca00za9i6c-react-two-workers-r1.xml`. No failure is relabelled PASS.
The separately executed remaining canonical commands pass at the same clean
source (`w80-ca00za9i6c-post-react-preflight-r1.log/.json`), including typecheck,
Web production/full acceptance and later smoke/contract closures. Those are
preflight subsets, not a Full Gate or new installed/provider acceptance.

## Minimal Implementation

1. Add `-- --maxWorkers=2` to the existing React invocation in
   `scripts/quality/run_quality_gate.sh`. Keep every React file/test selected.
   The npm script, Vite/application config and OCI/Web build inputs are unchanged.
2. Add an exact argv contract assertion to the existing tiered-quality test;
   retain its serial fallback/two owner workers/selector refusal protections.
   Reconcile only that test's ownership source digest, not its class or risks.
3. No retry, skip, test filter, assertion removal, test/async timeout increase,
   coverage exclusion or threshold change. Repository 96%/94%, HR 98%/96%,
   EOS/shared floors, ca00i7/two owner workers/300-second warm-up remain intact.
4. No API/schema, product, database, lock, grant, queue/process or provider change.
   Do not rebuild or relabel unchanged installed r5 images.
5. Repeat the bounded full React suite, verify quality orchestration and exact
   ownership, commit clean source, and run fresh complete Full Gate r4. Do not
   reuse successful r1-r3 lanes or focused coverage as final Gate coverage.

Closure remains pending until the actual complete Gate and final scoped checks
pass. It does not waive any parent A.9 acceptance or grant Stage B.

## Verified Clean-Commit Entry

- Full bounded React runs: 55 files/293 tests PASS in each of three runs:
  `w80-ca00za9i6c-react-two-workers-r1.xml` (42.66 seconds),
  `w80-ca00za9i6d-react-two-workers-r2.xml` (57.18 seconds),
  `w80-ca00za9i6d-react-two-workers-r3.xml` (51.37 seconds).
  These are repetitions of the same 293 tests, not 879 distinct cases. No retry
  or relaxed timeout is added to the canonical invocation.
- Existing quality orchestration/default/denial regressions: 77 PASS,
  `reports/quality/w80-ca00za9i6d-quality-orchestration-r2.xml`.
- Ownership inventory: 2,159 files, resolved missing/duplicate zero,
  `reports/quality/parallel/w80-ca00za9i6d-entry-inventory-r2.json`.
  The initial stale-source rejection is preserved. Update only the source
  digest of the I.6C protected continuity test and the new I.6D tiered test;
  execution classes, owners, risk signals and baseline provenance stay exact.
- Bash syntax, changed-test Ruff and diff checks PASS. Product/Web/contract/
  database/lock/grant/build-runner bytes remain unchanged from installed r5.

Commit this verified quality-only delta and execute complete fresh r4 with the
existing canonical two-lane/300-second policy. No push; no Full PASS claimed yet.

## R4 Handoff

Local commit `5028b12333fff3a10ded397a74e2559cdd0071f4` freezes this change.
Fresh r4 passes all thirteen pytest lanes/test phase but aggregate statement is
95.9483476511664%, below unchanged 96%. Its shell stops before final audits/
React, so do not claim r4 exercised the canonical bounded React invocation.
Independent EOS branch is also below 94%; HR/shared floors pass.
The authorized I.6E adds owner cancellation branch tests and requires fresh r5.
Three bounded standalone React proofs remain separate; I.6D has not relaxed
any timeout/assertion/floor or rewritten its failed preflight receipts.

## Final Acceptance

Fresh complete Full Gate r5 at `dd364a9e` PASS, including the canonical
`npm --prefix apps/nex-ae-web run test:react -- --maxWorkers=2`: 55 files/293
tests PASS without retry, changed timeout or assertion. Full Web PASS with
6 journeys/73 checks/16 screenshots; final shell and HR/EOS/shared checks all
exit 0. Aggregate 96.01323753663574%/94.15760079120368% passes unchanged floors.
See [I.6 final evidence](mybee_phase1_w80_ca00za9i6_installed_cancellation_acceptance.md)
and `reports/quality/w80-ca00za9i6-final-closure.json`. Preserve every earlier
timing/preflight/coverage FAIL. I.6D CLOSED; A.9 NOT_GRANTED/Stage B BLOCK.
Final documentation does not claim a new source execution or push.
