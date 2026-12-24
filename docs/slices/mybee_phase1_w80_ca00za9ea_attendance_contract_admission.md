# W80-CA00Z-A.9E-A Attendance Contract Admission And Release Reconciliation

- Status: `CLOSED_SOURCE_AND_PROTECTED_COMPONENT`.
- Entry: `342a903228f51ea552fd07b10e9d1e5c22704ef9`, plus uncommitted A.9E.
- Decision date: `2026-12-24`; implementation approved by the user after E's
  immutable whole-EOS-OpenAPI READ admission rejection.
- Scope: unchanged READ Skill re-admission, release/registry/activation metadata,
  canonical source packaging references and regression reconciliation.
- No migration, table, queue, process, new HR NSL capability or provider call.

## Contract And Immutable Inputs

The restricted attendance context route and optional roster display label change
canonical EOS OpenAPI bytes. Neither changes the eight admitted READ operations,
their transitive schemas, path-level context, effective security, security schemes
or servers. C-C's existing projection/resolver algorithm checks exact equality
against a new write-once baseline, frozen from the pinned entry's admitted EOS
OpenAPI. Source and external request/response schema bytes are independently
verified. No score/tolerance, ignored field or fallback is introduced.

The C-C builder accepts explicit input/output identity parameters with unchanged
defaults. The new E-A wrapper supplies versioned paths; old builder invocation
against changed current bytes still fails. `_write_once` refuses replacement.
Existing `nex_runtime.semantic_hashes` sealing and byte-hash helpers are reused.

## Release Set

| Artifact | Previous | New |
|---|---|---|
| Organization READ admission | v2 | v3 |
| D04/D12 organization READ manifest | v4, pack 3.0.1 | v5, pack 3.0.2 |
| Signed Skill checkpoint metadata | v11 | v12 |
| Capability registry file / logical version | v12 / 14 | v13 / 15 |
| Runtime admission / activation | v12 | v13 |
| Product coordinator activation / rollback | v12 | v13 |
| Allocation coordinator activation / rollback | v6 | v7 |
| Runtime rollback | C-C receipt | E-A receipt targeting runtime v12 |

The `.nsp` package, public key, signature, NSL wheel/lock, tool catalog and all
18 Skill versions/semantic hashes/artifact hashes remain unchanged. The eight
READ operation records remain identical; no HR operation is admitted into NSL.
Pack manifests remain non-selectable by themselves. Runtime selection requires
the exact release, registry and paired coordinator locks.

The runtime verifier recognizes the exact new v3 admission path. It performs
the same strict OpenAPI, equivalence baseline and request/response file checks
as v2. v2 retains those checks; unknown version paths are not inferred or trusted.

## Active Configuration And Packaging

Canonical AE API and AE runtime worker Compose variables, Containerfile ENV,
current installation policy, deployment audit and canonical image/context inputs
converge on the same new set. All previous locked metadata remain packaged as
history; the existing current coordinator writer selects the new registry and
write-once paired outputs. No historical library default or dated release is
silently rewritten to mean the latest release.

Context staging verifies real current repository artifacts and strict runtime
admission without pretending that unit wheel-staging input is an admitted OCI
image. Actual image rebuild, signed installed trust, least-privilege HR roles
and Compose runtime activation remain `.9F`.

## Historical Reproduction And Rollback

Old tests retain exact old expectations against their original inputs. A shared
test fixture reconstructs deployment/contracts/domains/scripts/database/services
from the pinned Git revision into an isolated temporary repository. This is not
an installed fallback, and never replaces the active canonical contract. The
current parameterized admission function is also checked against that snapshot.
Old builders and old release are separately required to reject the new tree.

The E-A rollback receipt preserves runtime v12's exact hashes and all 18
capabilities. **Rollback requires the corresponding old image/contract set, not
only a lock/environment change in the new image.** Runtime v12's v2 admission
correctly rejects the new OpenAPI. Reconstructing original contract bytes allows
the exact previous runtime admission to validate. `.9F` must bind that metadata
receipt to a complete image release-set rollback/restart rehearsal; E-A does not
claim an installed rollback PASS.

## Verification Plan

1. New builders check and repeated write; compare all pre-existing locked bytes
   with pinned entry, including packages, manifests and historical admissions.
2. Strict operation/schema/security/external-ref/source/baseline drift matrix,
   runtime v3 file tampering, unknown admission path denial and paired locks.
3. Historical C-C/Y-B reproduction plus current deployment/packaging regressions.
4. AE owner Slice Gate including E/E-A tests; unchanged owner thresholds.
5. Strict HR Gate retaining 98% statement / 96% branch; owner reports isolated.
6. Contract validation and source deployment audit. Repository Full Gate and
   installed Compose/OCI acceptance remain later; no DGX is needed here.

## Evidence

| Verification | Result |
|---|---|
| Release/history/activation and affected deployment regression | 436 passed, 1 existing opt-in PostgreSQL skip; 115.87s |
| Owner-scoped OCI context regression | 15 passed; 2.32s |
| Standalone historical image-wrapper compatibility | 3 passed; 0.70s; current canonical Containerfile and locked-bundle dry-run |
| Strict HR owner Gate with actual four-owner PostgreSQL | 575 passed, 0 skipped; 99.40% statement / 98.70% branch; 5/5 commands; 159.587s |
| Canonical contracts | PASS; 310 schemas, 325 examples, 262 negative examples, 11 APIs |
| Product runtime deployment audit | PASS; no runtime business fixture dependency |
| Browser/NSL/WC/process boundary audit | PASS; 200 browser files, 29 NSL sources, existing 7 required processes; 0 issues |
| Authority/effect source contract audit | PASS; 17 bindings, 0 issues; installed/Stage-B admission remains blocked |
| AE owner Gate | PASS; 8249 passed, 60 existing opt-in skips; 96.25% statement / 94.03% branch; 6/6 commands; 1056.930s; 556 selected files |

Receipts under `reports/quality/`:

- `w80-ca00za9ea-reconciliation.xml` and `.log`;
- `w80-ca00za9ea-oci.xml` and `.log`;
- `w80-ca00za9ea-image-compatibility.xml`;
- `w80-ca00za9ea-hr-gate.json`, `w80-ca00za9ea-hr-gate.log`,
  `w80-ca00za9ea-hr.xml` and `w80-ca00za9ea-hr.json`;
- `w80-ca00za9ea-ae-gate.json`, `w80-ca00za9ea-ae-gate.log`,
  `w80-ca00za9ea-ae.xml` and `w80-ca00za9ea-ae.json`;
- `w80-ca00za9ea-contracts.log`, `w80-ca00za9ea-product-runtime.json`
  and `w80-ca00za9ea-boundaries.json`;
- `w80-ca00za9ea-authority-contract.json` (source-only receipt).

Initial focused test authoring failures are kept in
`reports/quality/w80-ca00za9ea-historical.*`; final receipts use E-A-specific paths.
The final standalone image-wrapper check found three stale Containerfile version
assertions in one Platform-owned test. Only their current runtime/coordinator
v13 and allocation v7 expectations were updated, with no product-code change;
all three tests then passed. The original failure is retained in
`w80-ca00za9ea-image-compatibility-initial-fail.xml`.

AE ownership reporting also passes with zero conflicts: 226 modules, 216 product,
5 compatibility and 5 historical. Overall AE thresholds remain 95%/94%; strict
HR thresholds remain 98%/96%. No test was excluded, threshold lowered, signature
reissued or existing immutable artifact rewritten. AE's 60 skips are the existing
explicitly opt-in DB/RustFS/live matrix, not an installed acceptance PASS; the HR
Gate separately executes E's actual four-owner PostgreSQL cases without skips.

## Reproduction And Handoff

Check the current frozen outputs without writing:

```bash
.venv/bin/python scripts/quality/build_mybee_w80_ca00za9ea_read_admission.py
.venv/bin/python scripts/quality/build_mybee_w80_ca00za9ea_read_release.py
```

Their explicit `--write` mode is repeatable and refuses changed existing bytes.
`--freeze-baseline` on the admission builder resolves only the pinned historical
source and verifies it against the previous immutable OpenAPI digest.

This closes E's admission blocker and admits `.9F`, not parent A.9 installed
acceptance or Stage B. E's numbered Playwright evidence remains valid because
E-A changes no UI or attendance business logic. `.9F` must rebuild the current
source images, review signed service trust and per-action user roles, verify
restricted HR/EOS routes/readiness and rehearse complete image/config rollback.
No OCI image build, Compose installed journey, DGX call, Checkpoint or Repository
Full Gate is claimed by E-A. Changes for E/E-A are not committed/pushed yet.
