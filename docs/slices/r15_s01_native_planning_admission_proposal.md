# R15-S01 — native planning admission decision

Status: **USER APPROVED — IMPLEMENTATION IN PROGRESS.** The separate native execution/AE storage
contract was approved and initial implementation is in progress. A further
planning-contract boundary was found before protected E2E qualification. No
production setting, original admission, ordinary planner behavior or old native producer
source has been changed. The shared planner now has explicit validator injection
seams; before/after legacy regression154PASS. No R15-S01 commit/push has occurred.

## Observed implementation and verification

The new host builds with the frozen Core and the same 55 registry versions and
checksums. It produces an actual native RuntimeResultEnvelope and AuditRecorder
event, requires hash-bound durable snapshot/result acknowledgements, and does
not emit terminal completion for WAITING_FOR_APPROVAL. New AE records retain
native identity and authenticate encrypted payloads; WAITING and reconciliation
use distinct existing AE states rather than Python labels or BLOCKED aliases.

Initial regression: **85 passed** (72 existing Worker/engine/composition tests,
8 native boundary cases and5 new Worker cases). The native Worker unit uses the
real RuntimeJob Queue and real Step/Result models over a disposable SQLite
fixture, with recorded synthetic ports. It proves a waiting/resume/completion
storage path, not actual PostgreSQL/provider acceptance or planner admission.
No full quality, Rust coverage or R15 CI result is claimed. The exactly-once NSL
quality command remains unused in this Slice.

## New structural finding

The preceding execution/storage decision is insufficient to make an ordinary
AE planned LOCAL_SKILL select the native backend:

* `executable_plans._compile_step` copies the admitted capability's
  `local_skill_binding` into the canonical compiled step and its contract hash.
* `executable_plans._validate_compiled_steps` requires a LOCAL_SKILL binding
  accepted by `planning_capabilities.validate_local_skill_binding`. Exact
  capability ID and version must match; the executable plan contract is not
  merely a collection of database foreign keys.
* Those current binding/profile contracts admit the existing Python backend
  names. Changing only native execution/run storage does not add a legal native
  planning capability or an admitted canonical step contract.
* The initial isolated unit inserts its native selector directly into a unit
  Step row. That is appropriate only for testing the downstream Worker seam;
  it cannot substitute for the required compile/plan/dispatch E2E path.
* Existing generic dispatcher code also normalizes legacy backend profiles.
  The dedicated native assignment source safely uses capability-aware Queue
  filtering, but the upstream plan still needs a real, versioned native binding
  and a profile-specific admission context.

We must neither execute Rust under a Python binding label nor weaken ordinary
planning validation, hand-edit an application plan into acceptance, or treat
synthetic planning rows as a passed end-to-end admission.

## Recommended additional contract

Add an explicitly versioned **development/test native Skill binding and planning
admission**. Its concrete model binds the native profile, exact artifact and
Skill, producer/admission identity, language/IR support, current principal and
declared capability/version to the canonical executable step. The dedicated
development/test composition supplies this admission before creating a runnable
native plan/Queue job; no NSL Source, Job flag or ordinary production request can
self-enable it.

Keep legacy binding schemas, default planner validation, ordinary backend
selection and prior admissions unchanged. Support the new contract through
profile-specific planning/validation adapters and explicit opt-in composition
hooks. If any shared planning function needs an extension, its default legacy
path must retain the current behavior, with before/after regression evidence.
Use a distinct nested/private binding version rather than reinterpreting an
old Python binding or silently treating an unsupported native value as valid.
The exact persisted plan representation must pass its declared schema and
canonical hash contract; a version mismatch in existing ordinary tables must
be handled through the separate approved test installation/storage boundary,
never by disabling or globally relaxing a constraint.

The first approved native execution/store contract remains in force:

* Oracle28a949e, Core8352c9e and parity lock remain frozen; all50 existing
  Platform locks and original native producer-owned files are preserved.
* Only the explicit development/test native composition selects Rust Primary;
  staging_live/production and missing/invalid admission reject. No automatic
  Python fallback or parallel Python WRITE is introduced.
* Native results, WAITING, RECONCILIATION_REQUIRED, claim/receipt/verification
  evidence and zero automatic WRITE retry retain their actual meanings.
* Python remains observational through READ/compile comparison and recorded
  WRITE replay. New planning admission confers no provider permission beyond
  the independently checked actual principal, contract and approval/WRITE ports.

## Required acceptance after this decision

1. Build and admit a native capability and exact Skill binding through the
   real development/test planning adapter, with schema/version/hash checks.
2. Compile/validate/persist the resulting plan and native binding, enqueue and
   claim only its exact native profile, then execute the actual Worker path.
3. Verify stale or mismatched capability, version, profile, artifact/admission,
   principal and step hashes reject before a provider call. Ordinary planning
   must continue to reject unadmitted native bindings.
4. Complete actual protected PostgreSQL/EOS/OA/WC business flows and native
   compilation, Result/progress, audit/replay and duplicate/uncertainty tests.
   Unit fixture seeding is not used as planning acceptance evidence.
5. Finish the original full regression, quality, separate Rust coverage and
   Linux/Windows producer/original-binary admission gates before completion.

This question concerns the additional shared planning/capability contract.
It does not ask to reconfirm the already approved Rust Primary development/test
transition or the separate execution/storage design. R15-S02 remains untouched.

User decision: development/test native planning admission approved. The default
legacy validators remain closed; native composition supplies explicit validators.

Current implementation note: migration2203 already supports outer capability/
executable-plan1.2. No existing DB constraint was relaxed. The separately
versioned nested native binding is validated only by the admitted composition.
Actual protected PostgreSQL plan repositories→Queue→Worker have been exercised.


## Implementation closure

User-approved contract implemented and verified in R15-S01. The pre-decision
observations above are historical. See [final acceptance](r15_s01_native_primary.md#final-verification)
and [machine-readable evidence](r15_s01_acceptance.json) for original-artifact
CI, current authority, immutable Result delivery and cleanup proof.
