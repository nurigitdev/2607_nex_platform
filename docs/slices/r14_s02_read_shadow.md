# R14-S02 — Python Primary / Rust Shadow READ

Status: COMPLETE for R14-S02 READ Shadow; Python remains Primary.

The explicit AE READ comparison facade accepts one canonical PlanStep request,
its bound ContextProjection and verified Skill artifact. The Python Primary
runs against the historical Platform-admitted `d53658e` wheel. A new
Platform-owned READ-only executable uses the immutable Rust libraries at
`8352c9eefd89d28ca242198fc2d14316a342b5fd`. Both execute independent provider
READs under the same verified principal, scopes and authorization reference.
Python's full Result envelope remains authoritative. Shadow output is compared
and is never substituted. No default backend routing or production cutover is
introduced by this Slice.

## Ownership and artifact identities

AE projects the existing public Job 1.0 using `nsl.api`. Its source retains the
existing `nsl.api` / `nsl.process_isolation` import boundary. The Platform-owned
READ host adapter under `services/_shared` owns concrete NSL package, catalog,
Core validation, Runtime and provider port construction. Detached Job/Result
JSON and registered provider callables cross this adapter; it does not depend
on AE models. The ordinary v0.1 backend persistence schema is preserved.
Public Result envelope 1.0 carries Runtime Result 1.0 or 1.1 for NSL 0.1/0.2.

The Behavioral Oracle remains `28a949ec96581cbdc52c8133527b23bb5b72ee0a`.
The original parity lock SHA-256 remains
`0b75d92fce9abbc420eaaaf560e729fc314713708bf6d890c33a523b4fb16074`.
The three original Python wheel locks, the original Rust bundles and the
R14-S01 admission remain byte-identical. The Primary wheel is the distinct
194,319-byte `d53658e` artifact with SHA-256
`a89ce5fde1a32749565ba0906a2f1faf1d440ff6db2dfc07c0b2a581378507cb`.

The additive host bundle binds the Platform producer commit/tree, owned Rust
and Python source hashes, Cargo.lock, exact compiler, binary digest/size and
parent parity identity. All 55 registry dependencies retain the original
versions, origins and checksums. All NSL Git dependencies use the exact frozen
revision. Linux retains the approved glibc 2.31 minimum and pinned OCI build /
runtime-smoke images; Windows uses the pinned MSVC target. Independent tar
repacking must preserve every byte and SHA-256. A separate externally pinned
admission record validates both target manifests and current owned source
hashes. Follow-up evidence commits do not relabel the producer binaries.

## READ and safety boundary

A per-execution loopback broker authenticates a private random nonce and binds
each call to Job hash, ContextProjection hash, execution/invocation/node IDs,
principal, scope decision, exact contract and the signed Skill's READ node.
Tenant/requester arguments must match the verified principal. The existing
provider performs current business/resource authorization independently for
each runtime. There is no WRITE provider port; WRITE contracts and Skill nodes
are rejected before Primary execution. Invocation duplication and bounded
call/frame limits fail closed without retries.

The common comparison retains values, types, classifications, completeness,
status, diagnostics, checks and resource counters. Only runtime schema version,
execution identity (validated separately) and observation-specific provenance
are removed from the semantic view. Authority comparison retains full call
identifiers, argument/principal/context hashes and error disposition. Data
movement between independent READs is recorded as a mismatch and leaves the
Primary result unchanged. Reports contain hashes and validated identifiers;
raw provider messages, credentials and business payloads are not copied.

The user approved two explicit hardenings while preserving the Oracle:

* Provider error codes are also screened with existing Core credential rules
  before event storage or return. An offending code causes a safe-path
  `ReadShadowError` without diagnostic code; the offending event and final
  result are not published. The broker remains failed and does not retry.
* Concrete NSL construction/validation belongs to the Platform READ host
  adapter. AE continues to use only the existing public NSL API boundary.

The child transport retains the reviewed single end-to-end deadline across
stdin delivery, bounded stdout/stderr and process exit. Timeout never releases
a late result. Cleanup has its own budget and is reported separately. Tool
cancellation is explicitly signalled and provider completion is awaited;
late values and cleanup errors are preserved. Timeout does not infer commit
state. These READ-only boundaries do not implement WRITE Shadow (R14-S03).

## Verification and traceability

The original signed READ rows for NSL 0.1 and 0.2 are copied with frozen Git
blob provenance. Both the Python Primary and native host Result bytes / SHA-256
match their Oracle `28a949e` envelopes exactly, including validated identities.

Focused tests cover both language versions, success, missing execution/tool
scopes, CHECK outcomes, provider errors, data drift, explicit cancellation,
malformed broker frames, identity/contract/tenant splicing, credentials in
provider error codes and immutable bundle/admission tampering. A real EOS HTTP
app with its actual SQLite repository receives two independent GETs, with the
same tenant and subject. Current authority denial returns matching 403 outcomes
and the authoritative business state remains unchanged. These are READ boundary
integration tests, not protected PostgreSQL or production Golden Journey claims.

The Platform Checkpoint Gate retains the existing aggregate and per-file
95% statement / 94% branch thresholds. The immutable NSL Python quality command
runs exactly once locally for this Slice. Original Linux/Windows native full
corpus, security/fault, supply-chain, quality and qualified Core coverage gates
remain unchanged. New host Rust coverage is measured separately with the frozen
R13 per-executable build-ID / definition-location collector; all host `src`
files are included, and the existing Platform 95% / 94% thresholds also gate
this separate executable. Its new denominator is never hidden inside frozen Core's
99% / 98% evidence.

| Requirement | Status / Slice | Verification boundary |
| --- | --- | --- |
| NSL-RUST-CUT-001 | READ PORTION VERIFIED / R14-S02 | Explicit Python Primary / Rust Shadow READ facade; WRITE acceptance remains separate |
| NSL-RUST-CUT-008 | READ CASES VERIFIED / R14-S02 | Semantic/status/diagnostic/authority equality; deliberate data drift is reported without Primary replacement |
| NSL-RUST-ART-001..005 | ADDITIVE READ BINDINGS VERIFIED / R14-S02 | Exact source/build/bundle/admission and tampering controls; original version/corpus identities preserved through parent lock |
| NSL-RUST-ART-006..007 | PRESERVED / R14-S02 | Original wheel/Oracle/parity/bundle identities |

The verified producer and admission CI identities below refer to their original
commits. Final evidence-only documentation does not relabel those binaries.
Detailed reports remain under ignored reports/.


Local qualification: Platform Checkpoint **23,265 passed / 0 failed / 192 protected
skips**, all six commands PASS, aggregate **98.27% / 96.76%**. Changed Python
scopes are AE facade **100.00% / 100.00%**, concrete host **98.21% / 94.87%**,
transport **100.00% / 98.15%**. The final focused boundary suite has **122 PASS**;
it includes both exact frozen Oracle READ Result byte/hash cases. Native
fmt/Clippy/tests pass with **15 Linux unit tests**. Separate host LLVM coverage
is **510/535 = 95.33% executable statement-line proxy** and **115/120 = 95.83%
branch**, with zero LLVM warnings and enforced Platform **95% / 94%** minimums.
Immutable Core coverage remains **99.00% / 98.03%**, and the NSL local quality
command ran exactly once: **2,391 PASS**, Python **99.28% / 98.11%**.
Linux/Windows immutable Core CI runs are `48443706276` (Rust) and `48443710188`
(Python), both PASS. The successful new producer is `4a179d9df3bf589733fac9d322e12252157b41b3`
(tree `81b797e289ba220bfa1f435cf641a874e9f84660`), run
[48468554360](https://github.com/nurigitdev/2607_nex_platform/actions/runs/48468554360),
attempt 1: historical wheel and Linux/Windows qualification all PASS.
The separate admission entry is
`deployment/locks/nsl-rust-read-shadow-v1-4a179d9df3bf589733fac9d322e12252157b41b3.json`,
externally pinned by SHA-256
`98538421868efe7269dd7248eb1bc472c906cb2c960005e807ce0b4ff644c719`.
Both original artifact ZIP digests, exact inventory/source/binary/parent hashes
and independent byte-identical tar repacks were verified locally. The actual
Linux producer binary also passed all **122** boundary tests on Ubuntu 20.04
(glibc 2.31, maximum required symbol version 2.30). Original-binary admission CI
[48469289721](https://github.com/nurigitdev/2607_nex_platform/actions/runs/48469289721)
at commit `8ae6cd32ac153609070031668d6c1a8817c09b94` passed on Linux and Windows.
Each OS ran **122 PASS**, without rebuilding or replacing the producer binary.
There is no default backend switch or production Primary admission.


Historical wheel reproduction is explicitly pinned to CPython 3.12.3 on Ubuntu
22.04 (zlib 1.2.11), `SOURCE_DATE_EPOCH=315532800` and original 0664 member modes.
The first source CI attempt rejected a different build before installation;
the admitted 194,319-byte wheel SHA-256 was preserved. A separate test-only
repair canonicalizes the native fixture root, matching `ReadHost::load` and
Windows verbatim paths. Production host code and rejection rules did not change.
Failed producer candidates are retained as evidence and are not admitted.


The approved prerequisite is the separate bounded commit
`7e2e8536ccabe8083193515011a89656383856ff`: opt-in GB2 synthetic unit inputs and
portable historical admitted examples replace dependencies on untracked local
reports in unit tests only. Original live reports, production validators,
operator approvals and evidence admission rules remain intact. Synthetic input
is explicitly not live acceptance evidence. The original baseline `10a2b1a`
reproduced the missing-report failure before this patch.

Final Slice acceptance: same PlanStep / structured input is executed by the
historical Python Primary and immutable native Runtime through two independent
current-authority READs. Matching cases preserve semantic results, status,
diagnostics and authority; intentional data drift remains visible. Real EOS
HTTP integration covers successful and 403-denied current authorization. Both
runtime paths preserve principal and tenant/resource bindings. Live WRITE
provider calls are **0**. NSL 0.1 and 0.2 frozen signed READ Result envelopes
match Oracle `28a949e` byte-for-byte and by SHA-256. Stage 1 WRITE Shadow,
production shadow acceptance and cutover remain later Slices.
