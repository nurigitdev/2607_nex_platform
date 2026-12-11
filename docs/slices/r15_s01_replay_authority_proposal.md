# R15-S01 — explicit Replay authority decision

Status: **USER APPROVED — IMPLEMENTATION IN PROGRESS**. Native planning admission was approved and
implemented. This question concerns an additional data-access permission, not
that earlier execution/storage/planning decision. R15-S01 is not complete.

## Reproduced boundary

The exact original protected fixture principal has `nsl:skill:execute` and
business READ/WRITE scopes but no `nsl:replay:read`. Core8352c9e implements
`SnapshotPrincipal` for the existing `ExecutionPrincipal` and requires the exact
`SnapshotOperation::Read.required_scope()` (`nsl:replay:read`). A real snapshot
put/get test using this principal returns `SnapshotErrorKind::Scope`, safe path
`$.principal.scopes`, and no diagnostic code. It is not a compilation or provider
permission, and execution authorization must not imply historical data access.

Evidence: native unit
`replay_read_permission_is_not_implied_by_execution_or_write_scopes`, PASS;
`/tmp/r15-s01-replay-permission.log` (local, not CI evidence). Core source:
`nsl-runtime/src/snapshot_access.rs` and `nsl-audit/src/snapshot.rs` at8352c9e.
Neither source has been changed.

## Concrete recommended contract

* Preserve Oracle28a949e, Core8352c9e, parity lock, old admissions and all ordinary
  routing/role defaults. No Source, public Job1.0 field or caller-provided scope
  can enable Replay or select the native profile.
* In the uniquely owned R15-S01 PostgreSQL test namespaces only, explicitly
  grant `nsl:replay:read` to the test requester through the real OA membership
  API. Do not add it to every test role/approver or derive it from WRITE scopes.
  The normal current-OA revision, exact subject/tenant and verified-principal
  checks still apply when constructing the Job and when accessing a snapshot.
* Native Replay and observational Python Replay use this same actual current
  principal, classification policy and bounded retention. Neither host may add
  scopes to an already verified principal or substitute a privileged service
  principal. The historical principal recorded in an artifact is evidence,
  never present authorization.
* A separate host-owned dev/test admission enables comparison. Missing/revoked
  scope and cross-tenant requests fail with a safe path and no diagnostic code
  before a snapshot value is disclosed. Negative cases must prove no access
  and no automatic scope grant, alongside normal authorized Replay cases.
* READ/compile comparisons and recorded WRITE Replay remain observational;
  Replay has no live WRITE delegate. A comparison refusal/failure is retained
  separately and does not replace the authoritative Primary result, infer
  commit state, trigger Python fallback or retry WRITE. Acceptance cannot claim
  complete Replay coverage when comparison was unauthorized or omitted.
* Persisted comparison evidence remains encrypted in the dedicated test store;
  retain exact identities/hash bindings and the existing native data-handling
  defaults. Finish actual durable Snapshot/Replay adapters and independent
  checks before claiming R15-S01 acceptance.

The alternative is to retain today's permissions and stop before full R15-S01
acceptance. READ/compile-only observation cannot be reported as completed
recorded WRITE Replay qualification.

## Verified work before this decision

* Existing planning regression154PASS before and after the explicit injection
  seam; new binding/planning cases33PASS. Default validators reject native
  bindings; exact native identity and admission are bound into step hashes.
* Native boundary/Worker/planning focused suite46PASS. Native original boundary
  suite10PASS, including bounded frame/dependency mutations (199.71seconds).
  Additional Replay permission unit1PASS. No original fixture overwritten.
* Actual PostgreSQL native compile→real planning repositories→Queue→Worker:
  voucher success plus5 failure modes,6PASS. Genuine WAITING, native Result,
  COMMITTED/VERIFIED and uncertain-commit reconciliation are retained; live
  WRITE is not duplicated. Additional Project workflow1PASS: application,
  committee approval and actual Project creation, membership operations,
  deactivation and direct-CREATE retirement rejection.
* Native compilation bytes, semantic hash and source bundle hash match the
  observational Python compiler before signing the native bytes into a package.
  This local comparison is not a replacement for fresh pinned-Oracle/CI gates.

Full Platform/NSL quality, final Rust coverage, producer/admission and
Linux/Windows CI have not run for R15-S01. No R15 commit/push. R15-S02 untouched.

Decision checkpoint: combined legacy/new suite **279PASS / 0FAIL** (41.08seconds);
stable1.99.1 `cargo fmt --check` and `cargo clippy --all-targets -- -D warnings`
PASS. Verified315original producer-owned sources and50locks byte-identical to
baseline1b8f6ed, Oracle/parity hashes unchanged. Only this invocation’s labeled
PostgreSQL container/volume and private connection credentials were removed;
all uniquely created service schemas were removed by their fixtures.

User approved explicit Replay read permission for only the isolated test requester.


## Implementation closure

User-approved contract implemented and verified in R15-S01. The pre-decision
observations above are historical. See [final acceptance](r15_s01_native_primary.md#final-verification)
and [machine-readable evidence](r15_s01_acceptance.json) for original-artifact
CI, current authority, immutable Result delivery and cleanup proof.
