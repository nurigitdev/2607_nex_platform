# W80-CA00Z-A.9I.6C Admitted Current Deployment and Quality Test Baseline Reconciliation

- Status: `CLOSED_ADMITTED_DEPLOYMENT_BASELINE_AND_REPOSITORY_FULL_GATE_PASS`.
- Frozen failed source: `6f3dd32bbdca14fb9af13f7aa361e9d00ffb6bbd`.
- User approved test/quality-only reconciliation, verified local commit and
  Repository Full Gate replay; no push. No product, lock, grant or floor change.
- Parent I.6 installed cancellation is PASS; Repository Full Gate is not PASS.
  Parent A.9 remains NOT_GRANTED and Stage B BLOCK.

## Source-Backed Finding

Canonical Full Gate r1 finishes its ten owner lanes with AE 12 failures and
shared-runtime one failure. The other eight lanes pass. Post-owner repository/
integration/coverage/Web closure does not run after owner failure. Preserve
`reports/quality/parallel/w80-ca00za9i6-6f3dd32b-full-r1-20261230/`, its final
`full-test-phase.json`, all JUnit/coverage/log bytes and the failure receipt.
Do not present partial owner coverage as a complete aggregate Gate result.

I.4 commit `dd5b9e2e` already selects signed Skill lock v16, runtime admission/
activation and registry filename v17 (internal registry version 19), and the
reviewed cancellation service actions. Pre-I.6B `f801483c` has identical deployed
binding/lock/trust files. Earlier tests still demand signed lock v15, runtime/
registry/coordinator paths v16, or the old three-action AE-to-EOS grant. The
deployment audit also demands v16 from the current Containerfile and reads an
archived registry. Its single stale packaging finding causes both the AE and
shared-runtime audit tests to fail. These are not permission to roll back the
approved deployment or rewrite historical artifacts.

The read-only AE diagnosis is indexed by
`reports/quality/w80-ca00za9i6-full-r1-ae-failure-classification.json`.
It was created while the Gate was running and labels only the AE owner findings;
the final Gate and shared-runtime JUnit remain authoritative for all 13 failures.

## Authorized Boundary

1. Separate immutable historical-release assertions from current deployed
   binding assertions. Keep previous release/rollback/digest/retirement proofs.
2. Reuse the canonical image builder's explicit active selection and existing
   activation/admission/registry validators. Resolve current paths from the
   admitted references, not a highest-version glob or a replacement dictionary.
3. Compare AE API and runtime worker's current Compose/OCI bindings with that
   reviewed release, including coordinator/rollback identity and capability set.
4. Match the exact AE-to-EOS service scope tuple to the reviewed cancellation
   admission. Do not accept arbitrary supersets, add grants or relax SoD.
5. Reconcile the existing product-runtime deployment audit; keep fixture/Demo/
   Golden A residue, entrypoint, executor, lease and negative controls intact.
   Add malformed/missing/hash/reference/downgrade negative cases as needed.
6. Run affected tests and contract/deployment checks, commit clean source and
   replay the complete canonical Full Gate: ca00i7, two owner workers, 300-second
   warm-up, aggregate 96%/94% and HR 98%/96%. No exclusion or partial coverage
   substitution. Preserve r1 FAIL independently of the new run.
7. Reuse I.6 r5 installed evidence only after verifying unchanged product/image
   inputs; do not relabel old image source IDs. Keep its original source, release,
   signed trust, 55 screens, public-data/schema hashes and zero-residue receipt.

No new API/schema/migration/table/queue/process/provider call is required. The
I.6B current-point/historical authority implementation remains unchanged. Only
quality/test baselines and their evidence/status documents are in this Slice.

## Verified Entry To Complete Gate Replay

- Original 13 failing node IDs: 13 PASS,
  `reports/quality/w80-ca00za9i6c-failed-nodes-r1.xml`.
- Current-deployment audit and negative controls: 57 PASS,
  `reports/quality/w80-ca00za9i6c-negative-deployment-r1.xml`. Cases include
  escaping/missing references, non-object/hash drift, stale admission/registry/
  release/catalog/coordinator/rollback, API/worker mismatch, actual OCI ENV
  mismatch despite a matching comment, final ENV override, malformed ENV and
  unauthorized changes to the reviewed signed-service scope admission.
- Full affected historical/current regression: 410 PASS, one unchanged
  protected PostgreSQL opt-in skip,
  `reports/quality/w80-ca00za9i6c-regression-r1.xml`. Its focused coverage is
  independent and will not be merged into the Full Gate.
- Updated deployment audit CLI PASS,
  `reports/quality/w80-ca00za9i6c-deployment-audit-r2.json`.
- Full ownership inventory: 2,159 files, resolved missing/duplicate zero,
  `reports/quality/parallel/w80-ca00za9i6c-entry-inventory-r1.json`.
  Ruff and `git diff --check` pass; no runtime contract or threshold changes.
- `reports/quality/w80-ca00za9i6c-installed-r5-source-equivalence.json`
  checks all current OCI context roots against `6f3dd32b`, zero changed product/
  deployment/database/contract/domain/Web/build-runner inputs, the AE staged
  325-file composition and the same admitted wheel digest. Original r5 image
  IDs and receipts remain unchanged. No new image build or installed run is
  claimed from this test/quality/doc-only delta.

Commit the verified delta, then execute fresh complete Full Gate r2 from that
clean source. Its result remains pending; r1's 13 failures and installed r5's
separate PASS remain visible. No push is authorized or performed.

## Full Gate R2 And Remaining Audit Consumer

Local commit `8eb48e677b78378d4e199d1fcad52a7046c17042` freezes the first
reconciliation. Complete Full Gate r2 then FAILS after 4,205.65 seconds:

- All ten owner lanes PASS, including AE 7,887 passed/47 explicit opt-in skips.
- Repository-concurrent PASS: 693 passed/three explicit opt-in skips.
- Serial-integration: 2,331 passed/45 explicit opt-in skips/two failures, both
  in `test_platform_mybee_w80_ca00za9g_coverage_orchestration.py`.
- Its negative audit input still copies archived registry v16, changes an
  admission-v16 string absent from the current Containerfile, and expects the
  removed old audit messages. It had no valid current lock/reference tree, so
  unrelated missing-reference failure masked the intended single-fault test.
- Correct that test only: derive current paths, copy the existing reviewed
  lock/registry/catalog bytes, assert a clean audit PASS first, then introduce
  one fault and require its exact current refusal. Do not add a fallback to
  the audit or change product/immutable artifacts to satisfy old inputs.
- All three audit-specific consumer modules now pass 120 cases,
  `reports/quality/w80-ca00za9i6c-audit-consumers-r1.xml`. Search all test imports/
  calls of the audit and re-run that complete dependent set before committing.
  Import lint and diff checks pass. Broad Ruff also reports two pre-existing
  PIE807 findings outside the changed test; do not call that broad check PASS
  or expand this corrective to unrelated cleanup.

Preserve `reports/quality/w80-ca00za9i6-full-r2-receipt.json` and
`reports/quality/parallel/w80-ca00za9i6-8eb48e67-full-r2-20261230/` including
all twelve lane receipts and raw coverage. Aggregate coverage, final shell/Web
closure and HR scoped final checks do not execute after serial failure.
Commit the additional verified test-only delta, then run a fresh complete r3;
do not reuse successful r2 lanes as partial current-source coverage.

All audit test consumers found by source import/call inventory subsequently pass
466 cases, with one unchanged protected PostgreSQL opt-in skip:
`reports/quality/w80-ca00za9i6c-all-audit-consumers-r1.xml`. The focused coverage
is separate, never a Full Gate replacement. This final delta changes one test
module and evidence documents only; product/image inputs remain those of r5.

## Full Gate R3 And Protected Continuity Baseline

At local commit `008ba46c8be76b26d184ad071be691addf1906e0`, all ten owners,
serial-integration (2,333 passed/45 opt-in skips) and repository-concurrent
(693 passed/three opt-in skips) PASS. The final repository-protected lane fails
one source-level image-contract test: its positive sample still supplies registry
v16 even though current installation admission correctly requires v17. Other
protected cases pass (387 passed/six opt-in skips). Retain the complete r3 FAIL
and its 4,347.146-second receipt; no combined coverage/final shell/Web PASS exists.

Reconcile only that continuity test: derive its positive registry path from the
same admitted selection and explicitly keep old v16 as a denied override, along
with Golden A/config override and missing-environment negatives. Its full module
passes nine cases (`w80-ca00za9i6c-installed-continuity-r1.xml`). Product admission
is unchanged. Search all test occurrences of old v15/v16 active artifact names;
the other remaining occurrences are explicit historical Skill equivalence
vectors or the separately versioned legacy builder-source regression, not a
current Compose/OCI acceptance input. Preserve those assertions.

Before committing/running another complete Gate, run the existing twenty-file
repository-protected set with the corrected test. Then run the remaining
canonical shell/Web closure commands as a separately labelled preflight from
clean source. These preflights are not a Full Gate, do not waive skipped live
cases, and do not reuse failed-run coverage. A fresh complete r4 is still needed.

The twenty-file protected preflight passes 388 cases with six unchanged opt-in
skips (`reports/quality/w80-ca00za9i6c-protected-preflight-r1.xml` and `.json`).
It ran the current working-tree test delta atop `008ba46c`, not a clean-source
Full Gate. Ruff for the changed continuity module and diff checks pass. No
product/image/lock/grant input differs from installed r5.

## Closure Preflight And Authorized I.6D Handoff

At clean local commit `4354ddc7f4f0b12b9ca6b02c50f1239d38ca3ea1`, contract
validation/audits/Node tests pass but two independent closure preflights fail
different React timing boundaries (one 5-second test timeout, one default async
selector lookup). Preserve `w80-ca00za9i6c-closure-preflight-r1/r2.log/.json`.
The same unmodified React suite separately passes all 293 tests; a diagnostic
two-worker run also passes, without timeout/assertion changes. Do not call either
failed closure preflight PASS or infer a functional regression from timing alone.

The remaining canonical commands after React pass as an explicitly separate
subset: `reports/quality/w80-ca00za9i6c-post-react-preflight-r1.log/.json` at
`4354ddc7`, including typecheck, Web acceptance and the later shell closures.
These subsets do not combine into a Full Gate result or substitute for fresh
aggregate coverage. Opt-in live cases stay explicitly skipped.

User approved [I.6D bounded Web test capacity](mybee_phase1_w80_ca00za9i6d_bounded_web_test_capacity.md):
change only the canonical Gate React invocation to two workers, retain every
test/timeout/coverage floor, verify repeatability and commit before complete r4.
I.6C's admitted deployment baseline is reconciled, but I.6/Full Gate closure is
not yet granted. A.9 stays NOT_GRANTED, Stage B BLOCK. No push is performed.

Full r4 at `5028b123` subsequently passes every pytest lane, including all
reconciled positive/negative deployment assertions, and combined test phase.
Its aggregate statement/EOS branch diagnostic floor failure requires the
separately authorized I.6E. I.6C's baseline reconciliation is verified; no Full
Gate/parent closure is inferred from that narrower test-phase PASS.

## Final Acceptance

Complete Repository Full Gate r5 at `dd364a9e` PASS after the separately approved
I.6D/E changes: 28,821 passed/333 opt-in skips/zero failures, 2,160 exactly-once
files, aggregate 96.01323753663574%/94.15760079120368%; HR/EOS/shared scopes and
final shell/Web PASS. See [I.6 final closure](mybee_phase1_w80_ca00za9i6_installed_cancellation_acceptance.md)
and `reports/quality/w80-ca00za9i6-final-closure.json`. Existing failures remain
unchanged; no floor, exclusion, product, lock or grant is relaxed. I.6C CLOSED;
parent A.9 NOT_GRANTED/Stage B BLOCK. Final docs-only reconciliation does not
relabel the original installed or Full Gate source. No push.
