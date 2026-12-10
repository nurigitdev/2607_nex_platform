# R14-S03 — WRITE Shadow boundary proposal

Status: APPROVED by the user: post-execution comparison / recorded READ replay / Primary outcome preservation. Implementation follows in r14_s03_write_shadow.md.

## Fixed scope and source

The Slice plan requires trust/preflight, READ/CHECK prefix, WriteIntent,
approval binding, policy/precondition checks, idempotency identity and the
expected WriteCallRequest semantic view. Python Primary alone may call the
live WRITE provider. This proposal does not cover R14-S04 live Rust WRITE.

Preserve Oracle `28a949ec96581cbdc52c8133527b23bb5b72ee0a`, frozen native
libraries `8352c9eefd89d28ca242198fc2d14316a342b5fd`, parity lock SHA-256
`0b75d92fce9abbc420eaaaf560e729fc314713708bf6d890c33a523b4fb16074`, the
historical `d53658e` Python wheel and all R14-S01/R14-S02 admission entries.
Platform starting commit: `5bc134fa5df1d4bdce2f218c7ae75003cd591d47`.

## Structural findings

* The R14-S02 executable explicitly rejects WRITE contracts and packages.
  Changing that source would invalidate its immutable READ admission. R14-S03
  therefore needs a separate host and additive admission entry.
* `NslControlledWriteIntegration.execute` calls current policy, the durable
  idempotency reservation, WRITE_REQUESTED persistence, the Python WRITE port
  and optional verification. Reusing its live storage adapters in Shadow
  would mutate shared state even without a business provider call.
* `SqlAlchemyNslIdempotencyEvidencePort.reserve` inserts/commits reservation
  state. A second reservation after Primary can observe PENDING rather than
  Primary's original CREATED disposition. Shadow must not reserve again.
* Frozen native `RuntimeEngine.prepare_controlled` returns a prefix context,
  checkpoint and independently calculated WriteIntent without a WRITE port.
  `ApprovalEvidenceValidator`, `WriteGuard`, idempotency identity/retention
  validation and `WriteCallRequestBuilder` are separately callable.
* Frozen `execute_approved` proceeds through reservation, requested-record
  persistence and provider invocation. It is not an observational stop point
  and will not be used to manufacture a dummy commit outcome.

## Approved execution contract

Keep Primary's outcome authoritative and perform a bounded observational
comparison after its execution. Shadow failures or mismatches are comparison
failures; they cannot change the original outcome, infer commit/rollback,
create approval authority, or cause a business WRITE retry.

Capture immutable, validated observations from the actual Primary path:
ordered READ requests/results, original structured input and principal,
Skill/package/contract identities, approval issuer verification and bindings,
policy decision, preconditions, evaluated time, and the original idempotency
reservation disposition/evidence and expected WRITE request, when reached.
These observations must come from the real bound adapters, not arbitrary
caller-created ALLOW/CREATED/approved flags.

Replay the recorded READs strictly in native Shadow, including argument,
contract, result identity/type/classification/hash and ordered consumption
checks. This avoids comparing a READ taken before the Primary WRITE with an
independent READ taken after that WRITE. Independent current provider READ
coverage remains the separate, completed R14-S02 boundary.

Recompute prefix/CHECK/WriteIntent using the frozen Runtime. Validate the
recorded approval bindings/TTL and issuer verification, policy/precondition
bindings, idempotency identity/retention and original reservation outcome.
Build an expected request only if the corresponding validated path reaches
CREATED. Duplicate/pending/denied/expired paths must stay non-executable and
compare their real dispositions. No production claim/consume, reserve,
checkpoint/approval publication or WRITE evidence persistence runs in Shadow.
A captured reservation is comparison evidence, not authority for another call.

The new host accepts only a bounded, credential-free private observation
protocol tied to the exact Job/context/package and authenticated host input.
It returns a separate WRITE Shadow observation, not a fabricated public
ExecutionResult or UNKNOWN_COMMIT_STATE. There is no live WRITE provider
configuration, implementation, dispatch operation or retry path. Reports
retain validated identities, hashes, safe field paths and comparison status;
raw payloads, proofs and provider messages are not copied into public reports.
AE retains its public NSL import boundary and delegates concrete construction
to a Platform-owned adapter, as approved for R14-S02.

## Planned verification after the decision

* Python actual WRITE calls: preserve the original attempt/disposition behavior;
  native live WRITE calls: always zero. REUSED/PENDING retain the existing
  approved R8-S04 difference, as described in the implementation note.
* Exact READ replay consumption, trust and input tampering, approval identity
  and TTL boundaries, policy/precondition mismatch, idempotency identity,
  retention, original reservation outcome and expected request comparison.
* Primary committed/not-committed/unknown outcomes remain unchanged when
  Shadow mismatches, times out, fails decoding or fails cleanup; no retries.
* Oracle comparison and explicit native hardening differences remain visible.
* Platform risk-escalated Checkpoint and changed-file coverage gates, existing
  immutable NSL quality gates, separate native host statement/branch coverage,
  Linux/Windows producer and original-binary admission CI.

## Requirement scope

NSL-RUST-CUT-001: Stage 1 WRITE observational comparison only; no cutover.
NSL-RUST-CUT-008: semantic differences are recorded, not concealed.
NSL-RUST-ART-001..007: preserve original identities; separately pin new host.

This document retains the approved design decision. Implementation and final
verification status are recorded separately in r14_s03_write_shadow.md.
