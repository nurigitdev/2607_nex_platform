# W80-CA00Z-A.9I.6C Admitted Current Deployment and Quality Test Baseline Reconciliation

- Status: `IN_PROGRESS_USER_AUTHORIZED`.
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
