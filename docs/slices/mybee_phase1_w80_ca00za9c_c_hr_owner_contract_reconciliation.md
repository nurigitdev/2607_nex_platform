# W80-CA00Z-A.9C-C HR Owner Admission And Contract Baseline Reconciliation

- Date: `2026-12-24`
- Status: `CLOSED_SOURCE_PROTECTED_AND_CHECKPOINT`
- Parent `.9C` is closed at component/Checkpoint level; `.9D` may proceed.
- Parent A.9 installed acceptance and Stage-B entry are not admitted here.

## Approved Boundary

Reconcile the 45 failures in the prior Checkpoint
`w80-ca00za9c-checkpoint-f8633a89-20261224`. Do not weaken immutable locks,
coverage floors, exact contract binding, historical quarantine or fail-closed
admission. Reuse the current owners, workers and storage. No new database
migration, table, queue, process, business fixture or remote provider is needed.

## Implementation

1. AE MyBee package admission compares against the independent canonical trust
   owner policy, now including HR. Missing, unexpected, duplicate or malformed
   owner lists still fail. The attendance collector remains a service principal,
   not an owner-service/token audience. HR is registered in the missing OA
   production audience and shared heartbeat inventories; this creates no worker
   and grants no end-user business authority.
2. Existing AE contract tests pin the admitted `1.8.0-w80-ca00za8` version rather
   than the superseded `1.7.0`. Observability understands version suffixes while
   rejecting malformed cores and preserving its minimum-version requirement.
   No OpenAPI version/schema bytes are rewritten to satisfy old assertions.
3. Attendance self/operations routes and manual entitlement APIs are explicit
   API-only feature families. Owner operation lookup validates HR commands
   against HR OpenAPI, not the EOS catalog. This does not activate HR IA/NSL
   capabilities or change the frozen W70 inventory/its historical activation set.
4. Publish a new organization READ artifact admission v2, runtime admission/
   activation v12, registry file v12 (registry version 14), signed release
   metadata v11, Product Coordinator v12 and Allocation Coordinator v6. The
   existing signed NSP, keys, NSO bytes, Skill versions, semantic/artifact hashes,
   operation IDs, OA actions and all 18 runtime capabilities remain unchanged.
5. The old whole-OpenAPI strict check stays enabled and deliberately rejects
   current EOS bytes for the historical v1 receipt. The new admission binds the
   current whole document and proves all eight READ operations, transitive local
   references, path context and security equivalent to the previous receipt's
   exact source at `52b253c5130dde663caad3367e295d8d5f7d6dcd`. Input/output schema
   and NSL source byte hashes must also remain exact. No remote `$ref` is admitted.
6. Normal runtime admission of the new revision verifies current OpenAPI,
   equivalence-baseline and request/response schema hashes. Immutable writers
   refuse reselection/overwrites. The coordinator generation CLI now targets
   the current approved files and preserves existing bytes when content matches.
7. Compose, Containerfile, build-context inputs and current deployment audits
   select the new release together. Prior locks and rollback targets remain
   available; rollback points to v11 without removing/reverting capabilities.
   Metadata promotion is not an actual OCI rebuild or installed acceptance.
8. Current topology has nine owner services and 22 packaged entrypoints; the
   historical topology/route definitions stay intact. Current render fixtures
   include HR and a ten-image release set. WA edges/identities are selected by
   identity, not by assuming they occupy the last array positions. Exact route,
   image, trust, missing-input and unexpected-owner checks remain enforced.
9. The first committed-head replay exposed a second AG outbound-token map that
   omitted HR even though AG's canonical audience map already included it.
   The log aggregator now reuses that existing map; no new trust grant or token
   fallback is introduced. Retention/tenant-safe projections assert the exact
   nine-owner set, and the canonical Containerfile regression pins the new
   activation paths while preserving its non-root/fixture-residue checks.
10. Post-owner integration reached on the second attempt exposed current
    topology assertions still pinned to 9 images/21 processes/8 databases.
    They now require 10/22/9, including HR, while the historical 13-process
    topology remains unchanged. Exact loopback inventory adds only the reviewed
    attendance-facade local default (70 occurrences/42 files); production
    endpoint requirements and unexpected-residue rejection remain unchanged.
    Web navigation icon metadata moves out of shell rendering without changing
    labels, icons, routes, permissions or layout. The composition-size rule is
    still at most 500 lines, now 468 rather than 506. No guard threshold changed.

## Reproducible Admission

The historical baseline is a new immutable projection, not an edited old lock:
`contracts/admissions/nex_eos/w80_hr_owner_read_equivalence_baseline.v1.json`.
Its source document digest must match the previous admission before freezing.
Normal verification needs neither Git history nor signing material. The existing
NSL compiler/verifier and runtime are reused without modification.

    .venv/bin/python scripts/quality/build_mybee_w80_ca00za9cc_read_admission.py
    .venv/bin/python scripts/quality/build_mybee_w80_ca00za9cc_read_release.py

`--write` creates new artifacts only and refuses different existing bytes;
`--freeze-baseline` verifies the pinned historical source before first creation.
The old Y-B.7 artifact-builder strict drift remains a negative regression;
historical signed-release admission/replay stays valid for its original profile.

## Verification Plan

- Re-run all prior failing families and the linked older release/rollback,
  staging, ownership, trust and product-runtime regressions.
- Negative cases: missing/unknown/duplicate owners, malformed versions,
  operation/schema/security/provenance drift, mutated runtime files, immutable
  overwrite and historical artifact preservation.
- Re-run actual OA/WC/EOS/HR PostgreSQL with the strict HR owner Gate at
  statement `98%` / branch `96%`, in isolated verified-identity schemas.
- Reconcile only reviewed ownership source digests; do not reclassify tests.
- Commit the code baseline, then execute the canonical two-lane Checkpoint.
  Cross-service protected DB acceptance remains a separate serial run.
- Update this record and parent status only after observing final results.

No DGX, live service startup, OCI image build, Playwright or Repository Full
Gate is part of this source/contract Checkpoint. `.9D/.9E/.9F` and the resumed
parent installed gate retain their scope; automatic entitlement policy/import
sources remain unadmitted. Hashes bind provenance, not caller authorization.

## Results

Actual OA/WC/EOS/HR PostgreSQL and the complete strict HR Slice Gate pass:
`395 passed`, no skips, `5/5` commands, `90.853s`. HR statement coverage is
`99.17%` (`2037/2054`, floor `98%`), branch coverage `98.33%` (`529/538`,
floor `96%`). The protected XML includes verified owner/database identity,
migration and generated-schema cleanup properties. Default/public/dev schemas
and business rows were not mutated by this acceptance.

- Protected receipt: `reports/mybee/w80-ca00za9c-c/protected-hr-gate.json`.
- Protected JUnit: `reports/mybee/w80-ca00za9c-c/protected-owner-regression.xml`.
- HR coverage: `reports/quality/w80-ca00za9c-c-hr.json`.
- Ownership preflight: `1971` files, zero resolved missing/duplicate assignments.
  Only three reviewed source digests were refreshed; execution classes, owners
  and observed risk signals remain unchanged.
- Both new immutable builders reproduce their checked-in artifacts; the prior
  lock/registry and signed Skill bytes remain unchanged. Contract validation
  passes `310` schemas, `325` examples, `262` negative examples, `11` OpenAPIs.

Expanded focused regression passes `649` tests with one opt-in protected
journey skipped (`reports/mybee/w80-ca00za9c-c/focused-regression.xml`). The
parallel runner regression passes `48` tests. The first committed-head two-lane
Checkpoint (`a5d0b779`, `2047.541s`) FAILed with seven tests: AG five (three
initialization failures and two eight-owner assertions), runtime one (the same
AG initialization), AE one (old activation-path assertion). Seven other owner
lanes passed. Serial lanes and combined coverage were not executed; this is not
a partial PASS. Receipt:
`reports/quality/parallel/w80-ca00za9c-c-checkpoint-a5d0b779-20261224/checkpoint.json`.

The follow-up source fix and reviewed assertions required a fresh committed-head
two-lane Checkpoint. Focused follow-up regression passes
all `71` tests (`reports/mybee/w80-ca00za9c-c/owner-followup-regression.xml`).

The second attempt (`89e77ba9`, `2585.177s`) passed all ten owner lanes, but
FAILed in serial integration: `2127 passed`, `6 failed`, `38 skipped`. The six
failures were two Web composition-size assertions, two exact loopback-inventory
checks and two current topology counts. Repository lanes, closure commands and
combined coverage were not executed. Receipt:
`reports/quality/parallel/w80-ca00za9c-c-checkpoint-89e77ba9-20261224/checkpoint.json`.
These failed-run owner results are not combined with a subsequent PASS run.

The serial follow-up focused regression passes `20` tests with one separate
protected-topology opt-in skip. React passes `264` tests in `53` files;
TypeScript and Vite production build pass. Existing bundle-size and third-party
`use client` warnings remain non-blocking; no warning threshold was relaxed.
No browser/network/installed acceptance is implied by these build/unit checks.

Before the final full replay, all `322` post-owner test files (serial integration,
repository-concurrent and repository-protected) pass in a serial preflight:
`2843 passed`, `46` opt-in skips, `280.82s`. Receipt:
`reports/mybee/w80-ca00za9c-c/post-owner-preflight.xml`. This is diagnostic
preflight, not reused coverage or a substitute for the committed-head Checkpoint.
Prior failed receipts remain preserved in their original run directory
and are not relabelled as successful evidence. Runs overlap and are not additive
counts of distinct tests. This source/protected acceptance is not an OCI rebuild,
signed installed trust, real network TLS or browser acceptance.

## Final Two-Lane Checkpoint And Parent Decision

- Code revision: `ea7b58fbf2fb5e56ac0f86c577fc2bfe321240d8`.
- Canonical wrapper: `scripts/quality/run_checkpoint_gate.sh`, parallel mode,
  exactly `2` lanes. Protected PostgreSQL flags/URLs are not supplied to owner
  lanes; the separate strict actual-DB receipt above remains required evidence.
- Run ID: `w80-ca00za9c-c-checkpoint-ea7b58fb-20261224`.
- Result: **PASS**, `2940.545s` (49m00.545s), `1971` files, zero resolved missing
  or duplicate assignments. All ten owner lanes, all three post-owner lanes
  and all six closure commands pass on this one code baseline.
- JUnit totals: `26939` cases, `26692 passed`, `247` explicit opt-in skips,
  zero failures/errors. Skips are not installed/live acceptance.
- Combined statement: `97.8453%` (`167881/171578`, unchanged floor `95%`).
- Combined branch: `95.9713%` (`48811/50860`, unchanged floor `94%`).
- Contract, transition and product-dependency audits pass; no failed-run or
  preflight coverage is reused. Independent HR floors remain `98%` / `96%`.

Receipts under `reports/quality/parallel/`:

- `w80-ca00za9c-c-checkpoint-ea7b58fb-20261224/checkpoint.json`
- `w80-ca00za9c-c-checkpoint-ea7b58fb-20261224/inventory.json`
- `w80-ca00za9c-c-checkpoint-ea7b58fb-20261224/closure/coverage.json`
- Per-lane `junit.xml`, raw coverage and stdout/stderr retain exact evidence.

This closes C-C and the parent's `.9C` component/Checkpoint blockers. Next is
`.9D` effective schedule/day/correction and employee-interval monthly capacity,
then `.9E/.9F` and the resumed A.9 installed acceptance. A.9/Stage B remain
blocked pending those gates. No Full Gate, signed installed trust, least-privilege
runtime, OCI rebuild, DGX request or Playwright journey is claimed by this Slice.
The final documentation-only commit records this receipt; it is not labelled as
an independently rerun code baseline.
