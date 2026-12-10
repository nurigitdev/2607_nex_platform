# R14-S03 — WRITE Shadow without duplicate side effects

Status: COMPLETE for R14-S03 observational WRITE Shadow; Python remains Primary.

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

| Requirement | Slice status | Verification ID / evidence |
| --- | --- | --- |
| NSL-RUST-CUT-001 | R14-S03 boundary qualified; operational cutover remains later | `test_actual_primary_models_are_compared_without_duplicate_write`, `test_actual_platform_evidence_tables_are_not_reserved_or_written_by_shadow` |
| NSL-RUST-CUT-008, NSL-RUST-DIFF-010 | R14-S03 exact comparison qualified; frozen differences stay explicit | `test_exact_oracle_source_archive_and_request_observations` (24 cases), replay/transport mismatch tests |
| NSL-RUST-WRITE-002/003/008/010 | R14-S03 frozen binding/guard/request integration qualified | Primary/native model and approval/scope/CHECK/policy rejection tests; `tests/unit.rs` |
| NSL-RUST-IDEM-005 | R14-S03 conflict rejection qualified | `test_conflicting_payload_preserves_original_rejection_and_no_provider`; REUSED/PENDING separately retain approved R8-S04 disposition behavior |
| NSL-RUST-ART-001..007 | R14-S03 additive bundle/admission qualified | `test_admission_requires_external_digest_and_exact_code_binary_parent_bindings`, exact producer metadata/tamper tests and original-binary admission CI |

These are Slice verification statuses, not a new global SRS rebaseline or
production E2E acceptance. Protected live Rust WRITE remains R14-S04.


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
**3,084/3,146 = 98.03%**, zero LLVM warnings. The completed producer and original-binary
admission identities are recorded below.

## Completed artifact and CI evidence

* Platform producer: [`1f206d1ef30b380be5846363b6a8335af45f29f8`](https://github.com/nurigitdev/2607_nex_platform/commit/1f206d1ef30b380be5846363b6a8335af45f29f8),
  tree `538f7c16b5dcdbb9f38ff2e16bd65ed41f653600`.
* [Producer CI 48482505693](https://github.com/nurigitdev/2607_nex_platform/actions/runs/48482505693):
  first attempt PASS, Linux and Windows. Each OS passes the 115-test focused
  regression, including all 24 fixed-Oracle observations. Native unit tests,
  fmt, strict Clippy, locked dependency review and both immutable builds pass.
  CI's separate host coverage exactly reproduces 95.60% / 95.16%, with zero
  LLVM warnings; all four changed Python source scopes are 100.00% / 100.00%.
* Additive admission:
  [`nsl-rust-write-shadow-v1-1f206d1ef30b380be5846363b6a8335af45f29f8.json`](../../deployment/locks/nsl-rust-write-shadow-v1-1f206d1ef30b380be5846363b6a8335af45f29f8.json),
  SHA-256 `868180f94a3df20385c7205115b6af5f80cfd383d16d7e43a0902e11d744e81f`.
* [Original-binary admission CI 48483819790](https://github.com/nurigitdev/2607_nex_platform/actions/runs/48483819790):
  PASS, Linux and Windows, at metadata commit
  `f229d1e04692ed1b612066195095125c231a0e9d`. It downloads and verifies the
  original producer artifacts, installs the exact historical Primary wheel
  and runs all 115 focused tests against each original release executable.
  It neither rebuilds binaries nor relabels their producer identity.
* The original Linux CI executable also passes all 115 focused tests on the
  local Ubuntu 20.04 / glibc 2.31 machine. Production ABI smoke runs in the
  pinned glibc 2.31 container with network disabled. The two independently
  packaged tar files and a third independent local repack have identical
  bytes and SHA-256 for each target.

| Target | Original binary SHA-256 | Original GitHub artifact |
| --- | --- | --- |
| x86_64-unknown-linux-gnu | `afc68dccf5ae1cbe4529522395ec9c684275eb0ddb37ded4bed31d452e5e7830` | `16371641528` |
| x86_64-pc-windows-msvc | `db635dd1c8979aeb2c717eaa72ed6e5c3bd3785997dd5f9e04db352f00e90180` | `16370953184` |

Initial admission run
[48483560722](https://github.com/nurigitdev/2607_nex_platform/actions/runs/48483560722)
passed Linux but rejected Windows before execution: the newly owned, unchanged
`nsl_read_backends.py` had no explicit checkout EOL and became CRLF. A real
`core.autocrlf=true` checkout reproduced the digest mismatch; explicit LF
restores the exact producer Git blob. Only `.gitattributes` and the metadata
workflow trigger changed. The admission, source file contents, producer and
both original bundles retain their original bytes and identities. The failed
run is preserved, and the successful follow-up does not admit its outputs.

The final metadata/docs commits preserve all 28 producer-owned files. All 40
pre-existing Platform lock/reference files, the original Oracle and parity
locks, NSL Cargo.lock and NSL HEAD `3100ccf58ff70658e3bc08f4670af2f9895ad8ae`
remain unchanged. Machine evidence is retained under
`reports/r14-s03/`, `reports/write-producer-48482505693/` and
`reports/write-admission-48483819790/`. No R14-S04 work is included.
