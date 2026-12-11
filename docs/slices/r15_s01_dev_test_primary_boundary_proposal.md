# R15-S01 — development/test Rust Primary boundary decision

Status: **USER APPROVED; IMPLEMENTATION IN PROGRESS.** The requested Slice authorizes the
development/test Primary transition. This proposal concerns its missing Worker
execution, persisted identity and lifecycle-state contract. At the decision point no runtime, schema,
backend selection, admission or production setting had been changed. No local
NSL quality invocation has been consumed for R15-S01.

## Fixed baseline and structural evidence

Platform baseline: `1b8f6ed9ea95af80f570d9977e6f2322f07f384d` (R14 acceptance).
Preserve Oracle `28a949ec96581cbdc52c8133527b23bb5b72ee0a`, Rust Core
`8352c9eefd89d28ca242198fc2d14316a342b5fd`, parity lock SHA-256
`0b75d92fce9abbc420eaaaf560e729fc314713708bf6d890c33a523b4fb16074`,
the admitted historical Python wheel and all 50 existing Platform lock files.
The three existing native producers and their owned files remain immutable.

The Slice plan requires Rust Primary / Python Shadow-or-Oracle in development
and test, observing compilation, execution, approval, WRITE, idempotency,
commit, verification, audit, replay and Worker integration. It does not define
how native profiles/results enter the currently Python-specific Worker store.

Concrete findings:

1. `nsl_backend_profiles.py` admits only `NSL_V01_IN_PROCESS`,
   `NSL_V01_PROCESS_ISOLATED` and `NSL_V02_IN_PROCESS`. Its WRITE check requires
   the last Python profile. Migration `2514_ae_nsl_v02_profile.sql` likewise
   constrains persisted step bindings to those three names. Labeling native
   execution as one of these profiles would misstate its execution identity.
2. `nsl_read_backends.py`, migration `2204_ae_nsl_backend_run.sql` and READ
   result integration admit only READ lifecycle states. They do not support
   `SUSPENDED` or `RECONCILIATION_REQUIRED`. The generic executable-step state
   set contains WAITING and RECONCILIATION_REQUIRED, but ordinary finish/result
   protocols do not provide a native lifecycle mapping automatically.
3. The R14 protected host deliberately returns the private
   `{status: OBSERVED, view, path}` contract under `PROTECTED_WRITE_TEST`.
   This is qualified test observation, not a public Worker Result envelope.
   It must not be renamed or fabricated into a Primary Result. The frozen
   native integration library already provides Job/Result and progress types.
4. R14 bundle admission pins `nsl_read_backends.py` and existing host adapters,
   native sources and conformance inputs. Editing those files to reinterpret
   their existing mode would invalidate earlier immutable admissions.
5. R14's separate database installer protects ordinary migration head2517 and
   the existing MyBee activation/rollback inventory. A new ordinary migration
   or silent reuse of a Python binding would bypass that settled boundary.

## Recommended execution and selection contract

Add a separately admitted, Platform-owned native Primary host and an explicit
`DEV_TEST_RUST_PRIMARY` selection profile. The old three hosts/admissions retain
their exact bytes and meanings. Reuse frozen Core libraries and reviewed ports
through new adapters; add new source ownership and original-binary admission.

* Selection is allowed only by an explicit development/test composition.
  `local_mock` uses synthetic providers; actual WRITE is permitted only in the
  explicitly protected `test` environment with verified test DB identities.
  `staging_live`, production, absent/unknown profiles and missing admissions
  reject before mutable work. Production keeps Python selection.
* Rust owns compilation and the authoritative execution result. Retain public
  Job/Result envelope1.0 and the native Runtime Result1.0/1.1 models and limits.
  Emit actual native Results and ordered, safely bound progress events. Never
  turn the R14 OBSERVED view into a successful Worker Result.
* Python comparison is observational: independent authorized READ comparison,
  compilation/NSO-byte/hash comparison and offline/recorded WRITE replay.
  Python never performs a parallel live WRITE, reservation, claim or evidence
  mutation. Shadow errors/mismatches remain visible without replacing the Rust
  Primary result or causing a business retry.
* Native owns approval suspension/resume and approved execution with the
  actual durable ports, current principal/policy/intent bindings and existing
  cancellation/cleanup semantics. Preserve zero automatic WRITE retries;
  timeout is never commit-state evidence.
* Audit/Replay evidence comes from actual native event/snapshot/record
  production. Preserve hashes, full identities and strict replay consumption.
  Recorded WRITE replay invokes no live provider. Comparison rows do not
  substitute for actual audit or durable execution evidence.

## Recommended AE storage and lifecycle contract

Add AE-owned development/test native binding/run/result records and a separate
explicit, hash-bound test installer. Bind real plan, step, execution, business
operation, artifact, principal, admission and native profile identities. Do not
store a native run under a Python backend label, alter historical rows, modify
the ordinary migration inventory or weaken the existing profile/status checks.
An opt-in Worker composition uses the native records and adapters; existing
Python compositions retain their contracts.

| Native observation | Development/test Worker handling |
| --- | --- |
| Approval SUSPENDED | Retain native SUSPENDED Result and checkpoint; durable AE WAITING handoff; no terminal success or provider call |
| Approved resume | Current principal/proof/intent checks and atomic claim/release/consume before one native dispatch |
| UNKNOWN_COMMIT_STATE / RECONCILIATION_REQUIRED | Preserve original native outcome and actual AE reconciliation state; no BLOCKED/success substitution and no automatic WRITE retry |
| COMMITTED with failed/unknown verification | Preserve COMMITTED and verification/evidence; retain required reconciliation handling |
| Normal completion/failure/cancellation | Preserve native Result, bounded diagnostics, commit/verification fields and exact evidence references in the corresponding Worker outcome |
| Unsupported/mismatched identity or lifecycle | Reject with the existing safe typed-error conventions before invalid storage/publication; never silently map to another lifecycle |

This is the important decision: admit a new native Worker/persistence contract
instead of changing the interpretation of existing Python records or R14 test
observations. Implementation must verify exact transitions against the real AE
Worker APIs; any further incompatible state behavior remains a stop condition.

## Implementation and acceptance after the decision

Expected additions: native Primary host, Platform host adapter, AE opt-in
selection/Worker and native persistence adapters, explicit test schema installer,
new bundle/admission, tests and evidence. Existing unpinned composition hooks
may gain an explicit test-only injection point after their baseline regression;
old producer-owned files and ordinary routing remain unchanged.

Required representative flows use the already approved isolated PostgreSQL
provisioning pattern and real owning EOS/OA/WC services: Voucher Draft, current
Project Application approval/materialization and deactivate, membership
ADD/ADD_MANY/REMOVE, approval wait/resume, duplicate/conflict, actual response
loss after commit, verification failure/revocation and trust rejection. Exercise
the actual Worker selection, binding, execution and durable result path rather
than only calling the R14 host test facade. Assert expected state and owned
resource cleanup. Do not claim a production multi-process Golden Journey.

Also verify both language versions, Rust compile/NSO/hash parity, authorized
READ and safe Python Shadow, actual audit/recorded replay, progress/result
bindings, profile/admission/tenant negatives, no cross-profile fallback, and
zero duplicate live WRITE or automatic retry.

Run the existing full Platform risk Checkpoint with new per-file coverage gates,
the exactly-once NSL local quality command, frozen parity/Oracle/security gates,
separate Core/new-host Rust coverage, and Linux/Windows producer plus original
artifact admission CI. Real PostgreSQL acceptance runs explicitly on Linux;
Windows skips are not live acceptance. Commit/push only after mandatory gates.

Requirement scope: NSL-RUST-CUT-002/CUT-008, artifact and wire/Worker integration,
WRITE/idempotency/commit/verification, approval/checkpoint, Audit/Replay.
No frozen global traceability baseline is rewritten and R15-S02 is not started.


## Implementation closure

User-approved contract implemented and verified in R15-S01. The pre-decision
observations above are historical. See [final acceptance](r15_s01_native_primary.md#final-verification)
and [machine-readable evidence](r15_s01_acceptance.json) for original-artifact
CI, current authority, immutable Result delivery and cleanup proof.
