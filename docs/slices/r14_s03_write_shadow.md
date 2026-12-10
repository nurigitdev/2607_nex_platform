# R14-S03 — WRITE Shadow without duplicate side effects

Status: implementation and local qualification in progress; new host not admitted.

The user approved post-execution comparison against validated Primary
observations, strictly recorded READ replay and preservation of the original
Primary result or exception. No Shadow failure/mismatch may change that result,
infer business commit/rollback, or cause an automatic WRITE retry. Python remains
the sole live WRITE owner. This Slice does not switch a production backend or
implement R14-S04 protected live Rust WRITE.

## Ownership and execution boundary

The AE facade `nsl_write_shadow` composes the existing
`NslControlledWriteIntegration`. An optional observation sink records actual
request, policy decision, guard, reservation and prepared request stages; its
errors cannot alter Primary control flow. The default path has no observer.
Concrete NSL model inspection, bounded detached snapshots, issuer/read/provider
instrumentation and the separate child transport remain in Platform host
adapters outside AE's public NSL import boundary. Primary delegates are called
once and their original values/exceptions are preserved.

The recorder admits real NSL models, validates READ request/result identifiers,
contract/types/classification/value/hash before retention, and captures the
actual issuer verifier result. Failed or oversized captures are discarded,
preserve the first fixed safe error path and cause observational failure.
Snapshots are detached at their original observation time. The recorder is
sealed before child input is built. Raw business payloads, approval proof and
provider messages are not copied into the public comparison report.

The separate native host uses immutable NSL libraries at
`8352c9eefd89d28ca242198fc2d14316a342b5fd`. It accepts one bounded private
observation frame bound to a host-owned input SHA-256. Its production signed
package/trust preflight and explicit trust profile bind the original
package/NSO/semantic/tenant/publisher/key/policy identities. Frozen
`prepare_controlled` recomputes the READ/CHECK prefix and WriteIntent.
Recorded READ consumption is strict and checks full request/result identities,
argument envelopes and current contract validation before returning a value.
The original evaluated time is used for approval/policy/precondition TTL and
idempotency retention comparison, rather than retroactively expiring a completed
Primary attempt. No claim, resume consumption, reservation, publication or
WRITE evidence persistence service is injected into this host.

Native validation then checks all approval identities and recorded issuer
verification, actual contract/scope, policy and preconditions, derived idempotency
identity/retention and the original reservation acknowledgement. On CREATED it
builds only the expected request semantic view. There is no live
`WriteExecutionPort` implementation, provider configuration/dispatch, storage
adapter or business retry path. The private response is a WRITE Shadow
observation, not a fabricated ExecutionResult/commit outcome.

The reviewed R14-S02 OS transport retains one end-to-end deadline for input,
output and process exit, bounded output, separate cleanup and zero retry. The
native outer async future is heap-allocated, preserving the established execution
stack policy. Linux bundles retain the pinned glibc 2.31 build/smoke environment;
its smoke has network disabled and evaluates only the signed synthetic input.

## Explicit comparison semantics and existing approved differences

Normal cases compare the entire canonical expected request, including argument
values/types/classification/presence/completeness/provenance, every identity,
precondition and trace reference. CHECK prefix status/completeness/checks/error
and actual guard decisions are also compared. Mismatches are visible; Shadow
never replaces the authoritative Primary value.

Python constructs a candidate before its final eligibility gate. If that gate
blocks and no Primary provider is called, the candidate is explicitly reported
as non-executable and its hash is retained separately; native stops at the same
blocked decision. This does not conceal a dispatched request.

The frozen parity policy already contains
`R8-S04-RESERVATION-DISPOSITION`. The original Python builder ignores REUSED's
business result reference and can enter its provider; Rust returns REUSED or
PENDING without a new provider/storage path. R14-S03 preserves both observations.
Only those two exact native dispositions may be classified
`APPROVED_DIFFERENCE`: original REUSED evidence/reference must match the phase,
all native bindings/guard/retention must pass, and the native independently built
Oracle *comparison model* must match every Primary candidate field. It is not a
CREATED preparation or durable capability. Every other mismatch remains a
mismatch. No new parity exception or Python semantic patch is introduced.
CONFLICT retains its original rejection; no provider is entered.

## Fixed identities and artifact admission

Preserve Behavioral Oracle `28a949ec96581cbdc52c8133527b23bb5b72ee0a` and parity
lock SHA-256 `0b75d92fce9abbc420eaaaf560e729fc314713708bf6d890c33a523b4fb16074`.
The historical Primary wheel remains the 194,319-byte `d53658e` wheel with SHA-256
`a89ce5fde1a32749565ba0906a2f1faf1d440ff6db2dfc07c0b2a581378507cb`.
Original R14-S01 admission and R14-S02 READ host/source/admission are untouched.
The new immutable entry is WRITE_SHADOW_ONLY, PYTHON Primary, live WRITE disabled,
production Primary disabled. Both target bundles must bind exact producer source,
all owned code/conformance inputs, Cargo.lock, compiler, binary, original corpus
and parent parity/READ admission. All 55 registry versions/origins/checksums and
all NSL Git revisions remain the frozen ones. Metadata follow-up cannot relabel
producer binaries or change owned source.

## Verification scope

The new synthetic corpus contains 24 observations generated from an untouched
archive of the exact Oracle source: CREATE/CREATE_DRAFT/UPDATE, CREATED,
REUSED/PENDING, conflict, policy denial, CHECK failure, expired approval and
invalid issuer proof. It records the Oracle source-file hashes, collector/support
hashes, environment and exact fixture digest. It is unit evidence, not a live
approval, protected provider receipt or operational trust admission.

Focused tests also cover current principal/scope binding, recorded READ failures,
replay mismatch/unconsumed calls, post-WRITE read drift, malformed child output,
credentials, byte limits, timeout/cleanup, observation delivery failure, and
preservation of committed/not-committed/unknown values and Primary exception
identity. Actual Platform SQLite idempotency and WRITE evidence adapters verify
that each Primary row is stored once and Shadow stores/reserves nothing.
Production PostgreSQL/Golden Journey/live WRITE acceptance remains R14-S04.

Platform risk escalation requires the unchanged Checkpoint Gate and per-file
95% statement / 94% branch. Native host coverage is reported separately over all
five `src` files using the frozen qualified per-executable LLVM collector, no
scope exclusions. Immutable Core keeps its 99% / 98% gate and separate report.
The NSL local quality command runs exactly once in this Slice.

| Requirement | R14-S03 scope | Evidence |
| --- | --- | --- |
| NSL-RUST-CUT-001 | Stage 1 WRITE observational boundary; no cutover | Primary preservation / zero native provider, reservation, claim and persistence |
| NSL-RUST-CUT-008 | Exact normal comparison; explicit frozen exception only | 24 Oracle cases / request and prefix equality / mismatch negatives |
| NSL-RUST-WRITE-002/003/008/010 | Reuse frozen approval/intent/guard/request bindings | Native host and original model boundary tests |
| NSL-RUST-IDEM-005, NSL-RUST-DIFF-010 | Preserve approved R8-S04 dispositions | Exact REUSED/PENDING exception predicate and original rejection cases |
| NSL-RUST-ART-001..007 | Additive host identity; preserve existing artifacts | Producer/bundle/admission checks and tampering tests |

Final counts, coverage and exact CI/producer/admission identities will be added
after their actual completion. Detailed machine reports remain under reports/.


Local Checkpoint command (isolated admitted-wheel Platform environment):

```bash
PATH="$PWD/.venv-qualified/bin:$PATH" PYTHON_BIN=.venv-qualified/bin/python \
  scripts/quality/run_checkpoint_gate.sh \
  --test tests/test_ae_r14_s03_write_shadow.py \
  --test tests/test_r14_s03_host_bundle.py \
  --coverage-target services/nex-ae-api/nex_ae_api/nsl_write_shadow.py \
  --coverage-target services/nex-ae-api/nex_ae_api/nsl_controlled_write_integration.py \
  --coverage-target services/_shared/nex_nsl_write_observation.py \
  --coverage-target services/_shared/nex_nsl_write_shadow.py
```

Result: **23,362 passed / 0 failed / 192 protected skips**, all **6/6** commands
PASS in **1,244.098 s**. Aggregate statement **98.27%**, branch **96.77%**; each
of the four explicit changed-source scopes is **100.00% / 100.00%**. Contracts:
274 schemas, 320 positive / 260 negative examples, 10 OpenAPI files. Journey
and product dependency audits have zero findings. Protected PostgreSQL / live
WRITE acceptance is not claimed. Baseline targeted regression was **115 PASS**;
final focused regression is **115 PASS**, including original integration tests.
The exact Oracle archive's **65 source files** match their original Git blobs.

Native fmt / strict Clippy pass. Its separate qualified coverage is
**1,130/1,182 = 95.60% statement-line proxy** and **118/124 = 95.16% branch**,
zero LLVM warnings, all five `src` files included. Final source and conformance
input hashes are verified. Immutable NSL local quality ran exactly once:
**2,391 PASS**, Python **99.28% / 98.11%**. Fresh immutable Core Linux/Windows
Rust CI is [48478889952](https://github.com/nurigitdev/2608_nsl/actions/runs/48478889952),
Python CI is [48478972568](https://github.com/nurigitdev/2608_nsl/actions/runs/48478972568),
both PASS. Fresh Core coverage remains **22,532/22,759 = 99.00%** and
**3,084/3,146 = 98.03%**, zero LLVM warnings. The new producer and original-binary
admission CI identities remain pending at this source commit.
